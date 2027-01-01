"""Paid WSS boundary cases. Reuse the same synthetic inputs on both versions."""

import asyncio
import audioop
import json
import secrets
import sys
import time
from pathlib import Path
import boundary_cases
from verify_day import session, noisy, events, image, show
from runtime import Runtime

GROUPS = {
    "pause": ["split", "status"],
    "multi": ["mixed", "both"],
    "selfedit": ["correct", "check"],
    "sequence": ["prior", "later", "/", "recall"],
    "unknown": ["other", "quote"],
    "two": ["dual", "@lamp", "@keys", "results"],
    "repeat": ["once", "@keys", "@none", "@keys", "results"],
    "held": ["hold", "replace", "pending"],
    "vision": ["@lamp", "colour", "detail"],
    "minutes": ["agenda", "decisions"],
    "os": ["device", "cancel_report"],
}
assert boundary_cases.EXTRA


async def turn(p, k):
    pcm = noisy("first") + bytes(40800) + noisy("second") if k == "split" else noisy(k)
    if k == "other":
        pcm = audioop.mul(pcm, 2, 0.25)
    pos = len(p.events)
    p.first = None
    p.audio.clear()
    p.pcm = pcm
    stop = time.monotonic() + len(pcm) / 48000
    while time.monotonic() < stop + (7 if k == "other" else 22) and (not p.first or time.monotonic() < stop):
        await asyncio.sleep(0.05)
    await asyncio.sleep(4 if k == "split" else 1.6)
    print("turn", k, round(p.first - stop, 3) if p.first else None, len(p.audio), events(p, pos))
    for e in p.events[pos:]:
        if e["type"] == "local":
            print("snapshot", k, json.dumps(e["items"], ensure_ascii=False))
    if p.audio:
        try:
            print(
                "spoken", k, (await asyncio.to_thread(Runtime(Path.cwd()).transcribe, bytes(p.audio)))[:150]
            )
        except Exception as exc:
            print("asr_error", type(exc).__name__)


async def notes(owner, phase):
    from verify_context import TEXTS, audio
    from verify_minutes import DISCUSSION, END, Probe
    from verify_live import URL
    from websockets.asyncio.client import connect
    import os

    names = [f"work{i}" for i in range(len(DISCUSSION) + 1)]
    TEXTS.update(dict(zip(names, DISCUSSION + [END])))
    pcm = await audio(names)
    headers = {
        "Authorization": "Bearer " + os.environ["VISION_TOKEN"],
        "X-Vision-Device": owner,
        "X-Vision-PA": "1",
        "X-Vision-Notes": "1",
    }
    async with connect(URL, proxy=None, additional_headers=headers) as ws:
        await Probe(ws).run(phase, list(pcm.values()), None)
    await asyncio.sleep(5)


async def run(group):
    owner = secrets.token_hex(16)
    print("case", group, time.time())
    if group == "minutes":
        await notes(owner, "work")
    todo = list(GROUPS[group])
    while todo:
        async with session(owner, remind=group in ("multi", "selfedit", "held", "os", "exhibit")) as p:
            while todo:
                k = todo.pop(0)
                if k == "/":
                    break
                if k.startswith("@"):
                    await image(p, k[1:], 3 if group == "vision" or k == "@none" else 8)
                else:
                    await turn(p, k)
                await show(p)
            if not todo and group != "minutes":
                await p.send("delete", id="all")
                await asyncio.sleep(0.5)
    if group == "minutes":
        await notes(owner, "remove")
    print("end", group, time.time())


async def main():
    if sys.argv[1] != "new":
        raise ValueError("Both builds require the opt-in local header")
    for group in sys.argv[2:]:
        try:
            await run(group)
        except Exception as exc:
            print("failed", group, type(exc).__name__)
            await asyncio.sleep(6)


if __name__ == "__main__":
    asyncio.run(main())
