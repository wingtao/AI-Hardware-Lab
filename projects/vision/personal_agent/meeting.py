"""Dedicated audio-only WebSocket. No assistant replies, vision, personal memory or tools."""

import asyncio
import audioop
import base64
import json
import time
from websockets.asyncio.client import connect
from websockets.exceptions import ConnectionClosed
from minutes import Capture, PrivateArchive, command, FOLDER

IDLE_SECONDS = 45
MAX_SECONDS = 1800


async def open_asr(runtime):
    url = runtime.url.replace("https://", "wss://").split("/compatible-mode/")[0]
    ws = await connect(
        url + "/api-ws/v1/realtime?model=qwen3-asr-flash-realtime",
        additional_headers={"Authorization": "Bearer " + runtime.key},
        open_timeout=8,
        close_timeout=1,
    )
    try:
        async with asyncio.timeout(6):
            if json.loads(await ws.recv())["type"] != "session.created":
                raise ValueError("asr")
            await ws.send(
                json.dumps(
                    dict(
                        type="session.update",
                        session=dict(
                            modalities=["text"],
                            input_audio_format="pcm",
                            sample_rate=16000,
                            input_audio_transcription=dict(language="zh"),
                            turn_detection=dict(type="server_vad", threshold=0.2, silence_duration_ms=650),
                        ),
                    )
                )
            )
            if json.loads(await ws.recv())["type"] != "session.updated":
                raise ValueError("asr")
        return ws
    except BaseException:
        await ws.close()
        raise


