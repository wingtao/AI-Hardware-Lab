"""Synthetic opt-in handoff, no live microphone."""

import asyncio
import os
import secrets
import time

from verify_minutes import generate
from verify_voice import Phone, connect, URL


async def main():
    pcm = await asyncio.to_thread(generate, "大家都同意了，开始记录工作讨论。", "Cherry")
    h = {
        "Authorization": "Bearer " + os.environ["VISION_TOKEN"],
        "X-Vision-Device": secrets.token_hex(16),
        "X-Vision-PA": "1",
        "X-Vision-Voice": "1",
        "X-Vision-Notes-Offer": "1",
        "X-Vision-Multimodal": "1",
        "X-Vision-Acoustic": "1",
        "X-Vision-Insight": "normal",
        "X-Vision-Memory": "1",
    }
    p = Phone()
    async with connect(URL, proxy=None, additional_headers=h) as p.ws:
        assert await asyncio.wait_for(p.ws.recv(), 15) == "ready"
        p.origin = time.monotonic()
        tasks = [asyncio.create_task(p.read()), asyncio.create_task(p.upload())]
        try:
            await asyncio.sleep(1)
            p.pcm = pcm
            async with asyncio.timeout(14):
                while not any(e["type"] == "minutes_enter" for e in p.events):
                    await asyncio.sleep(0.1)
            assert not p.audio and all(e["type"] in ("minutes_enter", "status") for e in p.events)
            print("PASS handoff")
        finally:
            for t in tasks:
                t.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)


if __name__ == "__main__":
    asyncio.run(main())
