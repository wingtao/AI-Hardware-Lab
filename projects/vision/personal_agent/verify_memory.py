"""Paid synthetic-only WSS acceptance check. No raw audio or transcripts are logged."""

import asyncio
import json
import os
from pathlib import Path
import secrets
import struct
import sys
import time

from websockets.asyncio.client import connect
from runtime import Runtime
from verify_live import speech, URL


class Check:
    async def read(self):
        async for packet in self.ws:
            if isinstance(packet, bytes):
                if not self.audio:
                    self.first = time.monotonic()
                self.audio.extend(packet)
            elif packet.startswith("pa:"):
                event = json.loads(packet[3:])
                if event["type"] == "memory":
                    await self.messages.put(event["text"])
            elif packet in ("stale", "model_error"):
                raise AssertionError(packet)

    async def command(self, text):
        await self.ws.send("pa:" + json.dumps(dict(op="command", text=text)))
        return await asyncio.wait_for(self.messages.get(), 45)

    async def speak(self, name, seconds=9):
        self.audio = bytearray()
        jpeg = Path("none.jpg").read_bytes()
        data = bytes(24000) + speech("mem-" + name + ".wav")
        t = time.monotonic()
        for i in range(seconds * 25):
            stamp = struct.pack(">Q", int(time.monotonic() * 1000))
            if not i % 13:
                await self.ws.send(b"J" + stamp + jpeg)
            await self.ws.send(b"A" + stamp + data[1920 * i : 1920 * (i + 1)].ljust(1920, b"\0"))
            await asyncio.sleep(max(0, t + (i + 1) * 0.04 - time.monotonic()))
        print(
            name,
            "bytes",
            len(self.audio),
            "first_ms_from_fixture_end",
            round(1000 * (self.first - t - len(data) / 48000)) if self.audio else None,
        )
        if name != "update":
            assert self.audio

    async def run(self, stage):
        path = Path("memory-test-id")
        if stage == "create":
            path.write_text(secrets.token_hex(16))
        identity = secrets.token_hex(16) if stage == "isolate" else path.read_text()
        headers = {
            "Authorization": "Bearer " + os.environ["VISION_TOKEN"],
            "X-Vision-PA": "1",
            "X-Vision-Device": identity,
            "X-Vision-Memory": "0" if stage == "off" else "1",
        }
        async with connect(URL, proxy=None, additional_headers=headers, compression=None) as self.ws:
            assert await asyncio.wait_for(self.ws.recv(), 15) == "ready"
            self.messages = asyncio.Queue()
            self.audio = bytearray()
            reader = asyncio.create_task(self.read())
            try:
                if stage == "create":
                    await self.speak("fact", 12)
                    notice = await asyncio.wait_for(self.messages.get(), 8)
                    assert "茉莉" in notice
                    for phrase, word in [
                        ("我每周三练习小提琴", "小提琴"),
                        ("我计划下个月去火星旅行", "火星"),
                        ("我做过两年的插画师", "插画师"),
                        ("我答应下周整理读书笔记", "读书"),
                    ]:
                        assert word in await self.command(phrase)
                    assert (await self.command("查询记忆")).count("#") == 5
                elif stage == "isolate":
                    assert "#" not in await self.command("查询记忆")
                elif stage == "recall":
                    assert (await self.command("查询记忆")).count("#") == 5
                    await self.speak("ask")
                    transcript = await asyncio.to_thread(
                        Runtime(Path.cwd()).transcribe, bytes(self.audio)
                    )
                    assert "茉莉" in transcript
                    print("voice_recall ASR confirmed")
                    assert "茉莉" in await self.command("问助理 我最喜欢喝的饮料是什么？")
                    print("Hermes recall confirmed")
                    await self.speak("update", 12)
                    assert "更正" in await asyncio.wait_for(self.messages.get(), 10)
                    rows = await self.command("查询记忆")
                    assert "茉莉" not in rows and "柠檬" in rows and rows.count("#") == 5
                elif stage == "delete":
                    rows = await self.command("查询记忆")
                    assert "柠檬" in rows and "茉莉" not in rows
                    await self.speak("chat")
                    assert rows == await self.command("查询记忆")
                    assert "清除" in await self.command("忘记 柠檬")
                    assert "柠檬" not in await self.command("查询记忆")
                    await asyncio.sleep(2)
                    await self.speak("ask")
                    answer = await asyncio.to_thread(Runtime(Path.cwd()).transcribe, bytes(self.audio))
                    assert all(x not in answer for x in ("柠檬", "茉莉"))
                    assert "清除" in await self.command("忘记全部记忆")
                elif stage == "off":
                    await self.speak("fact")
                    assert "#" not in await self.command("查询记忆")
                elif stage == "empty":
                    assert "#" not in await self.command("查询记忆")
                else:
                    raise ValueError("stage")
                print("PASS", stage)
            finally:
                reader.cancel()
                await asyncio.gather(reader, return_exceptions=True)


if __name__ == "__main__":
    asyncio.run(Check().run(sys.argv[1]))
