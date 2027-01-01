"""Paid holdout suite prepared after freezing 0.18. Test voices and ephemeral identities only."""

import asyncio
import audioop
from contextlib import asynccontextmanager
import os
import tempfile
import secrets
import sys
import time
from unittest.mock import patch

import day_cases
import verify_boundary as checks
import verify_day as replay

SPEECH = {
    "preamble": "等一下，要是看见那串钥匙，",
    "tail": "就提醒我带好它再出门。",
    "offer": "我约好明天下午两点把海报送去印刷厂。",
    "corrected": "送海报的时间换到后天上午十一点。",
    "query": "我什么时候去送海报？",
    "first_job": "我答应明天下午三点去取蓝色纸箱。",
    "second_job": "我保证后天上午九点去取白色纸箱。",
    "ambiguous": "取纸箱这件事提前到明天上午七点。",
    "list_jobs": "我约好哪天分别去取两个纸箱？",
    "lamp": "见到台灯的时候请提醒我调整角度。",
    "short_stop": "取消。",
    "explain": "刚才那句是旁边的人在说话。",
    "repair": "我原本说周五交稿，算了，我还没确定哪天能交。",
    "status_job": "我有确定交稿的时间吗？",
    "repair_one": "我答应后天上午九点交名册，不对，是上午十一点交名册。",
    "deadline": "最终是几点交名册？",
}
# Frozen after the final runtime hash. Do not use these as prompt examples.
SPEECH.update(
    start_clause="待会儿镜头里要是出现一只猫，",
    finish_clause="告诉我一声就行，别重复。",
    sample_lamp="看见台灯就提醒我收起尺子。",
    negative="不用了，取消吧。",
    change_mind="我保证明天上午七点送花盆。不对，是上午九点送花盆。",
    final_clock="最后我几点送花盆？",
    books="我答应明天上午十点整理相册。",
    other_edit="整理画册这件事推迟到后天中午十二点。",
    verify_book="我之前答应什么时候整理相册？",
    distant="见到钥匙，提醒我带外套。",
    chat="刚才是电台在讲话，我什么也没交代。",
)
SCENARIOS = {
    "long_pause": ["pause_pair", "@keys", "results"],
    "change": ["offer", "corrected", "/", "query"],
    "two_jobs": ["first_job", "second_job", "ambiguous", "list_jobs"],
    "stop": ["lamp", "short_stop", "@lamp", "results"],
    "background": ["overlap", "explain", "@lamp"],
    "uncertain": ["repair", "status_job"],
    "correction": ["repair_one", "deadline"],
    "pause_new": ["long_new", "@pet", "results"],
    "short_new": ["sample_lamp", "negative", "@lamp", "results"],
    "correct_new": ["change_mind", "final_clock"],
    "similar_new": ["books", "other_edit", "verify_book"],
    "others_new": ["distant_mix", "chat", "@keys"],
}


def sample(key):
    if key == "pause_pair":
        return replay.noisy("preamble") + bytes(45600) + replay.noisy("tail")
    if key == "long_new":
        return replay.noisy("start_clause") + bytes(48960) + replay.noisy("finish_clause")
    if key in ("overlap", "distant_mix"):
        # Two voices at comparable amplitudes. No foreground speaker to authorise an action.
        a, b = replay.noisy("lamp" if key == "overlap" else "distant"), replay.noisy("why")
        width = max(len(a), len(b))
        return audioop.add(*(audioop.mul(x.ljust(width, b"\0"), 2, 0.55) for x in (a, b)), 2)
    return replay.noisy(key)


async def main():
    day_cases.LINES.update(SPEECH)
    await day_cases.build()
    if sys.argv[1:] == ["prepare"]:
        return
    for name, turns in SCENARIOS.items():
        if sys.argv[2:] and name not in sys.argv[2:]:
            continue
        print("case", name, time.time(), flush=True)
        owner = secrets.token_hex(16)
        try:
            for part in " ".join(turns).split("/"):
                async with replay.session(
                    owner,
                    remind=name
                    in {"change", "two_jobs", "uncertain", "correction", "correct_new", "similar_new"},
                ) as p:
                    for key in part.split():
                        if key.startswith("@"):
                            await replay.image(p, key[1:], 9)
                        else:
                            with patch.object(checks, "noisy", sample):
                                await checks.turn(p, key)
                        await replay.show(p)
                    if key == turns[-1]:
                        await p.send("delete", id="all")
                        await asyncio.sleep(0.5)
            print("end", name, time.time(), flush=True)
        except Exception as exc:
            print("failed", name, type(exc).__name__, flush=True)
            await asyncio.sleep(5)


async def isolated():
    """No public listener, shared user state or production gateway authentication."""
    import server

    ready = asyncio.Event()
    original = server.serve

    @asynccontextmanager
    async def serve(handler, host, port, **kw):
        if host != "127.0.0.1":
            raise ValueError("loopback required")
        async with original(handler, host, 0, **kw) as socket:
            replay.URL = "ws://127.0.0.1:" + str(socket.sockets[0].getsockname()[1]) + "/ws/live"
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
            await main()
        finally:
            service.cancel()
            await asyncio.gather(service, return_exceptions=True)


if __name__ == "__main__":
    if sys.argv[1:2] not in (["new"], ["prepare"]):
        raise SystemExit("Specify prepare or new for synthetic speech")
    asyncio.run(isolated() if sys.argv[1] == "new" else main())
