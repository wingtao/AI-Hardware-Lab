import tempfile
import time
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock
from memory import Facts, ZONE
from minutes import PrivateArchive
from timeline import Timeline, deadline, minutes_rows
from perception import Perception


class TimelineTests(IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.key = "a" * 64
        self.store = Facts(self.root, self.key)
        self.addCleanup(self.store.close)
        v = SimpleNamespace(
            closed=False,
            speaking=False,
            responding=False,
            turn=None,
            goals=None,
            follow=None,
            serial=1,
            router=SimpleNamespace(lock=SimpleNamespace(locked=lambda: False)),
            memory=SimpleNamespace(enabled=True, store=self.store),
            session=SimpleNamespace(owner=self.key, emit=AsyncMock(), row=lambda: None),
        )
        self.t = v.timeline = Timeline(v, self.root)
        self.p = v.perception = Perception(v, "normal")
        self.v = v

    def add(self, text):
        self.assertTrue(self.store.add(text, "项目", "承诺", "语音", semantic=True))
        k = self.store.rows(limit=1)[0]["id"]
        self.t.track(k, text, "承诺")
        return k

    def test_deadline(self):
        now = datetime(2027, 1, 1, 10, 0, tzinfo=ZONE).timestamp()
        self.assertEqual(now + 600, deadline("我十分钟之内交稿", now))
        self.assertEqual(now + 86400 + 5 * 3600 + 1800, deadline("明天下午三点半交稿", now))
        for s in ["有空交稿", "周五", "今天三点", "稍后", "今天25点前"]:
            self.assertIsNone(deadline(s, now))

    def test_ambiguous_times(self):
        for text in [
            "今天下午三点二十",
            "今晚十二点",
            "大约十分钟后",
            "我十分钟后出发，二十分钟内交图",
            "今天下午三点一刻",
            "今天早上16点",
        ]:
            self.assertIsNone(deadline(text, time.time()), text)

    async def test_time_quote(self):
        from natural import Natural
        from timeline import stated_promise

        self.v.session.row = lambda: None
        decision = dict(kind="承诺", quote="我答应十分钟之内交稿", topic="交稿", id=0)
        await Natural.commit(self.v, "fact", decision, "我答应10分钟之内交稿。", {})
        self.assertIn("10分钟", self.t.show())
        self.assertIn("截止", self.t.show())
        for text in [
            "我答应10分钟之内交稿吗？",
            "我答应10分钟之内让他写报告",
            "我答应十分钟之内不交报告",
            "他答应十分钟之内交报告",
            "假设我答应十分钟之内交报告",
        ]:
            self.assertIsNone(stated_promise(text))

    def test_specific_requests(self):
        from natural import explicit_observation

        self.assertTrue(explicit_observation("看到台灯时，提醒我检查亮度。"))
        for text in [
            "你看到台灯时会提醒我吗？",
            "看到灯不要提醒我",
            "看到猫时提醒我吗",
            "他说看到台灯提醒我",
            "明天要带钥匙",
        ]:
            self.assertFalse(explicit_observation(text))

    def test_no_false_owner(self):
        lines = minutes_rows(
            [
                (
                    123,
                    "行动项\n• 提交稿件（负责人 设计组，截止 周五）\n• 核实预算（负责人 未明确，截止 未明确）\n未决事项\n• 扩大试点",
                )
            ]
        )
        self.assertEqual(["会议候选", "会议候选", "未决"], [x["kind"] for x in lines])
        self.assertIn("未明确", lines[1]["text"])

    def test_archive_edit_and_delete(self):
        a = PrivateArchive(self.root, self.key)
        self.addCleanup(a.close)
        key = "b" * 32
        a.put(key, "项目", "行动项\n• 整理资料")
        self.assertIn("整理资料", self.t.show())
        self.assertEqual({}, self.t.active())
        a.edit(key, "行动项\n• 整理反馈")
        self.assertNotIn("整理资料", self.t.show())
        self.assertIn("整理反馈", self.t.show())
        a.remove(key)
        self.assertNotIn("反馈", self.t.show())

    def test_closed_and_deleted(self):
        i = self.add("我答应带钥匙")
        args = dict(id=i, state="完成")
        self.t.close_item(args, "没有完成", self.t.context(""))
        self.assertIn(i, self.t.active())
        self.t.close_item(args, "已经完成了", self.t.context(""))
        self.assertFalse(self.t.active())
        self.assertIn("完成", self.t.show())
        self.assertFalse(self.store.candidates("钥匙"))
        self.assertFalse(self.store.context())
        self.store.forget("#" + str(i))
        self.assertEqual(0, self.store.db.execute("SELECT count(*) FROM followup").fetchone()[0])
        self.assertNotIn("钥匙", self.t.show())

    def test_isolation_and_optout(self):
        self.add("我答应带钥匙")
        self.v.memory.enabled = False
        self.assertNotIn("钥匙", self.t.show())
        self.assertFalse(self.t.active())
        self.v.memory.enabled = True
        second = Facts(self.root, "b" * 64)
        self.addCleanup(second.close)
        self.v.memory.store = second
        self.v.session.owner = "b" * 64
        self.assertNotIn("钥匙", Timeline(self.v, self.root).show())

    def advance(self, seconds):
        self.store.db.execute("UPDATE facts SET created=created-?", (seconds,))
        self.store.db.execute("UPDATE followup SET due=due-?", (seconds,))
        self.t.last_check = 0

    async def test_short_deadline_waits(self):
        self.add("我答应十分钟之内交报告")
        self.t.moment = AsyncMock(return_value=({"speak": False}, set()))
        self.advance(275)
        await self.t.due()
        self.t.moment.assert_not_awaited()
        self.advance(35)
        await self.t.due()
        self.t.moment.assert_awaited_once()

    async def test_mismatched_evidence(self):
        self.add("我答应十分钟之内交报告")
        self.advance(305)
        self.t.moment = AsyncMock(
            return_value=(
                dict(
                    id=32,
                    speak=True,
                    advice="检查图纸",
                    evidence="临近截止",
                    confidence=99,
                    necessity=98,
                    relevance=99,
                ),
                set(),
            )
        )
        await self.t.due()
        self.v.session.emit.assert_not_awaited()
        self.t.last_check = 0
        await self.t.due()
        self.t.moment.assert_awaited_once()

    async def test_due_only_when_free(self):
        i = self.add("我答应十分钟之内交报告")
        self.advance(305)
        self.t.moment = AsyncMock(
            return_value=(
                dict(
                    id=i,
                    speak=True,
                    advice="报告快到期了，记得检查。",
                    evidence="剩下十分钟",
                    confidence=99,
                    necessity=98,
                    relevance=99,
                ),
                {i},
            )
        )
        self.v.speaking = True
        await self.t.due()
        self.t.moment.assert_not_called()
        self.v.speaking = False
        await self.t.due()
        self.v.session.emit.assert_awaited_once()
        self.assertFalse(self.p.ack("bad"))
        self.assertTrue(self.p.ack(self.p.pending))
        self.assertFalse(self.t.active())

    async def test_decline_stale_or_interrupted(self):
        self.add("我答应十分钟之内交报告")
        self.store.db.execute("UPDATE followup SET due=?", (time.time() - 1,))
        self.assertFalse(self.t.active())
        self.add("我答应十分钟之内交图纸")
        self.advance(305)

        async def interrupt(*args):
            self.v.serial += 1
            return dict(speak=True, advice="检查图纸", confidence=99, necessity=98, relevance=99), set()

        self.t.moment = interrupt
        await self.t.due()
        self.v.session.emit.assert_not_awaited()