class Meeting:
    def __init__(self, ws, sink, runtime, acquire):
        self.ws, self.sink, self.runtime, self.acquire = ws, sink, runtime, acquire
        self.record = self.asr = self.read = self.router = self.ready = self.phase = None
        self.last = self.start = self.deadline = 0
        self.speaking = self.control = False
        self.seen = set()

    async def emit(self, stage, **kw):
        await self.ws.send(json.dumps(dict(stage=stage, **kw), ensure_ascii=False))

    async def listen(self, mode):
        self.asr = await open_asr(self.runtime)
        self.phase = None
        self.control = mode == "control"
        self.deadline = time.monotonic() + 7
        self.last = time.monotonic()
        self.speaking = False
        self.seen.clear()
        await self.emit(mode)

    async def stop_audio(self):
        if self.read:
            self.read.cancel()
            await asyncio.gather(self.read, return_exceptions=True)
            self.read = None
        if self.asr:
            old, self.asr = self.asr, None
            await old.close()

    async def change(self, op):
        r = self.record
        if not r or r.state in ("discarded", "done"):
            return
        if op == "control" and r.state == "paused" and not self.asr:
            await self.listen("control")
        elif op == "resume" and r.state == "paused":
            await self.stop_audio()
            await self.listen("active")
            r.state = "active"
        elif op == "pause" and r.state in ("active", "paused"):
            await self.emit("paused")
            await r.pause()
            await self.stop_audio()
        elif op == "discard":
            await r.discard()
            await self.emit("discarded")
            await self.stop_audio()
        elif op == "finish":
            await self.emit("finishing")
            await self.stop_audio()
            await r.finish()

    async def speech(self, e):
        k = e["type"]
        if k == "input_audio_buffer.speech_started":
            self.speaking = True
            self.last = time.monotonic()
        if k == "input_audio_buffer.speech_stopped":
            self.speaking = False
            self.last = time.monotonic()
        if k == "conversation.item.input_audio_transcription.completed":
            uid = e.get("item_id") or e.get("event_id")
            if not uid or uid in self.seen:
                return
            self.seen.add(uid)
            self.last = time.monotonic()
            text = e.get("transcript", "").strip()
            usage = e.get("usage") or {}
            print("minutes_asr", int(usage.get("duration", 0)), int(usage.get("total_tokens", 0)), flush=True)
            op = command(text)
            if self.control:
                return await self.change(op if op in ("resume", "discard", "finish") else "pause")
            if op:
                if op != "resume":
                    await self.change(op)
                return
            if await self.record.segment(text) == "finish":
                await self.change("finish")
        if k in ("error", "conversation.item.input_audio_transcription.failed"):
            self.record.partial = True
            await self.change("pause")

    async def end_from_button(self):
        # Finish audio already sent, without keeping the microphone open. Do not
        # drain on pause, discard, socket loss or foreground exit.
        if self.asr and not self.control:
            await self.emit("finishing")
            try:
                async with asyncio.timeout(3):
                    await self.asr.send(json.dumps({"type": "session.finish"}))
                    while self.asr:
                        task, self.read = self.read, None
                        event = json.loads(await task if task else await self.asr.recv())
                        if event["type"] == "session.finished":
                            break
                        await self.speech(event)
                    if not self.asr:
                        return
            except (OSError, TimeoutError, ConnectionClosed):
                self.record.partial = True
        await self.change("finish")

    async def packet(self, packet):
        if isinstance(packet, bytes):
            if not self.asr:
                return
            if packet[:1] != b"A" or not 11 <= len(packet) <= 9609 or len(packet) % 2 != 1:
                raise ValueError("audio")
            pcm, self.phase = audioop.ratecv(packet[9:], 2, 1, 24000, 16000, self.phase)
            await self.asr.send(
                json.dumps(dict(type="input_audio_buffer.append", audio=base64.b64encode(pcm).decode()))
            )
            return
        if len(packet) > 12000:
            raise ValueError("length")
        msg = json.loads(packet)
        op = msg["op"]
        if op == "begin" and not self.record and msg.get("consent") is True:
            folder = msg.get("folder", "工作沟通")
            if not FOLDER.fullmatch(folder):
                return await self.emit("invalid")
            self.router, self.ready = self.acquire()
            self.record = Capture(self.router, self.sink, self.emit, folder)
            self.start = time.monotonic()
            await self.listen("active")
        elif op == "finish" and self.record:
            await self.end_from_button()
        elif op in ("pause", "discard", "control", "resume"):
            if op in ("control", "resume") and msg.get("consent") is not True:
                return
            await self.change(op)
        elif not self.record or self.record.state in ("done", "discarded"):
            key = msg.get("id", "")
            if op == "search":
                await self.emit(
                    "list", items=self.sink.search(msg.get("query", "")[:80], int(msg.get("offset", 0)))
                )
            elif op == "get":
                await self.emit("entry", id=key, body=self.sink.get(key))
            elif op == "edit":
                try:
                    self.sink.edit(key, msg["body"])
                except ValueError:
                    return await self.emit("invalid")
                await self.emit("edited", id=key, body=self.sink.get(key))
            elif op == "delete":
                self.sink.remove(key)
                await self.emit("deleted", id=key)
            else:
                await self.emit("denied")

    async def run(self):
        await self.emit("ready")
        client = asyncio.create_task(self.ws.recv())
        try:
            while True:
                if self.asr and not self.read:
                    self.read = asyncio.create_task(self.asr.recv())
                wait = [client] + ([self.read] if self.read else [])
                done, _ = await asyncio.wait(wait, timeout=0.5, return_when=asyncio.FIRST_COMPLETED)
                if client in done:
                    item = client.result()
                    client = asyncio.create_task(self.ws.recv())
                    await self.packet(item)
                if self.read and self.read in done:
                    e, self.read = self.read, None
                    await self.speech(json.loads(e.result()))
                now = time.monotonic()
                if self.asr:
                    if self.control and now >= self.deadline:
                        await self.change("pause")
                    elif not self.control and (
                        now - self.start >= MAX_SECONDS
                        or (not self.speaking and now - self.last >= IDLE_SECONDS)
                    ):
                        await self.change("finish")
        finally:
            client.cancel()
            await asyncio.gather(client, return_exceptions=True)
            if self.record and self.record.state != "done":
                await self.record.discard()
            await self.stop_audio()
            if self.ready:
                await self.ready
            if self.router:
                await self.router.close()


async def handle(ws, state, owner, runtime, acquire):
    store = PrivateArchive(state, owner)
    try:
        async with asyncio.timeout(2160):
            await Meeting(ws, store, runtime, acquire).run()
    finally:
        store.close()
