"""Paid replay on an isolated synthetic device. Never point at personal media."""

import asyncio
import audioop
import os
import random
import secrets
import sys
import time
from contextlib import asynccontextmanager
from pathlib import Path
from websockets.asyncio.client import connect
from day_cases import fixture
from runtime import Runtime
from verify_goals import Client
from verify_live import URL
from verify_voice import synthesize
from verify_context import run as context_test


def noisy(key):
    b = fixture(key).read_bytes()
    r = random.Random(key)
    noise = audioop.mul(r.randbytes(len(b)), 2, 0.006)
    return audioop.add(audioop.mul(b, 2, 0.08 if key == "noise" else 1), noise, 2)


def events(p, idx):
    return [
        (e["type"], e.get("text", e.get("kindName", e.get("state", ""))), len(e.get("items", [])))
        for e in p.events[idx:]
        if e["type"] != "status"
    ]


@asynccontextmanager
async def session(owner, remind=False, memory=True, tips=False):
    p = Client()
    headers = {
        "Authorization": "Bearer " + os.environ["VISION_TOKEN"],
        "X-Vision-Device": owner,
        "X-Vision-Insight": "normal" if tips else "off",
        "X-Vision-Acoustic": str(int(tips)),
    }
    for k in ["PA", "Voice", "Observe", "Multimodal", "Goals", "Notes-Offer"]:
        headers["X-Vision-" + k] = "1"
    if not memory:
        headers.update({"X-Vision-Memory": "0", "X-Vision-Timeline": "0"})
    if memory:
        headers.update({"X-Vision-Memory": "1", "X-Vision-Timeline": "1"})
        if remind and sys.argv[1] == "new":
            headers["X-Vision-Local"] = secrets.token_hex(16)
    async with connect(URL, proxy=None, additional_headers=headers) as ws:
        p.ws = ws
        assert await asyncio.wait_for(ws.recv(), 14) == "ready"
        p.origin = time.monotonic()
        tasks = [asyncio.create_task(p.upload()), asyncio.create_task(p.read())]
        try:
            await asyncio.sleep(1)
            yield p
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
    await asyncio.sleep(5)


async def utter(p, k):
    pos = len(p.events)
    pcm = noisy(k)
    p.first = None
    p.audio.clear()
    p.pcm = pcm
    end = time.monotonic() + len(pcm) / 48000
    while time.monotonic() < end + 24 and not p.first:
        await asyncio.sleep(0.08)
    await asyncio.sleep(1.45)
    print("turn", k, round(p.first - end, 3) if p.first else None, len(p.audio), events(p, pos))
    if k in ("hello", "math", "why", "color", "object", "ask") and p.audio:
        try:
            print(
                "spoken", k, (await asyncio.to_thread(Runtime(Path.cwd()).transcribe, bytes(p.audio)))[:105]
            )
        except Exception as e:
            print("transcription_error", type(e).__name__)


async def show(p):
    i = len(p.events)
    await p.send("timeline")
    await p.send("results")
    await asyncio.sleep(0.55)
    print("view", events(p, i))


async def image(p, name, wait=9):
    pos = len(p.events)
    start = time.monotonic()
    p.image = name
    while time.monotonic() - start < wait:
        actions = [e for e in p.events[pos:] if e["type"] in ("action", "tip")]
        if actions:
            break
        await asyncio.sleep(0.08)
    print("frame", name, round(time.monotonic() - start, 3), events(p, pos))
    for e in actions:
        t = time.monotonic()
        duration = await asyncio.to_thread(synthesize, e["text"])
        print("tts_proxy", round(time.monotonic() - t, 3), round(duration, 3))
        await asyncio.sleep(duration)
        await p.send(e["type"] + "_ack", event=e["event"])


async def run(case):
    print("case", case, time.time())
    owner = secrets.token_hex(16)
    if case == "meeting":
        await context_test("meeting", True)
        return
    if case == "history":
        async with session(owner) as p:
            await utter(p, "plan")
            await show(p)
    async with session(
        owner, case in ("calendar", "revoke", "finish"), case != "private", case == "history"
    ) as p:
        if case == "qa":
            for k in ("hello", "math", "why", "color", "object"):
                p.image = {"color": "lamp", "object": "keys"}.get(k, "none")
                await asyncio.sleep(0.6)
                await utter(p, k)
        elif case == "history":
            await utter(p, "ask")
            await utter(p, "done")
            await image(p, "keys", 11)
            await utter(p, "pending")
        elif case in ("watch", "pair", "edit"):
            await utter(p, "watch" if case == "edit" else case)
            if case == "edit":
                await utter(p, "edit")
            await image(p, "pet" if case == "pair" else "keys", 7)
            await image(p, "lamp", 13 if case != "edit" else 9)
        else:
            turns = {
                "talk": ["chatter", "fiction", "third", "safe", "consent"],
                "quiet": ["noise", "nosend"],
                "calendar": ["schedule", "shift", "cancel", "vague"],
                "revoke": ["tomorrow", "revoke"],
                "private": ["plan"],
                "finish": ["prompt", "cancel_report"],
            }[case]
            for k in turns:
                await utter(p, k)
                if case in ("calendar", "finish", "revoke"):
                    await show(p)
        await show(p)
        await p.send("delete", id="all")
        await asyncio.sleep(0.5)


async def main():
    for case in sys.argv[2:]:
        try:
            await run(case)
            print("end", case, time.time())
        except Exception as e:
            print("failed", case, type(e).__name__)
            await asyncio.sleep(4)


if __name__ == "__main__":
    asyncio.run(main())
