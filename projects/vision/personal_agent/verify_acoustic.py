"""Paid opt-in WSS test with public ESC-10 clips and synthetic requests, all new PCM held in RAM."""

import asyncio
import audioop
import hashlib
import io
import json
import os
from pathlib import Path
import secrets
import struct
import sys
import time
import urllib.request
import urllib.parse
import wave

from runtime import Runtime
from verify_live import speech
from verify_voice import Phone, synthesize, URL, connect

# ESC-10 by Karol J. Piczak. CC BY. Original clips by nfrae, Heigh-hoo (CC0)
# and jimblodget (CC BY). Crop, downsample to 24 kHz, no personal audio.
CLIPS = {
    "bark": ("1-100032-A-0", 2, "f40a849a2375c8c63312a73dd2dd6c74007301fcc21b4be2ece29a642831e3d8"),
    "dogs": ("1-30226-A-0", 2, "ca2626d2b49c7c20a3e0f9f8d7aa56f4497643c6bc264ff37764392be2b15753"),
    "other": ("1-26806-A-1", 0, "9021db2a8218814e1f90957a179589c7f3167fd1f235f58019890064e23ee5be"),
}


def decode(buf):
    with wave.open(io.BytesIO(buf)) as w:
        assert w.getsampwidth() == 2 and w.getnchannels() == 1
        return audioop.ratecv(w.readframes(500000), 2, 1, w.getframerate(), 24000, None)[0]


def clip(key):
    stem, offset, digest = CLIPS[key]
    url = "https://raw.githubusercontent.com/karoldvl/ESC-50/master/audio/" + stem + ".wav"
    with urllib.request.urlopen(url, timeout=12) as r:
        buf = r.read(550000)
    assert hashlib.sha256(buf).hexdigest() == digest
    return decode(buf)[offset * 48000 :][:96000]


def goal():
    rt = Runtime(Path.cwd())
    endpoint = rt.url.split("/compatible-mode/")[0] + "/api/v1/services/aigc/multimodal-generation/generation"
    data = {
        "model": "qwen3-tts-flash",
        "input": {
            "text": "我现在正在采集狗叫声，想录一段犬吠音效。",
            "voice": "Cherry",
            "language_type": "Chinese",
        },
    }
    req = urllib.request.Request(
        endpoint,
        data=json.dumps(data).encode(),
        headers={"Content-Type": "application/json", "Authorization": "Bearer " + rt.key},
    )
    with urllib.request.urlopen(req, timeout=15) as r:
        url = urllib.parse.urlparse(json.load(r)["output"]["audio"]["url"])
    assert url.hostname == "dashscope-result-bj.oss-cn-beijing.aliyuncs.com"
    with urllib.request.urlopen(url._replace(scheme="https").geturl(), timeout=12) as f:
        return decode(f.read(1200000))


