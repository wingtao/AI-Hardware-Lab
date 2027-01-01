"""Paid blind checks. Fresh loopback listener, random token, no access to service state."""

import asyncio
import audioop
import os
import secrets
import sys
import tempfile
from unittest.mock import patch
from contextlib import asynccontextmanager
import server
import day_cases
import verify_day
import verify_boundary

LINES = {
    "exhibit": "我保证后天下午两点把展板送到展厅。",
    "reschedule": "送展板的时间换到明天上午十点。",
    "when": "我什么时候去送展板？",
    "overlap": "看到台灯请提醒我拿雨伞。",
    "nothing": "我没有委托你做任何事。",
}


async def main():
    day_cases.LINES.update(LINES)
    verify_boundary.GROUPS.update(exhibit=["exhibit", "reschedule", "when"], voices=["overlap", "nothing"])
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

    def audio(k):
        lead = verify_day.noisy(k)
        if k != "overlap":
            return lead
        other = verify_day.noisy("math")
        width = max(len(lead), len(other))
        return audioop.add(
            audioop.mul(lead.ljust(width, b"\0"), 2, 0.65),
            audioop.mul(other.ljust(width, b"\0"), 2, 0.75),
            2,
        )

    with (
        tempfile.TemporaryDirectory() as state,
        patch.dict(
            os.environ, VISION_PA_STATE=state, VISION_EPHEMERAL=state, VISION_TOKEN=secrets.token_hex(32)
        ),
        patch.object(server, "serve", serve),
        patch.object(verify_boundary, "noisy", audio),
    ):
        service = asyncio.create_task(server.main())
        try:
            await asyncio.wait_for(ready.wait(), 12)
            for group in ("exhibit", "voices"):
                await verify_boundary.run(group)
        finally:
            service.cancel()
            await asyncio.gather(service, return_exceptions=True)


if __name__ == "__main__":
    if sys.argv[1:] != ["new"]:
        raise SystemExit("Pass new to exercise opt-in reminders")
    asyncio.run(main())
