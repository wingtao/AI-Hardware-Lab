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

    async def test_revision_preserves_schedule_until_a_unique_time_is_known(self):
        await self.fact("我答应明天上午九点交报告")
        [first] = self.local.items()
        key = int(first["id"])
        for change in ["交报告的时间换到明天", "交报告改到明天下午两点或四点", "交报告改到明天三点"]:
            _, changed = await self.fact(change, key)
            self.assertFalse(changed)
            self.assertEqual([first], self.local.items())
        _, changed = await self.fact("交报告的时间换到明天下午两点", key)
        self.assertTrue(changed)
        [second] = self.local.items()
        self.assertEqual(first["due"] + 5 * 3600000, second["due"])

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
            "我什么时候去送展板？",
            "我几点交报告？",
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

    def test_explicit_self_repair(self):
        now = datetime(2027, 2, 5, 9, tzinfo=ZONE)
        self.assertEqual(
            calendar_time("我答应明天早上八点交资料。不对，是上午十点交资料。", now.timestamp()),
            now.replace(day=6, hour=10).timestamp(),
        )
        for text in [
            "我答应明天上午八点交资料，不对，是上午十点拿车",
            "我答应明天上午八点交资料或上午十点交资料",
            "我答应明天上午八点交资料，不对，是上午十点让他们交资料",
        ]:
            self.assertIsNone(calendar_time(text, now.timestamp()))

    async def test_parallel_consented_promises(self):
        text = "我承诺明天早上八点拿样品，后天下午四点送资料。"
        d = dict(op="fact", kind="承诺", id=0, quote=text, topic="样品")
        await Natural.commit(self.v, "fact", d, text, {})
        self.assertFalse(self.local.items())
        d["confirmed_parts"] = True
        await Natural.commit(self.v, "fact", d, text, {})
        rows = self.local.items()
        self.assertEqual(2, len(rows))
        self.assertEqual([r["id"] for r in rows], await self.local.sync())
        self.assertEqual([], await self.local.sync())
        # A duplicate in a later row must not leave an orphan first row.
        self.assertIsNone(self.local.batch(["明天早上九点拿画笔", rows[1]["text"]]))
        self.assertEqual(rows, self.local.items())
        self.assertNotIn("画笔", self.t.show())
        self.assertFalse(LocalFollow(self.t, "d" * 32).items())

    def test_no_inferred_parallel_actions(self):
        from local_follow import separate_promises

        for text in [
            "我答应今天上午十点写稿，明天上午九点他来拿",
            "我答应今天下午三点写稿，明天上午十点如果顺利交稿",
            "我答应今天下午两点拿纸，明天上午九点发验证码",
            "我答应今天下午两点拿纸，明天上午九点送货吗？",
            "今天下午两点拿纸，明天上午九点送货",
        ]:
            self.assertFalse(separate_promises(text))

    def test_visual_plan_requires_model_and_exact_scope(self):
        from natural import visual_drafts, confirmed

        drafts = visual_drafts("看到水壶就只记录一次，看见蓝色背包时，提醒我整理。")
        self.assertEqual(["水壶", "蓝色背包"], [d["target"] for d in drafts])
        batch = [dict(target="水壶", action="note"), dict(target="蓝色背包", action="speak")]
        for bad in [batch[:1], batch[::-1], [dict(target="水壶", action="speak"), batch[1]]]:
            self.assertFalse(confirmed(drafts, [["confirm", dict(items=bad)]]))
        self.assertTrue(confirmed(drafts, [["confirm", dict(items=batch)]]))
        self.assertFalse(confirmed(drafts, [["decline", {}]]))
        for text in [
            "如果看到蓝色水壶就提醒我",
            "看到花每次提醒我浇水",
            "看到他提醒我发邮件",
            "看到猫提醒我吗",
            "别看到鸟就提醒我",
            "他说看到花提醒我",
        ]:
            self.assertFalse(visual_drafts(text))

    def test_low_budget(self):
        from perception import Perception

        p = Perception(self.v, "low")
        p.last = 40
        p.last_scene = bytes(24)
        self.assertEqual(5, p.inspection_gap(100))
        self.assertFalse(p.low_change(46, bytes([18]) * 24))
        self.assertEqual(22, p.inspection_gap(47))
        p.last = 70
        self.assertTrue(p.low_change(76, bytes([50]) * 24))
        self.assertTrue(p.low_change(77, bytes([50]) * 24))
        self.assertEqual(22, p.inspection_gap(78))
        p.last_early = p.last = 77
        self.assertEqual(22, p.inspection_gap(256))
        self.assertEqual(5, p.inspection_gap(257))

    def test_scope_of_meeting_list(self):
        from timeline import minutes_rows

        rows = minutes_rows(
            [
                (100, "行动项\n• 打样（负责人 产品组）\n• 回访（负责人 未明确）\n未决事项\n• 定价"),
                (70, "行动项\n• 旧事"),
            ]
        )
        refs = {x["ref"]: x for x in rows}
        result = self.t.history(dict(refs=["M2"]), refs, "刚才会议所有待办和未决问题有哪些？")
        for text in ("打样", "回访", "定价"):
            self.assertIn(text, result)
        self.assertNotIn("旧事", result)
        self.assertNotIn("产品组", self.t.history(dict(refs=[]), refs, "会议分给我的待办有哪些？"))

    async def test_unmatched_edit_cannot_claim_success_or_create_a_new_item(self):
        await self.fact("我答应明天上午八点买水")
        before = self.local.items()
        for op in ("chat", "fact"):
            text = "开会这件事推迟到明天上午九点"
            d = dict(topic="出发", kind="承诺", quote=text, id=0)
            reply, reset = await Natural.commit(self.v, op, d, text, {})
            self.assertTrue(reply)
            self.assertIn("没有", reply)
            self.assertFalse(reset)
            self.assertEqual(before, self.local.items())

    async def test_short_edit_must_preserve_full_original_subject(self):
        await self.fact("我约好后天上午九点把报告带到前台")
        [item] = self.local.items()
        for bad in ["带抱这件事提前到明天下午两点", "把报告弄丢了", "那个提前到明天下午两点"]:
            _, changed = await self.fact(bad, int(item["id"]))
            self.assertFalse(changed)
            self.assertEqual(self.local.items(), [item])
        _, changed = await self.fact("带报告这件事提前到明天下午两点", int(item["id"]))
        self.assertTrue(changed)
        self.assertEqual(self.local.items()[0]["text"], "我约好明天下午两点把报告带到前台")

    async def test_two_matching_items_reject_even_model_selected_id(self):
        await self.fact("我答应明天上午九点交报告")
        await self.fact("我答应后天上午九点交报告")
        items = self.local.items()
        self.assertEqual(len(items), 2)
        _, changed = await self.fact("交报告改到明天下午三点", int(items[0]["id"]))
        self.assertFalse(changed)
        self.assertEqual(self.local.items(), items)

    async def test_retry_audio_only_suggests_never_writes(self):
        await self.fact("我答应明天上午九点交报告")
        before = self.local.items()
        self.v.perception = SimpleNamespace(ear=SimpleNamespace(onset_clip=b"synthetic"))
        self.v.session.runtime = SimpleNamespace(transcribe=lambda _: "交报告这件")
        reply = await Natural.clarify_revision(self.v, "叫抱告这件事提前到明天下午两点")
        self.assertIn("交报告吗", reply)
        self.assertEqual(before, self.local.items())

    async def test_spoken_final_time(self):
        await self.fact("我保证明天上午八点交报告，不对，是上午十点交报告")
        refs = self.t.context("报告")
        reply = self.t.history(dict(refs=list(refs)), refs, "最后几点交报告？")
        self.assertIn("10点交报告", reply)
        self.assertNotIn("八点", reply)

    async def test_history_scope(self):
        await self.fact("我答应今天出门之前把报告带到车站")
        refs = self.t.context("报告")
        self.assertIn("报告", self.t.history(dict(refs=[]), refs, "今天我答应过要带什么去候车室？"))
        await self.fact("交完报告之后，我还答应核对账单")
        refs = self.t.context("报告")
        reply = self.t.history(dict(refs=list(refs)), refs, "提交文件以后我还要干什么？")
        self.assertIn("核对账单", reply)
        self.assertNotIn("报告", reply)

    async def test_user_remains_owner_of_followup(self):
        reply, _ = await self.fact("签收快件之后，我还答应核对报告")
        self.assertIn("你的承诺", reply)
        self.assertNotIn("我会", reply)
        self.assertFalse(self.local.items())

    async def test_distinct_items_are_not_automatically_replacements(self):
        await self.fact("我约好明天上午九点交研究报告")
        await self.fact("我约好后天下午两点交学习报告")
        items = self.local.items()
        self.assertEqual(2, len(items))
        _, changed = await self.fact("报告的时间改到明天下午两点", int(items[0]["id"]))
        self.assertFalse(changed)
        self.assertEqual(items, self.local.items())
