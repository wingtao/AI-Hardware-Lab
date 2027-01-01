"""Offline comparison under a virtual clock. Reuse two fixed, non-private test JPEGs."""

import asyncio
import json
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import perception


async def replay(mode, frames, seconds, cadence):
    clock = SimpleNamespace(now=0)
    clock.monotonic = lambda: clock.now
    counts = dict(calls=0, jpeg_jobs=0, base64_bytes=0)

    async def moment(image, items, kind):
        counts["calls"] += 1
        counts["base64_bytes"] += len(image)
        return dict(speak=False), set()

    def counted(frame):
        counts["jpeg_jobs"] += 1
        return prepare(frame)

    prepare = perception.prepare
    timeline = SimpleNamespace(enabled=True, active=lambda: {1: "synthetic"}, moment=moment)
    voice = SimpleNamespace(
        timeline=timeline,
        serial=0,
        responding=False,
        speaking=False,
        turn=None,
        closed=False,
        session=SimpleNamespace(row=lambda: None),
        router=SimpleNamespace(lock=asyncio.Lock()),
    )
    p = perception.Perception(voice, mode)
    with patch.object(perception, "time", clock), patch.object(perception, "prepare", counted):
        while clock.now < seconds and p.processed < 60:
            pos = int(clock.now // cadence) % 2 if cadence else 0
            voice.frame = (0, clock.now, frames[pos])
            await p.consider()
            clock.now += 0.65
    return dict(mode=mode, change_s=cadence, window_s=seconds, stop_s=round(clock.now, 1), **counts)


async def main(folder):
    frames = [(folder / (n + ".jpg")).read_bytes() for n in ("lamp", "keys")]
    for cadence in (0, 7, 26):
        for mode in ("normal", "low"):
            print(json.dumps(await replay(mode, frames, 600, cadence)), flush=True)


if __name__ == "__main__":
    asyncio.run(main(Path(sys.argv[1])))
