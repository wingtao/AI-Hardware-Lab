"""Opt-in localhost sidecar. Only opted-in memory sessions enable Qwen transcription."""

import asyncio
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import time
from http import HTTPStatus

from websockets.asyncio.client import connect
from websockets.asyncio.server import serve
from websockets.exceptions import ConnectionClosed

from bridge import Bridge
from memory import Memory, Facts, BLOCK
from realtime import Realtime
from natural import Natural
from semantic import Router
from runtime import Runtime


def log(code):
    print("vision-pa", code, flush=True)


class Session:
    def __init__(self, owner, bridge, runtime, send):
        self.owner, self.bridge, self.runtime, self.send = owner, bridge, runtime, send
        self.memory = None
        self.voice = None
        self.chat = None
        self.worker = None
        self.latest = None
        self.last_stamp = -1
        self.authorized = False
        self.last_action = -10
        self.recording = None
        self.recorded = asyncio.Event()
        self.hits = None

    def row(self):
        return self.bridge.current(self.owner)

    async def emit(self, kind, **args):
        await self.send("pa:" + json.dumps(dict(type=kind, **args), ensure_ascii=False))

    async def status(self):
        row = self.row()
        await self.emit(
            "status",
            state=row["state"] if row else "idle",
            task=row["id"] if row else "",
            event=row["event"] or "" if row else "",
        )

    def stop(self):
        self.authorized = False
        self.latest = self.hits = None
        self.recording = None
        if self.worker and not self.worker.done():
            self.worker.cancel()

    async def close(self):
        self.stop()
        if self.chat:
            self.chat.cancel()
            await asyncio.gather(self.chat, return_exceptions=True)
        if self.voice:
            await self.voice.close()
        if self.memory:
            await self.memory.close()
        row = self.row()
        if row:
            self.bridge.change(self.owner, row["id"], "pause")
        if self.worker:
            await asyncio.gather(self.worker, return_exceptions=True)

    def frame(self, packet):
        if not self.authorized or not (13 <= len(packet) <= 524297):
            return
        stamp = int.from_bytes(packet[1:9], "big")
        if stamp > self.last_stamp and packet[9:11] == b"\xff\xd8" and packet[-2:] == b"\xff\xd9":
            self.latest = time.monotonic(), packet[9:]
            self.last_stamp = stamp

    def audio(self, packet):
        if self.recording is None or not 9 < len(packet) <= 9609 or len(packet) % 2 == 0:
            return packet
        # Redirect four seconds of already-authorized microphone audio to ASR.
        # Keep the timing of the realtime session without having it answer the command.
        self.recording.extend(packet[9:])
        if len(self.recording) >= 192000:
            self.recorded.set()
        return packet[:9] + bytes(len(packet) - 9)

    async def listen(self):
        self.recorded.clear()
        self.recording = bytearray()
        try:
            await self.emit("info", text="请说任务 · 收音 4 秒")
            await asyncio.wait_for(self.recorded.wait(), 7)
            samples = bytes(self.recording[:192000])
        finally:
            self.recording = None
        await self.emit("info", text="正在识别任务")
        return await asyncio.to_thread(self.runtime.transcribe, samples)

    async def control(self, packet):
        if len(packet) > 512 or not packet.startswith("pa:"):
            raise ValueError("command")
        msg = json.loads(packet[3:])
        op = msg["op"]
        row = self.row()
        if self.voice and op == "timeline":
            t = self.voice.timeline
            offset = max(0, min(1200, int(msg.get("offset", 0))))
            return await self.emit(
                "memory", text=t.show(offset) if t and t.enabled else "请先开启私人时间线。"
            )
        if self.voice and self.voice.goals and await self.voice.goals.control(msg):
            return
        if self.voice and op not in ("status", "ack", "cancel"):
            if op == "tip_ack":
                if self.voice.perception.ack(msg.get("event")):
                    log("tip_ack")
                return
            if op == "playing":
                self.voice.perception.busy_until = time.monotonic() + 2
                return
            if op == "list":
                offset = max(0, min(1000000, int(msg.get("offset", 0))))
                return await self.memory.info(self.memory.store.show(offset=offset))
            if op == "delete":
                key = msg.get("id", "")
                if key == "all" or re.fullmatch(r"[0-9]{1,16}", key):
                    if self.memory.store.forget("全部记忆" if key == "all" else "#" + key):
                        if self.voice.follow:
                            await self.voice.follow.sync()
                        await self.memory.info("已删除")
                        await self.voice.reset()
            return
        if op == "status":
            return await self.status()
        if op == "cancel":
            self.stop()
            if row:
                self.bridge.change(self.owner, row["id"], "cancel")
            return await self.status()
        if op == "ack":
            if row and self.bridge.change(self.owner, msg.get("task"), "ack", msg.get("event")):
                log("audio_ack")
            return await self.status()
        if self.memory and op == "command":
            text = msg["text"].strip()
            if text.startswith("问助理"):
                query = text[3:].strip(" ：:")
                if not query or BLOCK.search(query) or len(query) > 180:
                    return await self.memory.info("请用简短且不含敏感信息的文字询问")
                if self.chat and not self.chat.done():
                    return await self.memory.info("请等助理回答后再试")
                self.chat = asyncio.create_task(self.ask(query))
                return
            if "提醒" not in text or text.startswith(("记住", "查询记忆", "更正", "忘记")):
                return await self.memory.submit(text, "文字")
        if self.memory and op == "pause":
            return await self.memory.submit("暂停记忆", "文字")
        if self.worker and not self.worker.done():
            return await self.emit("info", text="助理正在工作，请先取消或等待完成")
        if time.monotonic() - self.last_action < 1:
            return await self.emit("info", text="请稍后重试")
        self.last_action = time.monotonic()
        self.worker = asyncio.create_task(self.handle(msg))

    async def ask(self, query):
        memory = self.memory
        revision = memory.revision
        facts = memory.store.context(query) if memory.enabled else []
        try:
            answer = await self.runtime.turn(self.owner, "ask", command=query, context=facts)
            if revision == memory.revision:
                await memory.info(answer)
            if (
                memory.enabled
                and revision == memory.revision
                and not query.startswith(("忘记", "暂停", "关闭", "更正", "查询"))
            ):
                await memory.submit(query, "助理")
        except Exception:
            await memory.info("助理回答失败，请稍后重试")

    async def agent(self, op, **fields):
        if self.memory and self.memory.enabled:
            fields["context"] = self.memory.store.context("宠物猫狗提醒" + fields.get("animal", ""))
        return await self.runtime.turn(self.owner, op, **fields)

    async def handle(self, msg):
        try:
            await self.execute(msg)
        except Exception as exc:
            log("action_error_" + type(exc).__name__)
            row = self.row()
            if row:
                self.bridge.change(self.owner, row["id"], "pause")
            await self.emit("info", text="助理处理失败，观察已停。请查询任务状态。")
        finally:
            self.authorized = False
            self.hits = self.latest = None

    async def execute(self, msg):
        row = self.row()
        op = msg["op"]
        if op in ("command", "listen"):
            if op == "listen":
                if row and row["state"] in ("active", "paused", "matched", "pending"):
                    return await self.status()
                command = (await self.listen()).strip().rstrip("。！")
                if "提醒" not in command:
                    return await self.emit("info", text="未听清宠物提醒任务，请重试或输入文字")
            else:
                command = msg["text"].strip()
            if row and row["state"] in ("active", "paused", "matched", "pending"):
                return await self.status()
            if (
                not re.fullmatch(r"[\u4e00-\u9fff，。！、 ]{4,64}", command)
                or not ("提醒" in command and any(s in command for s in ("宠物", "猫狗", "猫或狗")))
                or any(s in command for s in ("别", "不", "取消", "停止", "禁止", "不用"))
            ):
                return await self.emit("info", text="未创建。当前支持看到宠物提醒（猫或狗）")
            request = msg["request"]
            if not re.fullmatch("[0-9a-f]{32}", request):
                raise ValueError("request")
            await self.emit("info", text="Hermes 正在确认任务")
            if await self.agent("start", command=command) != "watch":
                return await self.emit("info", text="助理未接受任务")
            row = self.bridge.create(self.owner, request)
            log("watch_mcp")
        elif op == "resume" and row and row["id"] == msg.get("task"):
            self.bridge.change(self.owner, row["id"], "resume")
        else:
            return await self.status()
        await self.status()
        await self.observe(row["id"])

    async def cancel_watch(self):
        row = self.row()
        self.stop()
        if row:
            self.bridge.change(self.owner, row["id"], "cancel")
        await self.status()

    async def observe_natural(self, task):
        try:
            await self.observe(task)
        except Exception:
            self.bridge.change(self.owner, task, "pause")
            await self.status()
            await self.voice.say("画面识别暂时不可用，观察已暂停。")
        finally:
            if self.worker is asyncio.current_task():
                self.authorized = False
                self.latest = self.hits = None

    async def observe(self, task):
        errors = 0
        last_hit = 0
        while True:
            row = self.row()
            if not row or row["id"] != task:
                return
            if row["state"] == "pending":
                if self.voice and self.voice.perception.hearing():
                    await asyncio.sleep(0.18)
                    continue
                return await self.emit(
                    "reminder",
                    task=task,
                    event=row["event"],
                    style=row["style"],
                    text=row["reminder"],
                    expires=int(row["expires"] * 1000),
                )
            if row["state"] == "matched":
                if self.voice:
                    if not self.bridge.change(self.owner, task, "remind", "看到了，" + row["target"] + "。"):
                        return
                    continue
                await self.emit("info", text="已识别到宠物，Hermes 正在生成提醒")
                animal = {"DOG": "狗", "CAT": "猫"}[row["animal"]]
                text = await self.agent("match", animal=animal)
                if not text:
                    raise ValueError("no proposal")
                if self.bridge.change(self.owner, task, "remind", text):
                    log("remind_mcp")
                continue
            if row["state"] != "active":
                return await self.status()
            self.authorized = True
            sample, self.latest = self.latest, None
            if not sample or time.monotonic() - sample[0] > 2:
                await asyncio.sleep(0.15)
                continue
            try:
                if self.voice:
                    if not self.voice.camera:
                        return
                    if self.voice.multimodal:
                        if self.voice.perception.hearing():
                            await asyncio.sleep(0.15)
                            continue
                        label = await self.voice.perception.detect(sample[1], row["target"])
                    else:
                        label = await asyncio.to_thread(self.runtime.detect, sample[1], row["target"])
                else:
                    label = await asyncio.to_thread(self.runtime.classify, sample[1])
                errors = 0
            except Exception:
                errors += 1
                label = "NO"
                if errors >= 3:
                    raise
            if time.monotonic() - sample[0] > 8:
                label = "NO"
            if label == "NO":
                self.hits = None
                log("no_match")
            elif self.hits == label and sample[0] - last_hit <= 10:
                self.authorized = False
                self.latest = None
                if self.bridge.change(self.owner, task, "match", label):
                    log("match")
                continue
            else:
                self.hits = label
                last_hit = sample[0]
            await asyncio.sleep(max(0.05, 2 - (time.monotonic() - sample[0])))


