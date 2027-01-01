"""Local invariants, independent of paid integration tests."""

import tempfile
from pathlib import Path
import time
import unittest
from goals import Ledger


def plan(target="猫", **fields):
    return dict(
        dict(
            id=0,
            target=target,
            condition="看到" + target,
            intent="记录",
            quote=target,
            actions=["note"],
            limit=0,
            source="vision",
            seconds=0,
            minutes="",
        ),
        **fields,
    )


class Goals(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.book = Ledger(self.root, "a")
        self.addCleanup(lambda: self.book.close())

    def test_scope_atomicity(self):
        for bad in [
            dict(actions=["shell"]),
            dict(actions=["todo"]),
            dict(seconds=3000),
            dict(source="sound"),
            dict(minutes="灯"),
            dict(id=7),
            dict(actions=["speak"], quote="灯只记录"),
        ]:
            with self.assertRaises(ValueError):
                self.book.grant([plan(), plan("灯", **bad)], "猫和灯只记录", False)
            self.assertEqual([], self.book.plans)

    def test_progress_uses_ledger(self):
        b = self.book
        b.grant([plan("花", limit=1), plan("猫", limit=1, actions=["speak"])], "花和猫", False)
        b.record(1, dict(note="花"), "hit", time.time())
        e = b.record(2, dict(speak="有猫"), "hit", time.time())
        self.assertIn("已记录", b.progress([1, 2]))
        self.assertIn("播放尚未确认", b.progress([2]))
        self.assertNotIn("花", b.progress([2]))
        self.assertTrue(b.ack(e["token"]))
        self.assertIn("收到播放回执", b.progress([2]))

    def test_two(self):
        b = self.book
        b.grant([plan(quote="每次猫"), plan("灯", actions=["speak"], limit=1)], "每次猫和灯", False)
        e = b.record(1, dict(note="猫"), "hit", time.time())
        self.assertFalse(b.ack(e["token"]))
        with self.assertRaises(ValueError):
            b.record(1, dict(note="猫"), "hit", time.time())
        b.grant([plan("灯", actions=["todo"], id=2)], "灯改为待办", False)
        b.manage("cancel", [2])
        self.assertEqual([("active", 1), ("cancelled", 0)], [(g["state"], g["count"]) for g in b.plans])
        b.close()
        self.book = Ledger(self.root, "a")
        self.assertEqual(["paused", "cancelled"], [g["state"] for g in self.book.plans])
        self.assertIn("猫", self.book.report([1], True)[-1])
        other = Ledger(self.root, "b")
        self.assertFalse(other.report([], True))
        other.close()
        self.book.manage("erase", [1], "删除猫")
        self.assertEqual([], self.book.report([1], True))
        self.assertEqual(2, self.book.plans[0]["id"])

    def test_ack(self):
        b = self.book
        b.grant([plan(actions=["speak"], limit=1)], "猫", False)
        e = b.record(1, dict(speak="看到猫"), "hit", time.time())
        self.assertFalse(b.ack("other"))
        self.assertTrue(b.ack(e["token"]))
        self.assertFalse(b.ack(e["token"]))
        self.assertEqual("done", b.plans[0]["state"])
        self.assertIn("已播报", b.report([], True)[-1])

    def test_ambiguous(self):
        b = self.book
        b.grant([plan(), plan("灯")], "猫和灯", False)
        with self.assertRaises(ValueError):
            b.manage("cancel", [], "取消")
        with self.assertRaises(ValueError):
            b.manage("erase", [], "删除")
        b.manage("pause", [], "全都暂停")
        b.manage("resume", [1])
        self.assertEqual(["active", "paused"], [g["state"] for g in b.plans])


class Observer(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        from types import SimpleNamespace
        from unittest.mock import AsyncMock
        from goals import Delegate

        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        d = Delegate(
            SimpleNamespace(
                camera=True,
                closed=False,
                switching=False,
                control_epoch=0,
                serial=1,
                frame=None,
                session=SimpleNamespace(owner="sim", emit=AsyncMock()),
                memory=SimpleNamespace(enabled=False),
                perception=SimpleNamespace(hearing=lambda: False, details=lambda: {"近期用户发言": ""}),
            ),
            Path(tmp.name),
        )
        d.task.cancel()
        self.addAsyncCleanup(d.close)
        self.d = d

    async def test_shared_and_debounce(self):
        import json
        from types import SimpleNamespace

        d = self.d
        self.hits = 0
        self.samples = 0
        self.state = "present"

        async def infer(payload):
            data = json.loads(payload)
            if data["mode"] == "observe":
                self.samples += 1
                return dict(
                    observations=[
                        dict(id=g["id"], state=self.state, confidence=97, evidence="桌面上")
                        for g in data["条件"]
                    ]
                )
            self.hits += 1
            return dict(
                calls=[["perform", dict(steps=[dict(action=a, text="看到目标") for a in data["allowed"]])]]
            )

        d.v.router = SimpleNamespace(infer=infer)
        d.book.grant(
            [plan(limit=2, actions=["note", "summary"]), plan("灯", limit=1, actions=["speak"])],
            "猫和灯",
            False,
        )
        for self.state in ["present", "present", "absent", "unknown", "absent", "present"]:
            await d.sample("vision", "dummy")
        self.assertEqual((6, 2, 1), (self.samples, self.hits, len(d.queue)))
        for self.state in ["absent", "absent", "present", "present"]:
            await d.sample("vision", "dummy")
        self.assertEqual([2, 1], [g["count"] for g in d.book.plans])
        self.assertEqual(2, len(d.queue))
        self.assertIn("summary", d.book.data["events"][-1]["steps"])

    async def test_silent_cannot_escalate(self):
        from unittest.mock import AsyncMock

        d = self.d
        d.book.grant([plan()], "猫", False)
        g = d.active[0]
        for a in ("speak", "todo", "shell", "external", "check"):
            d.infer = AsyncMock(
                return_value=dict(calls=[["perform", dict(steps=[dict(action=a, text="猫出现了", delay=8)])]])
            )
            await d.act(g, "猫出现了", d.guard())
        self.assertEqual([], d.book.data["events"])

    async def test_cancel_during_model(self):
        d = self.d
        d.book.grant([plan()], "猫", False)

        async def cancel(*args, **kwargs):
            await d.control(dict(op="cancel"))
            return dict(calls=[["perform", dict(steps=[dict(action="note", text="桌上有猫")])]])

        d.infer = cancel
        await d.act(d.active[0], "桌上有猫", d.guard())
        self.assertEqual([], d.book.data["events"])

    async def test_stop_is_separate_evidence(self):
        from unittest.mock import AsyncMock

        d = self.d
        d.book.grant([plan(stop_when="出现灯")], "看见猫做记录直到出现灯", False)
        d.infer = AsyncMock(
            return_value=dict(observations=[dict(id=-1, state="present", confidence=95, evidence="灯")])
        )
        await d.sample("vision", "dummy")
        self.assertEqual("done", d.book.plans[0]["state"])
        self.assertEqual(0, d.book.plans[0]["count"])

    async def test_recheck_is_bounded(self):
        from unittest.mock import AsyncMock

        d = self.d
        d.book.grant([plan(limit=1, actions=["note", "speak", "check"])], "猫出现后复查", False)
        d.infer = AsyncMock(
            return_value=dict(
                calls=[
                    [
                        "perform",
                        dict(steps=[dict(action="note", text="猫在桌上"), dict(action="check", delay=10)]),
                    ]
                ]
            )
        )
        await d.act(d.active[0], "猫在桌上", d.guard())
        self.assertTrue(d.active[0]["check"] > time.time())
        self.assertEqual([], d.queue)
        d.infer = AsyncMock(
            return_value=dict(calls=[["perform", dict(steps=[dict(action="speak", text="我没有拿到画面")])]])
        )
        await d.act(d.active[0], "猫还在桌上", d.guard(), "check", visible=True)
        self.assertIn("还能看到猫", d.queue[0]["voice"])
        self.assertFalse(d.active)
        self.assertEqual(1, len(d.queue))
        self.assertEqual(1, d.book.plans[0]["count"])

    async def test_minutes_are_scoped_and_explicit(self):
        from minutes import PrivateArchive
        from unittest.mock import AsyncMock

        d = self.d
        for owner in ("sim", "other"):
            arch = PrivateArchive(d.book.root, owner)
            arch.put("a" * 32, "测试", "上海 " + owner)
            arch.close()
        d.book.grant([plan(minutes="上海 工作纪要"), plan("灯")], "猫出现参考上海纪要，灯出现记录", False)
        d.infer = AsyncMock(return_value=dict(calls=[["wait", {}]]))
        for g in d.active:
            await d.act(g, "桌面物品", d.guard())
        self.assertEqual([["上海 sim"], []], [c.kwargs["工作纪要"] for c in d.infer.call_args_list])


class LiteralTest(unittest.TestCase):
    def test_strictly_reviewed_once_only(self):
        from goals import literal_reminder

        item = plan(
            "背包", intent="看到背包就提醒我拉好拉链", actions=["speak"], limit=1, count=0, reviewed=True
        )
        self.assertEqual("看到背包了，记得拉好拉链。", literal_reminder(item, "hit"))
        for fields in [
            dict(actions=["note"]),
            dict(reviewed=False),
            dict(count=1),
            dict(limit=2),
            dict(source="sound"),
            dict(stop_when="天黑"),
            dict(minutes="会议"),
            dict(intent="看到背包提醒我什么颜色"),
            dict(check=1),
        ]:
            self.assertIsNone(literal_reminder({**item, **fields}, "hit"))
        self.assertIsNone(literal_reminder(item, "end"))
