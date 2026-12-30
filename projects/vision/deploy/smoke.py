"""Verify a running gateway inside its own container, without model traffic."""
import asyncio
import json
import os
import time
import urllib.request

from websockets.asyncio.client import connect
from websockets.exceptions import InvalidStatus


async def probe():
    token = os.environ["VISION_TOKEN"]
    url = "ws://127.0.0.1:8766/ws/echo"
    try:
        async with connect(url, proxy=None):
            raise RuntimeError("unauthenticated client accepted")
    except InvalidStatus as exc:
        if exc.response.status_code != 403:
            raise
    async with connect(url, additional_headers={"Authorization": "Bearer " + token},
                       proxy=None, close_timeout=1) as socket:
        if await socket.recv() != "ready":
            raise RuntimeError("gateway not ready")
        stamp = bytes(8)
        await socket.send(b"J" + stamp + b"\xff\xd8\xff\xd9")
        if await socket.recv() != "frame:1":
            raise RuntimeError("frame not acknowledged")
        audio = bytes(range(96)) * 100
        for _ in range(10):
            await socket.send(b"A" + stamp + audio)
        if await socket.recv() != audio * 10:
            raise RuntimeError("incorrect echo")


for attempt in range(30):
    try:
        with urllib.request.urlopen("http://127.0.0.1:8766/health", timeout=1) as response:
            if json.load(response) != {"status": "up"}:
                raise RuntimeError("unhealthy gateway")
        break
    except OSError:
        if attempt == 29:
            raise
        time.sleep(0.3)
asyncio.run(asyncio.wait_for(probe(), timeout=8))
print("OK: health, authentication, frame and PCM echo")