def authenticate(token, req):
    auth = req.headers.get_all("Authorization")
    device = req.headers.get_all("X-Vision-Device")
    if (
        req.path != "/ws/live"
        or len(token) < 24
        or len(auth) != 1
        or len(device) != 1
        or not re.fullmatch("[a-f0-9]{32}", device[0])
        or not hmac.compare_digest(auth[0].encode(), ("Bearer " + token).encode())
    ):
        return None
    return hashlib.sha256(device[0].encode()).hexdigest()


async def relay(client, upstream, session):
    async def upload():
        async for packet in client:
            if isinstance(packet, str):
                await session.control(packet)
            else:
                await upstream.send(session.audio(packet) if packet[:1] == b"A" else packet)
                if packet[:1] == b"J":
                    session.frame(packet)

    async def download():
        async for packet in upstream:
            await client.send(packet)
            if packet == "ready":
                await session.status()
                if session.voice and session.voice.follow:
                    await session.voice.follow.sync()
                if session.voice and session.voice.goals:
                    await session.voice.goals.status()

    tasks = [asyncio.create_task(f()) for f in (upload, download)]
    try:
        await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
    finally:
        if session.voice:
            session.voice.closed = True
            session.voice.perception.stop()
            session.stop()
        if session.memory:
            session.memory.stop()
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        if isinstance(upstream, Realtime) and upstream.socket:
            await upstream.socket.close()


