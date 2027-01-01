"""Paid staged replay. Point PYTHONPATH at an immutable release before build.
Synthetic in-process input and event sink share one monotonic clock. No measured speaker."""

import asyncio
import json
import tempfile
import time
import sys
from pathlib import Path
from types import SimpleNamespace
from memory import Facts
from perception import Perception
from timeline import Timeline
from runtime import Runtime
from semantic import Router
from verify_voice import synthesize


class Trace:
    def __init__(self, router):
        self.router = router
        self.lock = router.lock
        self.log = []
        self.entered = asyncio.Event()

    async def infer(self, raw):
        start = time.monotonic()
        self.entered.set()
        result = await self.router.infer(raw)
        self.log.append((start, time.monotonic(), result.get("speak", False)))
        return result


async def trial(router, mode, phase):
    with tempfile.TemporaryDirectory() as root:
        user = "a" * 64
        db = Facts(Path(root), user)
        received = []

        async def emit(kind, **payload):
            if kind == "tip":
                received.append((time.monotonic(), payload))

        v = SimpleNamespace(
            serial=0,
            speaking=False,
            responding=False,
            closed=False,
            turn=None,
            goals=None,
            router=Trace(router),
            memory=SimpleNamespace(store=db, enabled=True),
            session=SimpleNamespace(owner=user, row=lambda: None, emit=emit),
        )
        p = v.perception = Perception(v, mode)
        t = v.timeline = Timeline(v, Path(root))
        if phase != "empty":
            assert db.add("我答应今天出门之前把钥匙带到摄影棚", "出门", "承诺", "语音", semantic=True)
            t.track(1, "我答应今天出门之前把钥匙带到摄影棚", "承诺")

        def frame(name):
            now = time.monotonic()
            v.frame = int(now * 1000), now, Path(name + ".jpg").read_bytes()

        try:
            frame("lamp")
            await p.consider()
            frame("lamp")
            await p.consider()
            assert not received
            origin = p.last
            if phase == "late":
                await asyncio.sleep(max(0, origin + p.interval - 1 - time.monotonic()))
            start = time.monotonic()
            base = len(v.router.log)
            v.router.entered.clear()
            if phase == "busy":
                p.busy_until = start + 10
            gate = None
            stop = start + p.interval + 9
            while not received and time.monotonic() < stop:
                tick = time.monotonic()
                frame("keys")
                if (
                    tick - p.last >= (p.inspection_gap(tick) if hasattr(p, "inspection_gap") else p.interval)
                    and p.free()
                    and gate is None
                ):
                    gate = tick
                job = asyncio.create_task(p.consider())
                while not job.done():
                    await asyncio.sleep(0.05)
                    if phase == "stale" and v.router.entered.is_set():
                        frame("lamp")
                    else:
                        frame("keys")
                await job
                if len(v.router.log) > base:
                    break
                if phase == "empty" and time.monotonic() - start > p.interval + 1:
                    break
                await asyncio.sleep(0.65)

            def delta(ts):
                return round(ts - start, 3) if ts else None

            out = dict(
                mode=mode,
                phase=phase,
                prior_age=round(start - origin, 3),
                gate=delta(gate),
                infer=[[delta(a), delta(b), yes] for a, b, yes in v.router.log[base:]],
                sink=None,
                proxy_start=None,
                ack=None,
            )
            if received:
                stamp, msg = received[0]
                out.update(sink=delta(stamp), relevant="钥匙" in msg["text"])
                try:
                    duration = await asyncio.to_thread(synthesize, msg["text"])
                except (OSError, TimeoutError) as exc:
                    out.update(synthesis_error=type(exc).__name__)
                    print("phase", json.dumps(out), flush=True)
                    return
                out.update(proxy_start=delta(time.monotonic()))
                await asyncio.sleep(duration)
                if p.ack(msg["event"]):
                    out.update(ack=delta(time.monotonic()))
            print("phase", json.dumps(out), flush=True)
        finally:
            db.close()


async def main():
    router = Router(Runtime(Path.cwd()))
    try:
        await router.warm()
        for mode, phase in [
            ("normal", "early"),
            ("normal", "late"),
            ("low", "early"),
            ("low", "late"),
            ("normal", "empty"),
            ("normal", "busy"),
            ("normal", "stale"),
            ("low", "stale"),
            ("low", "busy"),
            ("low", "empty"),
        ]:
            if not sys.argv[1:] or mode + "-" + phase in sys.argv[1:]:
                await trial(router, mode, phase)
    finally:
        await router.close()


if __name__ == "__main__":
    asyncio.run(main())
