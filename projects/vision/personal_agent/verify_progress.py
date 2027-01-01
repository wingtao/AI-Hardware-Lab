"""Trace only synthetic, isolated replays. Never instrument the public process."""

import asyncio
import sys
import copy
import time
from pathlib import Path
from goals import Ledger
from unittest.mock import patch
from natural import Natural
import verify_unseen as suite


suite.SPEECH.update(
    empty_result="方才交代给你的事情有进展了吗？",
    ask_lamp="台灯那项委托进展怎么样了？",
    ask_other="你之前帮我留意的背包有结果了吗？",
    ask_cancel="台灯的任务已经取消了吗？",
    ask_play="台灯的提醒播报过了吗？",
    ask_both="刚刚托你办的两件事都处理好了吗？",
    check_same="台灯那件事办妥了吗？",
)
suite.SCENARIOS.update(
    empty_status=["empty_result"],
    active_status=["watch", "ask_lamp", "short_stop", "ask_cancel", "@lamp"],
    acknowledged=["watch", "@lamp", "ask_play", "ask_other"],
    both_status=["dual", "@lamp", "@keys", "ask_both"],
    control=["math", "why"],
    duplicate_status=["check_same"],
)


async def run():
    before = Natural.route
    release = Natural.release
    decide = Natural.decide
    commit = Natural.commit

    def state(v):
        return [(g["id"], g["target"], g["count"], g["state"]) for g in v.goals.book.plans] if v.goals else []

    def snapshot(v):
        d = v.goals
        return copy.deepcopy(
            (
                d.book.db.total_changes,
                d.book.data,
                v.memory.store.db.total_changes,
                d.version,
                d.pending,
                d.queue,
            )
        )

    async def route(v, seq, text):
        prior = snapshot(v)

        print("input", seq, text, state(v), flush=True)
        await before(v, seq, text)
        print("output", seq, state(v), "unchanged", prior == snapshot(v), flush=True)

    async def audio(v, allow):
        print("free", v.serial, allow, bool(v.proposal), flush=True)
        return await release(v, allow)

    async def decision(v, request):
        result = await decide(v, request)
        print("decision", v.serial, request.get("mode"), result.get("op"), flush=True)
        return result

    async def effect(v, op, d, text, rows):
        print("commit", v.serial, op, flush=True)
        return await commit(v, op, d, text, rows)

    # Seed only the duplicate-only replay, inside the isolated temporary store.
    start = Ledger.__init__

    def init(book, root, owner):
        start(book, root, owner)
        if sys.argv[2:] == ["duplicate_status"]:
            import tempfile

            assert Path(root).resolve().parent == Path(tempfile.gettempdir()).resolve()
            if not book.plans:
                for i in range(2):
                    item = dict(
                        id=0,
                        target="台灯",
                        quote="台灯",
                        condition="看到台灯",
                        intent="台灯",
                        source="vision",
                        actions=["note"],
                        limit=1,
                        seconds=0,
                        minutes="",
                    )
                    book.grant([item], "台灯", False)
                    book.record(i + 1, {"note": "合成记录"}, "hit", time.time())

    with (
        patch.object(Ledger, "__init__", init),
        patch.object(Natural, "route", route),
        patch.object(Natural, "release", audio),
        patch.object(Natural, "decide", decision),
        patch.object(Natural, "commit", effect),
    ):
        await suite.isolated()


if __name__ == "__main__":
    if sys.argv[1:2] != ["new"]:
        raise SystemExit("Specify new and synthetic case names")
    if not sys.argv[2:] or not set(sys.argv[2:]) <= suite.SCENARIOS.keys():
        raise SystemExit("Choose named cases")
    if "duplicate_status" in sys.argv[2:] and len(sys.argv) != 3:
        raise SystemExit("Run duplicate_status alone for the isolated fixture")
    asyncio.run(run())
