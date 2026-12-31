"""Tokyo integration. Synthetic voice in, no text commands, simulated Android onDone only."""

import asyncio
from runtime import Runtime
import json
import os
from pathlib import Path
import secrets
import struct
import sys
import time
import urllib.parse
import urllib.request
import wave
import io

from websockets.asyncio.client import connect
from verify_live import speech, URL


def synthesize(text):
    rt = Runtime(Path.cwd())
    endpoint = rt.url.split("/compatible-mode/")[0] + "/api/v1/services/aigc/multimodal-generation/generation"
    body = {
        "model": "qwen3-tts-flash",
        "input": {"text": text, "voice": "Cherry", "language_type": "Chinese"},
    }
    req = urllib.request.Request(
        endpoint,
        data=json.dumps(body).encode(),
        headers={"Authorization": "Bearer " + rt.key, "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=15) as res:
        parsed = urllib.parse.urlparse(json.load(res)["output"]["audio"]["url"])
    assert parsed.hostname == "dashscope-result-bj.oss-cn-beijing.aliyuncs.com"
    with urllib.request.urlopen(parsed._replace(scheme="https").geturl(), timeout=10) as f:
        with wave.open(io.BytesIO(f.read())) as w:
            assert w.getnframes() > 0
            duration = len(w.readframes(480000)) / (w.getframerate() * w.getnchannels() * w.getsampwidth())
            assert 0 < duration < 15
            return duration


class Phone:
    def __init__(self):
        self.pcm = b""
        self.image = "none"
        self.audio = bytearray()
        self.events = []
        self.first = None
        self.done = asyncio.Event()
        self.origin = time.monotonic()

    async def upload(self):
        i = 0
        while True:
            stamp = struct.pack(">Q", int(time.monotonic() * 1000))
            if i % 10 == 0:
                await self.ws.send(b"J" + stamp + Path(self.image + ".jpg").read_bytes())
            await self.ws.send(b"A" + stamp + self.pcm[:1920].ljust(1920, b"\0"))
            self.pcm = self.pcm[1920:]
            i += 1
            await asyncio.sleep(max(0, self.origin + 0.04 * i - time.monotonic()))

    async def read(self):
        async for msg in self.ws:
            now = time.monotonic()
            if isinstance(msg, bytes):
                self.audio.extend(msg)
                self.first = self.first or now
            elif msg.startswith("pa:"):
                event = json.loads(msg[3:])
                self.events.append(event)
                k = event["type"]
                if k == "say":
                    self.first = self.first or now
                if k == "reminder":
                    print("match_s", round(now - getattr(self, "changed", now), 2), event["text"])
                    self.done.set()
            elif msg in ("stale", "model_error"):
                raise AssertionError(msg)

    async def talk(self, name, expect=None):
        start = len(self.events)
        self.first = None
        self.audio.clear()
        self.pcm = speech(("mem-" if name in ("ask", "chat", "fact") else "v10-") + name + ".wav")
        end = time.monotonic() + len(self.pcm) / 48000
        while time.monotonic() < end + 7 and not self.first:
            await asyncio.sleep(0.05)
        await asyncio.sleep(1.3)
        events = self.events[start:]
        say = [e["text"] for e in events if e["type"] == "say"]
        print(
            name,
            round(1000 * (self.first - end)) if self.first else "-",
            len(self.audio),
            say,
            [e.get("state", e["type"]) for e in events if e["type"] != "say"],
        )
        assert bool(self.audio) + len(say) == 1, "zero or multiple answers"
        if expect is not None:
            assert say and expect in say[0], name
        if self.audio:
            await asyncio.sleep(1.5)

    async def match(self, name, word):
        self.done.clear()
        start = len(self.events)
        await asyncio.sleep(6)
        assert not self.done.is_set()
        self.changed = time.monotonic()
        self.image = name
        await asyncio.wait_for(self.done.wait(), 20)
        ev = next(e for e in self.events[start:] if e["type"] == "reminder")
        assert word in ev["text"]
        duration = await asyncio.to_thread(synthesize, ev["text"])
        await asyncio.sleep(duration)
        await self.ws.send("pa:" + json.dumps({"op": "ack", "task": ev["task"], "event": ev["event"]}))
        await asyncio.sleep(2)
        assert self.events[-1].get("state") == "delivered"
        assert sum(e["type"] == "reminder" for e in self.events[start:]) == 1
        self.image = "none"
        print("synth_s", round(duration, 2), "delivered once")
        await asyncio.sleep(1)

    async def run(self, stage):
        p = Path("voice-test-id")
        if stage in ("first", "probe", "insight"):
            p.write_text(secrets.token_hex(16))
        headers = {
            "Authorization": "Bearer " + os.environ["VISION_TOKEN"],
            "X-Vision-Device": p.read_text(),
            "X-Vision-PA": "1",
            "X-Vision-Voice": "1",
            "X-Vision-Observe": "1",
            "X-Vision-Multimodal": "1",
            "X-Vision-Insight": "normal" if stage == "insight" else "off",
            "X-Vision-Memory": "1",
        }
        async with connect(URL, proxy=None, additional_headers=headers) as self.ws:
            assert await asyncio.wait_for(self.ws.recv(), 12) == "ready"
            self.origin = time.monotonic()
            tasks = [asyncio.create_task(self.read()), asyncio.create_task(self.upload())]
            try:
                await asyncio.sleep(0.9)
                if stage == "insight":
                    await self.talk("soon")
                    assert any(e["type"] == "saved" for e in self.events)
                    assert not any(e.get("state") == "active" for e in self.events)
                    self.image = "lamp"
                    await asyncio.sleep(11)
                    assert not any(e["type"] == "tip" for e in self.events)
                    self.image = "keys"
                    changed = time.monotonic()
                    async with asyncio.timeout(24):
                        while not any(e["type"] == "tip" for e in self.events):
                            await asyncio.sleep(0.05)
                    ev = next(e for e in self.events if e["type"] == "tip")
                    print("tip", round(time.monotonic() - changed, 2), ev["text"])
                    assert "钥匙" in ev["text"]
                    duration = await asyncio.to_thread(synthesize, ev["text"])
                    await asyncio.sleep(duration)
                    await self.ws.send("pa:" + json.dumps({"op": "tip_ack", "event": ev["event"]}))
                    await asyncio.sleep(10)
                    assert sum(e["type"] == "tip" for e in self.events) == 1
                    await self.talk("quiet", "关闭")
                    self.image = "car"
                    await self.talk("visual")
                    answer = await asyncio.to_thread(Runtime(Path.cwd()).transcribe, bytes(self.audio))
                    print("red confirmed", "红" in answer)
                    assert "红" in answer
                elif stage == "probe":
                    for name in ("preference", "ask", "pet", "status", "stop", "other"):
                        await self.talk(name)
                elif stage == "first":
                    for name in ("preference", "en", "plan", "other"):
                        await self.talk(name)
                    assert len([e for e in self.events if e["type"] == "saved"]) == 3
                    assert not any(e.get("state") == "active" for e in self.events)
                elif stage == "tasks":
                    await self.talk("ask", "茉莉")
                    for name, word in (("pet", "宠物"), ("lamp", "台灯"), ("car", "红色")):
                        await self.talk(name, "留意")
                        await self.match(name, word)
                    await self.talk("lamp", "留意")
                    await self.talk("status", "台灯")
                    await self.talk("stop", "取消")
                    await self.talk("correct", "改")
                    await self.talk("ask", "柠檬")
                    await self.talk("car", "留意")
                elif stage == "continue":
                    await self.talk("status", "暂停")
                    await self.talk("stop", "取消")
                    await self.talk("correct", "改")
                    await self.talk("ask", "柠檬")
                    await self.talk("car", "留意")
                elif stage == "resume":
                    assert self.events[0]["state"] == "paused"
                    self.image = "car"
                    await asyncio.sleep(6)
                    assert not self.done.is_set()
                    self.image = "none"
                    await self.talk("status", "暂停")
                    await self.talk("resume", "继续")
                    await self.talk("pause", "暂停")
                    await self.talk("stop", "取消")
                    await self.talk("ask", "柠檬")
                    await self.talk("erase", "忘")
                elif stage == "empty":
                    await self.talk("ask", "没有")
                    await self.talk("disable", "关闭")
                    start = len(self.events)
                    await self.talk("preference")
                    assert not any(e["type"] == "saved" for e in self.events[start:])
                else:
                    raise ValueError(stage)
            finally:
                for task in tasks:
                    task.cancel()
                await asyncio.gather(*tasks, return_exceptions=True)
        print("PASS", stage)


if __name__ == "__main__":
    asyncio.run(Phone().run(sys.argv[1]))
