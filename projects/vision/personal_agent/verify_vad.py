"""Bounded paid experiment, isolated from the live listener. Synthetic audio only."""

import asyncio
from contextlib import asynccontextmanager
import os
import secrets
import sys
import tempfile
import time
from unittest.mock import patch
import server
from natural import Natural
import day_cases
import verify_day

PHRASES = {
    "before_pause": "看到猫就悄悄记录一次，",
    "after_pause": "看到台灯时提醒我检查亮度。",
    "short": "取消。",
}


async def turn(p, key, audio=None):
    chunk = verify_day.noisy(key) if audio is None else audio
    p.first = None
    p.audio.clear()
    index = len(p.events)
    p.pcm = chunk
    stop = time.monotonic() + len(chunk) / 48000
    limit = 6 if key == "noise" else 12
    while time.monotonic() < stop + limit and (time.monotonic() < stop or p.first is None):
        await asyncio.sleep(0.05)
    await asyncio.sleep(2)
    print(
        "result",
        key,
        round(p.first - stop, 3) if p.first else None,
        len(p.audio),
        verify_day.events(p, index),
    )


async def trial(mode):
    original = Natural.configure
    receive = Natural.event

    def configure(self, session):
        original(self, session)
        if mode == "semantic_vad":
            session["turn_detection"] = {"type": mode, "threshold": 0.2, "prefix_padding_ms": 300}
        else:
            session["turn_detection"]["silence_duration_ms"] = int(mode)

    async def event(self, e):
        kind = e["type"]
        if kind == "session.updated":
            print("applied", e.get("session", {}).get("turn_detection", {}).get("type"))
        if kind == "error":
            print("error_code", e.get("error", {}).get("code"))
        if kind.endswith(("speech_started", "speech_stopped", "transcription.completed")):
            print("vad", round(time.monotonic(), 3), kind, e.get("transcript", ""))
        return await receive(self, e)

    print("test", mode, flush=True)
    with patch.object(Natural, "configure", configure), patch.object(Natural, "event", event):
        async with verify_day.session(secrets.token_hex(16)) as p:
            await turn(p, "math")
            await turn(p, "why")
            await turn(p, "noise")
            await verify_day.show(p)
            await turn(
                p, "paused", verify_day.noisy("before_pause") + bytes(40800) + verify_day.noisy("after_pause")
            )
            await verify_day.image(p, "pet", 8)
            await verify_day.image(p, "lamp", 10)
            await verify_day.show(p)
        async with verify_day.session(secrets.token_hex(16)) as p:
            await turn(p, "watch")
            await turn(p, "short")
            await verify_day.image(p, "lamp", 8)
            await verify_day.show(p)
    print("done", mode)


async def main():
    day_cases.LINES.update(PHRASES)
    await day_cases.build()
    ready = asyncio.Event()
    original = server.serve

    @asynccontextmanager
    async def serve(handler, host, port, **kwargs):
        assert host == "127.0.0.1"
        async with original(handler, host, 0, **kwargs) as socket:
            verify_day.URL = "ws://127.0.0.1:" + str(socket.sockets[0].getsockname()[1]) + "/ws/live"
            ready.set()
            yield socket

    with (
        tempfile.TemporaryDirectory() as state,
        patch.dict(
            os.environ, VISION_PA_STATE=state, VISION_EPHEMERAL=state, VISION_TOKEN=secrets.token_hex(32)
        ),
        patch.object(server, "serve", serve),
    ):
        service = asyncio.create_task(server.main())
        try:
            await asyncio.wait_for(ready.wait(), 12)
            for mode in ("650", "1250", "semantic_vad"):
                try:
                    await trial(mode)
                except Exception as exc:
                    print("failed", mode, type(exc).__name__)
                    await asyncio.sleep(5)
        finally:
            service.cancel()
            await asyncio.gather(service, return_exceptions=True)


if __name__ == "__main__":
    if sys.argv[1:] != ["synthetic"]:
        raise SystemExit("Specify synthetic to run the paid comparison")
    asyncio.run(main())
