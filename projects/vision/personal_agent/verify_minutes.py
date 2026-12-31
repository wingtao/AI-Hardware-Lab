"""Explicit paid integration test. Generated speech, isolated synthetic device, no saved audio."""

import asyncio
import json
import os
from pathlib import Path
import secrets
import struct
import sys
import time
import urllib.request
import urllib.parse
from websockets.asyncio.client import connect
from runtime import Runtime
from verify_acoustic import decode
from verify_live import URL

DISCUSSION = [
    "咱们讨论一下新品发布。第一项决定，首批只在上海试点。",
    "第二项决定，包装采用蓝色方案。由设计组在周五前提交样稿。",
    "更正一下，蓝色方案取消，最终决定包装改成绿色方案。",
    "还有一个任务，需要整理试点反馈，负责人和截止时间都还没定。",
    "预算要不要增加还没决定，等下次再讨论。",
]
END = "今天就聊到这里吧。"


def generate(text, voice):
    rt = Runtime(Path.cwd())
    url = rt.url.split("/compatible-mode/")[0] + "/api/v1/services/aigc/multimodal-generation/generation"
    data = dict(model="qwen3-tts-flash", input=dict(text=text, voice=voice, language_type="Chinese"))
    req = urllib.request.Request(
        url,
        data=json.dumps(data).encode(),
        headers={"Authorization": "Bearer " + rt.key, "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=18) as r:
        audio = urllib.parse.urlparse(json.load(r)["output"]["audio"]["url"])
    assert audio.hostname == "dashscope-result-bj.oss-cn-beijing.aliyuncs.com"
    with urllib.request.urlopen(audio._replace(scheme="https").geturl(), timeout=12) as f:
        return decode(f.read(1200000))


async def fixtures(phrases):
    sem = asyncio.Semaphore(2)

    async def one(i, text):
        async with sem:
            return await asyncio.to_thread(generate, text, ["Cherry", "Ethan"][i % 2])

    return await asyncio.gather(*(one(i, text) for i, text in enumerate(phrases)))


class Probe:
    def __init__(self, ws):
        self.ws = ws
        self.ev = []
        self.queue = asyncio.Queue()

    async def read(self):
        async for msg in self.ws:
            assert isinstance(msg, str), "unexpected audio reply"
            d = json.loads(msg)
            assert "stage" in d and "type" not in d
            self.ev.append(d)
            print(
                "stage",
                d["stage"],
                d.get("count", ""),
                d.get("last", ""),
                str(d.get("body", ""))[:300] if d["stage"] == "saved" else "",
                flush=True,
            )
            await self.queue.put(d)

    async def wait(self, *stages, timeout=24):
        async with asyncio.timeout(timeout):
            while True:
                if self.task.done():
                    await self.task
                    raise AssertionError("early end")
                event = await self.queue.get()
                if event["stage"] in stages:
                    return event

    async def send(self, op, **kw):
        await self.ws.send(json.dumps(dict(op=op, **kw), ensure_ascii=False))

    async def say(self, pcm):
        start = time.monotonic()
        data = pcm + bytes(64000)
        for i in range(0, len(data), 1920):
            await self.ws.send(
                b"A" + struct.pack(">Q", int(time.monotonic() * 1000)) + data[i : i + 1920].ljust(1920, b"\0")
            )
            await asyncio.sleep(max(0, start + (i + 1920) / 48000 - time.monotonic()))

    async def run(self, stage, sounds, identity):
        self.task = asyncio.create_task(self.read())
        try:
            await self.wait("ready")
            if stage in ("get", "gone", "remove"):
                await self.send("search", query="上海")
                items = (await self.wait("list"))["items"]
                if stage == "gone":
                    assert not items
                else:
                    assert len(items) == 1
                    key = items[0]["id"]
                    await self.send("get", id=key)
                    body = (await self.wait("entry"))["body"]
                    assert "绿色" in body and "反馈" in body
                    if stage == "remove":
                        await self.send("edit", id=key, body=body + "\n补充核对")
                        assert "补充核对" in (await self.wait("edited"))["body"]
                        await self.send("delete", id=key)
                        await self.wait("deleted")
                return
            await self.send("begin", consent=False)
            await self.wait("denied")
            await self.send("begin", consent=True, folder="模拟讨论")
            await self.wait("active")
            if stage == "pause":
                await self.say(sounds[0])
                await self.wait("paused")
                await self.ws.send(b"A" + bytes(8 + 1920))
                await self.send("control", consent=True)
                await self.wait("control")
                await self.say(sounds[1])
                await self.wait("active")
                await self.say(sounds[2])
                await self.wait("discarded")
                assert not any(e["stage"] in ("saved", "segment") for e in self.ev)
                return
            for clip in sounds:
                if stage == "button":
                    start = time.monotonic()
                    for i in range(0, len(clip), 1920):
                        await self.ws.send(b"A" + struct.pack(">Q", i) + clip[i : i + 1920])
                        await asyncio.sleep(max(0, start + (i + 1920) / 48000 - time.monotonic()))
                    await self.send("finish")
                else:
                    await self.say(clip)
            t = time.monotonic()
            out = await self.wait("saved", "empty", "retry", timeout=72)
            print("wait_s", round(time.monotonic() - t, 2))
            if stage in ("timeout", "button"):
                assert out["stage"] == "saved" and "上海" in out["body"]
                await self.send("delete", id=out["id"])
                await self.wait("deleted")
            elif stage in ("chat", "idle"):
                assert out["stage"] == "empty"
            else:
                assert out["stage"] == "saved"
                body = out["body"]
                assert "绿色" in body and "蓝色" not in body and "上海" in body and "预算" in body
                assert "反馈" in body and "负责人 未明确，截止 未明确" in body
                assert "设计组" in body and "周五" in body
                assert any(e["stage"] == "draft" and e["body"] for e in self.ev)
                await self.send("finish")
                await self.send("search", query="模拟讨论")
                assert len((await self.wait("list"))["items"]) == 1
        finally:
            self.task.cancel()
            await asyncio.gather(self.task, return_exceptions=True)


async def main(stage):
    device = Path("notes-test-id")
    if stage in ("work", "chat", "idle", "pause", "timeout", "button"):
        device.write_text(secrets.token_hex(16))
    phrases = {
        "work": DISCUSSION + [END],
        "button": [DISCUSSION[0]],
        "timeout": [DISCUSSION[0]],
        "chat": ["今天的天气不错。", "是啊，散步真舒服。", END],
        "idle": ["午饭吃得挺好。"],
        "pause": ["暂停记录。", "继续记录。", "撤销记录。"],
    }.get(stage, [])
    sounds = await fixtures(phrases)
    h = {
        "Authorization": "Bearer " + os.environ["VISION_TOKEN"],
        "X-Vision-Device": device.read_text(),
        "X-Vision-PA": "1",
        "X-Vision-Notes": "1",
    }
    async with connect(URL, proxy=None, additional_headers=h) as ws:
        await Probe(ws).run(stage, sounds, device)
    print("PASS", stage)


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1]))
