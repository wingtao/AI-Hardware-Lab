"""Permission and timing boundaries. No operating system delivery is simulated here."""

import tempfile
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock
from local_follow import LocalFollow, calendar_time, eligible, spoken_time
from memory import ZONE, Facts
from timeline import Timeline
from natural import Natural, simple_question, observation_parts, covered
from goals import Delegate


class FollowTests(IsolatedAsyncioTestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        root = Path(d.name)
        self.store = Facts(root, "a" * 64)
        self.addCleanup(self.store.close)
        self.v = SimpleNamespace(
            memory=SimpleNamespace(store=self.store, enabled=True),
            closed=False,
            goals=None,
            session=SimpleNamespace(emit=AsyncMock(), owner="a" * 64),
        )
        self.t = self.v.timeline = Timeline(self.v, root)
        self.local = self.v.follow = LocalFollow(self.t, "c" * 32)

    async def fact(self, text, key=0):
        decision = dict(id=key, topic="报告", kind="承诺", quote=text)
        return await Natural.commit(self.v, "fact", decision, text, self.store.candidates("报告"))

    async def test_new_and_shift_and_cancel(self):
        await self.fact("我答应明天下午四点给设计组发报告")
        [first] = self.local.items()
        self.assertEqual({}, self.t.active())
        await self.local.sync()
        await self.local.sync()
        self.v.session.emit.assert_awaited_with("local", items=[first])
        self.assertEqual(2, self.v.session.emit.await_count)
        await self.fact("发报告改到明天下午五点", int(first["id"]))
        [second] = self.local.items()
        self.assertEqual(first["due"] + 3600000, second["due"])
        self.assertNotEqual(first["id"], second["id"])
        self.t.close_item(dict(id=int(second["id"]), state="取消"), "取消发报告", self.t.context("报告"))
        self.assertFalse(self.local.items())

    async def test_reconnect_rotate_revoke_forget(self):
        await self.fact("我答应十分钟内写报告")
        self.assertTrue(self.local.items())
        self.assertEqual(self.local.items(), LocalFollow(self.t, "c" * 32).items())
        self.assertFalse(LocalFollow(self.t, "d" * 32).items())
        self.v.memory.enabled = False
        self.assertFalse(self.local.items())
        self.v.memory.enabled = True
        self.store.forget("全部记忆")
        self.assertFalse(self.local.items())
        self.assertEqual(0, self.store.db.execute("SELECT count(*) FROM local_grants").fetchone()[0])

    async def test_no_backfill_or_model_authority(self):
        self.v.follow = None
        await self.fact("我答应明天上午九点写报告")
        self.v.follow = self.local
        self.assertFalse(self.local.items())
        await self.fact("我想今天下午三点出发")
        self.assertFalse(self.local.items())
        with self.assertRaises(ValueError):
            LocalFollow(self.t, "1")

    def test_clock(self):
        now = datetime(2027, 1, 1, 9, 5, tzinfo=ZONE)
        self.assertEqual(
            calendar_time("下午四点，我答应给设计组发方案", now.timestamp()),
            now.replace(hour=16, minute=0).timestamp(),
        )
        for text in [
            "早上八点交报告",
            "某天",
            "下午四点左右",
            "明天上午九点或十点",
            "星期天下午三点",
            "下周一上午九点",
            "如果下午四点",
            "明天三点",
        ]:
            self.assertIsNone(calendar_time(text, now.timestamp()), text)
        for text in [
            "他说我答应明天下午三点交稿",
            "我答应上传密码",
            "比如我答应十分钟内走",
            "我答应交稿吗？",
        ]:
            self.assertFalse(eligible(text), text)

    async def test_pending_does_not_reopen_closed(self):
        await self.fact("我答应明天上午十点交报告")
        i = int(self.local.items()[0]["id"])
        self.t.close_item(dict(id=i, state="完成"), "做完了", self.t.context("报告"))
        reply = self.t.history(dict(refs=[f"F{i}"], pending=False), self.t.context("报告"), "还有哪些没完成")
        self.assertNotIn("报告", reply)

    def test_multi_requires_complete_grounding(self):
        parts = observation_parts("看到猫就悄悄记录一次，看到台灯提醒我")
        self.assertEqual(2, len(parts))
        plans = [dict(target="台灯", actions=["speak"])]
        calls = [("delegate", dict(plans=plans))]
        self.assertFalse(covered(parts, calls))
        plans.append(dict(target="猫", actions=["speak"]))
        self.assertFalse(covered(parts, calls))
        plans[1]["actions"] = ["note"]
        self.assertTrue(covered(parts, calls))
        self.assertFalse(observation_parts("看到猫记录直到看到灯告诉我总数"))

    def test_spoken_time(self):
        start = datetime(2027, 1, 1, 9, 0, tzinfo=ZONE)
        self.assertEqual(spoken_time(start.replace(hour=16).timestamp(), start.timestamp()), "今天下午4点")
        self.assertEqual(
            spoken_time(start.replace(day=2, hour=8, minute=30).timestamp(), start.timestamp()),
            "明天上午8点半",
        )

    async def test_completion_needs_unique_evidence(self):
        await self.fact("我答应今天出门之前把钥匙带到摄影棚")
        refs = self.t.context("")
        text = "钥匙已经带到摄影棚了，这件事完成了。"
        self.assertEqual("完成", self.t.completion(text, refs)["state"])
        for negative in [
            "钥匙带到摄影棚了吗？",
            "如果钥匙带到摄影棚就算完成了",
            "这件事完成了",
            "报告整理工作已经完成了",
            "钥匙还没带到摄影棚，等我完成了",
        ]:
            self.assertIsNone(self.t.completion(negative, refs))
        await self.fact("我答应把另一把钥匙带到摄影棚")
        self.assertIsNone(self.t.completion(text, self.t.context("")))

    def test_early_budget_and_low_mode(self):
        from perception import Perception

        p = Perception(self.v, "normal")
        self.assertEqual(p.inspection_gap(120), 8)
        p.last_scene = b"prior"
        self.assertEqual(p.inspection_gap(120), 2)
        p.last_early = 120
        self.assertEqual(p.inspection_gap(173), 8)
        p.interval = 22
        self.assertEqual(p.inspection_gap(185), 22)

    def test_read_only(self):
        for text in ["你看到了什么？", "为什么天是蓝色的？", "你好，最近怎么样", "二加三等于多少？"]:
            self.assertTrue(simple_question(text))
        for text in [
            "我之前答应了什么？",
            "你可以帮我提醒吗",
            "会议有什么结果",
            "你好，忘记刚才的任务",
            "什么时候通知我",
        ]:
            self.assertFalse(simple_question(text))

    def test_exact_repeat_requires_fresh_evidence(self):
        d = SimpleNamespace(previous_sample=b"abc", previous_jpeg=b"jpeg", sample_start=10, absence={})
        plans = [dict(id=1, check=0)]
        self.assertFalse(Delegate.should_sample(d, 13, b"abc", b"jpeg", plans))
        self.assertTrue(Delegate.should_sample(d, 13, b"xyz", b"other", plans))
        d.absence[1] = 1
        self.assertTrue(Delegate.should_sample(d, 13, b"abc", b"jpeg", plans))