class Probe(Phone):
    async def upload(self):
        i = 0
        while True:
            stamp = struct.pack(">Q", int(time.monotonic() * 1000))
            if i % 10 == 0 and self.image:
                await self.ws.send(b"J" + stamp + Path(self.image + ".jpg").read_bytes())
            await self.ws.send(b"A" + stamp + self.pcm[:1920].ljust(1920, b"\0"))
            self.pcm = self.pcm[1920:]
            i += 1
            await asyncio.sleep(max(0, self.origin + 0.04 * i - time.monotonic()))

    async def input_goal(self, pcm):
        self.pcm = pcm
        end = time.monotonic() + len(pcm) / 48000
        async with asyncio.timeout(12):
            while not self.first:
                await asyncio.sleep(0.04)
        print("goal", round(self.first - end, 2), [e["type"] for e in self.events], flush=True)
        assert any(e["type"] == "saved" for e in self.events)
        assert not any(e.get("state") == "active" for e in self.events)
        await asyncio.sleep(4)

    async def stimulus(self, pcm, expect, delay=9):
        start = len(self.events)
        self.audio.clear()
        self.pcm = pcm
        at = time.monotonic()
        while time.monotonic() - at < delay and not any(e["type"] == "tip" for e in self.events[start:]):
            if self.reader.done():
                await self.reader
                raise AssertionError("early end")
            await asyncio.sleep(0.05)
        ev = self.events[start:]
        print(
            "stimulus",
            expect,
            round(time.monotonic() - at, 2),
            [x["type"] for x in ev],
            len(self.audio),
            flush=True,
        )
        assert not self.audio and not any(x["type"] in ("saved", "say", "reminder", "consent") for x in ev)
        tips = [x for x in ev if x["type"] == "tip"]
        if not expect:
            assert not tips
            return
        assert len(tips) == 1
        tip = tips[0]
        print(tip["source"], tip["text"])
        assert tip["source"] == expect and ("犬吠" if expect == "sound" else "钥匙") in tip["text"]
        t = time.monotonic()
        seconds = await asyncio.to_thread(synthesize, tip["text"])
        print("tts_ready", round(time.monotonic() - t, 2), "duration", round(seconds, 2))
        await asyncio.sleep(seconds)
        await self.ws.send("pa:" + json.dumps({"op": "tip_ack", "event": tip["event"]}))
        print("ack_sent", round(time.monotonic() - at, 2))
        await asyncio.sleep(3)
        assert sum(e["type"] == "tip" for e in self.events[start:]) == 1

    async def run(self, stage, fixtures):
        h = {
            "Authorization": "Bearer " + os.environ["VISION_TOKEN"],
            "X-Vision-Device": secrets.token_hex(16),
            "X-Vision-PA": "1",
            "X-Vision-Voice": "1",
            "X-Vision-Observe": "1",
            "X-Vision-Multimodal": "1",
            "X-Vision-Memory": "1",
            "X-Vision-Insight": "normal",
            "X-Vision-Acoustic": "1",
        }
        async with connect(URL, proxy=None, additional_headers=h) as self.ws:
            assert await asyncio.wait_for(self.ws.recv(), 12) == "ready"
            self.origin = time.monotonic()
            self.reader = asyncio.create_task(self.read())
            sender = asyncio.create_task(self.upload())
            try:
                await asyncio.sleep(1)
                if stage in ("keys", "control"):
                    await self.talk("soon" if stage == "keys" else "preference")
                    self.image = "lamp"
                    await self.stimulus(b"", None, 10)
                    self.image = "keys"
                    await self.stimulus(b"", "scene" if stage == "keys" else None, 13)
                elif stage == "vision":
                    await self.talk("other")
                    assert self.audio and not any(e["type"] == "saved" for e in self.events)
                    await self.talk("lamp", "留意")
                    await self.match("lamp", "台灯")
                else:
                    if stage == "unrelated":
                        await self.talk("soon")
                    elif stage != "empty":
                        await self.input_goal(fixtures["goal"])
                    if stage == "pause":
                        await self.talk("lamp", "留意")
                        await self.talk("pause", "暂停")
                        assert any(e.get("state") == "paused" for e in self.events)
                    if stage == "off":
                        await self.talk("quiet", "关闭")
                    if stage == "interrupt":
                        self.pcm = fixtures["bark"]
                        await asyncio.sleep(2.65)
                        self.image = "car"
                        await self.talk("visual")
                        assert self.audio
                        assert "红" in await asyncio.to_thread(
                            Runtime(Path.cwd()).transcribe, bytes(self.audio)
                        )
                        await asyncio.sleep(3)
                        assert not any(e["type"] == "tip" for e in self.events)
                    else:
                        if stage != "dogs":
                            self.image = None
                            await asyncio.sleep(2.2)
                        source = {"other": "other", "dogs": "dogs"}.get(stage, "bark")
                        await self.stimulus(fixtures[source], "sound" if stage in ("sound", "dogs") else None)
            finally:
                sender.cancel()
                self.reader.cancel()
                await asyncio.gather(sender, self.reader, return_exceptions=True)
        print("PASS", stage, flush=True)


async def run(stages):
    fixtures = {"goal": goal(), **{k: clip(k) for k in CLIPS}}
    if "overlap" in stages:
        from acoustic import WINDOW, classify

        rt = Runtime(Path.cwd())
        for name in ("en", "pet", "preference"):
            pcm = speech("v10-" + name + ".wav")[:WINDOW]
            n = min(len(pcm), len(fixtures["goal"]))
            combo = audioop.add(audioop.mul(pcm[:n], 2, 0.48), audioop.mul(fixtures["goal"][:n], 2, 0.48), 2)
            assert await classify(rt, combo, True) == "unknown"
            assert await classify(rt, pcm, True) == "foreground"
        print("PASS overlap")
        stages.remove("overlap")
    failures = []
    for stage in stages:
        print("START", stage, flush=True)
        try:
            await Probe().run(stage, fixtures)
        except Exception as e:
            failures.append(stage)
            import traceback

            print("FAIL", stage, type(e).__name__, traceback.extract_tb(e.__traceback__)[-1].lineno)
        await asyncio.sleep(2)
    if failures:
        raise SystemExit("Failed stages: " + ", ".join(failures))


if __name__ == "__main__":
    asyncio.run(run(sys.argv[1:]))
