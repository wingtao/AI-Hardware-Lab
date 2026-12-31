import asyncio
import json
from pathlib import Path
import tempfile
import time
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock

from memory import Facts, Memory, eligible
from realtime import Realtime


class FactsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.now = 1000000

    def open(self, owner="a"):
        store = Facts(self.root, owner * 64, lambda: self.now)
        self.addCleanup(store.close)
        return store

    def test_legacy_migration_and_removal(self):
        p = self.root / ("a" * 64) / "memories" / "USER.md"
        p.parent.mkdir(parents=True)
        p.write_text("我喜欢猫\n§\n我喜欢狗")
        self.assertEqual(2, len(self.open().rows()))
        s = self.open()
        self.assertEqual(2, len(s.rows()))
        self.assertTrue(s.forget("猫咪") is False)
        self.assertTrue(s.forget("喜欢猫"))
        self.assertEqual(p.read_text(), "我喜欢狗")
        self.assertEqual(1, len(self.open().rows()))
        s.forget("全部记忆")
        self.assertFalse(self.open().rows())

    def test_restart_isolation_relevance(self):
        s = self.open()
        s.add("我喜欢露营", "户外运动", "偏好", "语音")
        s.add("我学过长笛", "乐器", "经历", "文字")
        self.assertEqual(2, len(self.open().rows()))
        self.assertIn("长笛", self.open().context("我的乐器")[0])
        self.assertFalse(s.context("甜点"))
        self.assertFalse(self.open("b").rows())

    def test_expiry(self):
        s = self.open()
        s.add("我计划明天去散步", "锻炼", "计划", "语音")
        self.now += 3 * 86400
        self.assertFalse(s.context())

    def test_no_partial_or_ambiguous_forget(self):
        s = self.open()
        for fruit in ("苹果", "橙子"):
            s.add("我喜欢" + fruit, "水果", "偏好", "语音")
        self.assertFalse(s.forget("喜欢"))
        self.assertFalse(s.forget(""))
        self.assertEqual(2, len(s.rows()))

    def test_filter(self):
        for text in (
            "我家密码是演示",
            "我的朋友住在月球",
            "我也许喜欢音乐",
            "比如我在东京",
            "我喜欢面条吗？",
            "我不确定能否参加",
            "今天天气不错",
            "我不要记住这件事",
        ):
            self.assertFalse(eligible(text), text)


class Dialog(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.facts = Facts(Path(self.tmp.name), "a" * 64)
        self.out = AsyncMock()
        self.calls = []
        self.extract = lambda text: dict(quote=text, topic="饮料", kind="偏好")

        def complete(payload):
            self.calls.append(payload)
            text = json.loads(payload["messages"][1]["content"])["本次发言"]
            return json.dumps({"items": [self.extract(text)]})

        self.mem = Memory(self.facts, SimpleNamespace(complete=complete), self.out, True)
        self.live = Realtime(self.mem)
        self.addAsyncCleanup(self.mem.close)

    async def say(self, text, source="语音"):
        await self.mem.submit(text, source)
        await asyncio.wait_for(self.mem.jobs.join(), 2)

    async def test_final_only(self):
        event = dict(item_id="1", transcript="我喜欢柠檬茶")
        for kind in (
            "response.audio_transcript.done",
            "conversation.item.input_audio_transcription.delta",
        ):
            await self.live.event(dict(type=kind, **event))
        for _ in range(2):
            await self.live.event(
                dict(type="conversation.item.input_audio_transcription.completed", **event)
            )
        await self.mem.jobs.join()
        self.assertEqual(1, len(self.calls))
        self.assertIn("柠檬茶", self.facts.show())

    async def test_dedup_and_correction(self):
        await self.say("我喜欢喝绿茶")
        await self.say("我喜欢喝绿茶。")
        self.assertEqual(1, len(self.facts.rows()))
        await self.say("更正 #1 我喜欢喝红茶", "文字")
        self.assertNotIn("绿茶", self.facts.show())
        self.assertIn("红茶", self.facts.show())
        await self.say("忘记 #2", "文字")
        self.assertEqual([], self.facts.context())

    async def test_no_guess(self):
        self.extract = lambda t: dict(quote="我喜欢喝咖啡", topic="饮料", kind="偏好")
        await self.say("我尝过很多饮料")
        self.assertFalse(self.facts.rows())

    async def test_paused_allows_explicit_only(self):
        self.mem.enabled = False
        await self.say("我喜欢蓝色")
        self.assertFalse(self.calls)
        await self.say("记住我喜欢蓝色", "文字")
        self.assertIn("蓝色", self.facts.show())

    async def test_inflight_deletion_barrier(self):
        self.mem.runtime.complete = lambda p: (
            time.sleep(0.1) or '{"items":[{"quote":"我爱喝茶","topic":"饮料","kind":"偏好"}]}'
        )
        await self.mem.submit("我爱喝茶", "语音")
        await asyncio.sleep(0.01)
        await self.mem.submit("我爱喝茶", "语音")
        await self.say("忘记全部记忆", "文字")
        self.assertFalse(self.facts.rows())

    async def test_no_frames_or_questions(self):
        for _ in range(100):
            await self.live.send(b"J" + bytes(8) + b"\xff\xd8\xff\xd9")
        await self.say("今天天气怎么样？")
        self.assertFalse(self.calls)

    async def test_audio_independent(self):
        self.mem.runtime.complete = lambda p: (time.sleep(0.25) or '{"items":[]}')
        self.live.socket = AsyncMock()
        async with asyncio.timeout(0.15):
            await self.mem.submit("我爱喝茶", "语音")
            await asyncio.sleep(0.01)
            await self.live.send(b"A" + bytes(8 + 1920))
            self.live.socket.send.assert_awaited()
            self.assertFalse(self.mem.worker.done())
        await self.mem.jobs.join()

    async def test_cancel_cannot_write(self):
        self.mem.runtime.complete = lambda p: (
            time.sleep(0.08) or '{"items":[{"quote":"我爱喝茶","topic":"饮料","kind":"偏好"}]}'
        )
        await self.mem.submit("我爱喝茶", "语音")
        await asyncio.sleep(0.01)
        await self.mem.submit("暂停记忆", "文字")
        await self.mem.submit("我爱喝茶", "语音")
        await asyncio.sleep(0.1)
        self.assertFalse(self.facts.rows())

    async def test_wrong_replacement_rejected(self):
        await self.say("我喜欢喝咖啡")
        self.extract = lambda t: dict(quote=t, topic="运动", kind="偏好", replace=1)
        await self.say("我喜欢慢跑")
        self.assertIn("咖啡", self.facts.show())

    async def test_legacy_query_scope(self):
        await self.say("记住我喜欢猫", "文字")
        await self.say("我喜欢喝茶")
        await self.say("查询偏好", "文字")
        self.assertEqual(self.out.await_args.kwargs["text"], "我喜欢猫")
        await self.say("忘记偏好", "文字")
        self.assertIn("喝茶", self.facts.show())

    async def test_reset_on_forget(self):
        self.live.socket = AsyncMock()
        self.mem.refresh = self.live.refresh
        await self.say("我爱喝茶")
        socket = self.live.socket
        await self.say("忘记 #1", "文字")
        socket.close.assert_awaited()
        self.assertFalse(self.facts.context())