async def main():
    state = Path(os.environ["VISION_PA_STATE"]).resolve()
    state.mkdir(mode=0o700, parents=True, exist_ok=True)
    import fcntl

    lock = (state / "worker.lock").open("a")
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    bridge, runtime = Bridge(state / "vision.sqlite"), Runtime(state)
    voice_bridge = Bridge(state / "voice.sqlite")
    token = os.environ["VISION_TOKEN"]
    active = set()

    def preheat(delay=0):
        router = Router(runtime)

        async def prepare():
            if delay:
                await asyncio.sleep(delay)
            await router.prepare()

        return router, asyncio.create_task(prepare())

    spare = preheat()

    def acquire():
        nonlocal spare
        assignment = spare
        # Keep spare imports off the first-turn critical path under the shared CPU quota.
        spare = preheat(10)
        return assignment

    def gate(ws, req):
        if not authenticate(token, req):
            return ws.respond(HTTPStatus.FORBIDDEN, "Forbidden")

    async def handler(ws):
        owner = authenticate(token, ws.request)
        if not owner or active:
            return await ws.close(1013, "Busy")
        active.add(owner)
        natural = ws.request.headers.get_all("X-Vision-Voice") == ["1"]
        session = Session(owner, voice_bridge if natural else bridge, runtime, ws.send)
        try:
            if ws.request.headers.get_all("X-Vision-Notes"):
                if (
                    ws.request.headers.get_all("X-Vision-Notes") != ["1"]
                    or natural
                    or runtime.text["provider"] != "deepseek"
                ):
                    return await ws.close(1008, "Notes unavailable")
                from meeting import handle

                return await handle(ws, state, owner, runtime, acquire)
            opts = ws.request.headers.get_all("X-Vision-Memory")
            enabled = opts == ["1"]
            session.memory = Memory(Facts(state, owner), runtime, session.emit, enabled)
            if not opts:

                async def legacy(text):
                    await session.emit("info", text=text)

                session.memory.info = legacy
            async with asyncio.timeout(2100):
                if natural:
                    insight = ws.request.headers.get_all("X-Vision-Insight")
                    multimodal = (
                        ws.request.headers.get_all("X-Vision-Multimodal") == ["1"]
                        and runtime.text["provider"] == "deepseek"
                    )
                    session.voice = Natural(
                        session,
                        ws.request.headers.get_all("X-Vision-Observe") == ["1"],
                        insight[0] if len(insight) == 1 else "",
                        multimodal,
                        ws.request.headers.get_all("X-Vision-Acoustic") == ["1"],
                    )
                    session.voice.notes_offer = ws.request.headers.get_all("X-Vision-Notes-Offer") == ["1"]
                    session.voice.router, session.voice.warmup = acquire()
                    if (
                        multimodal
                        and session.voice.camera
                        and ws.request.headers.get_all("X-Vision-Goals") == ["1"]
                    ):
                        from goals import Delegate
                        from acoustic import Ear

                        p = session.voice.perception
                        p.ear = p.ear or Ear(p)
                        session.voice.goals = Delegate(session.voice, state)
                    if multimodal and enabled and ws.request.headers.get_all("X-Vision-Timeline") == ["1"]:
                        from timeline import Timeline
                        from acoustic import Ear

                        session.voice.timeline = Timeline(session.voice, state)
                        from local_follow import GRANT, LocalFollow

                        grants = ws.request.headers.get_all("X-Vision-Local")
                        if len(grants) == 1 and GRANT.fullmatch(grants[0]):
                            session.voice.follow = LocalFollow(session.voice.timeline, grants[0])
                        p = session.voice.perception
                        p.ear = p.ear or Ear(p)
                    session.voice.perception.start()
                    await relay(ws, session.voice, session)
                elif enabled:
                    up = Realtime(session.memory)
                    session.memory.refresh = up.refresh
                    await relay(ws, up, session)
                else:
                    async with connect(
                        "ws://127.0.0.1:8766/ws/live",
                        proxy=None,
                        compression=None,
                        additional_headers={"Authorization": "Bearer " + token},
                    ) as up:
                        await relay(ws, up, session)
        except (OSError, ConnectionClosed, TimeoutError):
            log("socket_closed")
        finally:
            try:
                await session.close()
            finally:
                active.discard(owner)

    async with serve(
        handler,
        "127.0.0.1",
        8767,
        process_request=gate,
        compression=None,
        max_size=524297,
        max_queue=8,
        server_header=None,
    ):
        log("ready")
        await asyncio.Future()


if __name__ == "__main__":
    asyncio.run(main())
