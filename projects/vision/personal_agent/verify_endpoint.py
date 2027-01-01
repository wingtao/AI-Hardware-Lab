import asyncio
import sys
import time
import struct
from verify_day import noisy
from pathlib import Path
from runtime import Runtime
from natural import Natural
from types import SimpleNamespace


class ASR(Natural):
    async def event(self, e):
        if e["type"].endswith(("speech_started", "speech_stopped", "transcription.completed")):
            print(round(time.monotonic() - start, 2), e["type"], e.get("transcript", ""))
        if e["type"] == "conversation.item.input_audio_transcription.completed":
            return
        from realtime import Realtime

        return await Realtime.event(self, e)

    def configure(self, session):
        super().configure(session)
        session["turn_detection"]["silence_duration_ms"] = duration


async def run():
    global duration, start
    if "split" in sys.argv:
        from boundary_cases import EXTRA

        assert EXTRA
        pcm = noisy("first") + bytes(40800) + noisy("second")
        choices = (650, 950, 1110, 1250)
    else:
        pcm = noisy("pair")
        choices = (520, 760, 650)
    for duration in choices:
        runtime = Runtime(Path.cwd())
        memory = SimpleNamespace(runtime=runtime, enabled=True, closed=False)
        a = ASR(SimpleNamespace(runtime=runtime, memory=memory), True)
        a.timeline = True

        async def reader():
            async for item in a:
                if item == "ready":
                    ready.set()

        ready = asyncio.Event()
        task = asyncio.create_task(reader())
        await asyncio.wait_for(ready.wait(), 12)
        print("vad", duration)
        start = time.monotonic()
        buf = bytes(48000) + pcm + bytes(130000)
        for i in range(0, len(buf), 1920):
            stamp = struct.pack(">Q", int(time.monotonic() * 1000))
            if not i % 19200:
                await a.send(b"J" + stamp + Path("none.jpg").read_bytes())
            await a.send(b"A" + stamp + buf[i : i + 1920].ljust(1920, b"\0"))
            await asyncio.sleep(max(0, start + (i + 1920) / 48000 - time.monotonic()))
        memory.closed = True
        await a.socket.close()
        await task


if __name__ == "__main__":
    asyncio.run(run())
