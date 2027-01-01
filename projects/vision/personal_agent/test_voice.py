import asyncio
import json
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import AsyncMock, patch
from types import SimpleNamespace

from server import Session
from bridge import Bridge
from memory import Facts, Memory
from natural import Natural
from text_model import config, deepseek


class TestVoice(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.owner = "a" * 64
        self.sent = AsyncMock()
        self.db = Bridge(":memory:")
        self.addCleanup(self.db.close)
        self.session = Session(self.owner, self.db, SimpleNamespace(detect=lambda *args: "NO"), self.sent)
        self.store = Facts(self.root, self.owner)
        self.session.memory = Memory(self.store, self.session.runtime, self.session.emit, True)
        self.voice = Natural(self.session, True)
        self.session.voice = self.voice
        self.voice.frame = (1, time.monotonic(), b"fixture")
        self.addAsyncCleanup(self.session.close)

    async def test_statement_without_subject(self):
        for kind, quote in [
            ("事实", "每周三练小提琴"),
            ("偏好", "Prefer dark roast coffee"),
            ("暂定", "下周也许去海边，还没最后决定"),
        ]:
            await self.voice.commit("fact", dict(quote=quote, kind=kind, topic="日常"), quote, {})
        self.assertEqual(3, len(self.store.rows()))
        self.assertTrue(self.store.rows()[0]["expires"])

    async def test_long_term_delete_index(self):
        for i in range(90):
            self.store.add("我写过第%d本小说" % i, "作品", "经历", "语音")
        self.assertIn(1, self.store.candidates("第0本"))
        self.assertEqual(12, len(self.store.rows()))
        self.assertTrue(self.store.forget("#1"))
        self.assertTrue(self.store.forget("全部记忆"))
        with self.store.db:
            self.assertEqual(0, self.store.db.execute("select count(*) from terms").fetchone()[0])
        other = Facts(self.root, self.owner)
        self.assertFalse(other.candidates("小说"))
        other.close()

    async def test_unknown_target(self):
        reply = await self.voice.watch("watch", dict(target="蓝色水杯"), "等看到蓝色水杯时通知一声")
        self.assertIn("蓝色水杯", reply)
        self.assertEqual("active", self.session.row()["state"])
        await self.voice.watch("pause", {}, "")
        self.assertEqual("paused", self.session.row()["state"])
        await self.voice.watch("resume", {}, "")
        self.assertEqual("active", self.session.row()["state"])
        await self.voice.watch("cancel", {}, "")
        self.assertEqual("cancelled", self.session.row()["state"])

    async def test_no_implicit_resume(self):
        await self.voice.watch("watch", dict(target="橘子"), "发现橘子告诉我")
        await self.voice.watch("pause", {}, "")
        self.voice.camera = False
        await self.voice.watch("resume", {}, "")
        self.assertEqual("paused", self.session.row()["state"])

    async def test_camera_permission_required(self):
        self.voice.camera = False
        await self.voice.watch("watch", dict(target="鸟"), "看到鸟通知我")
        self.assertIsNone(self.session.row())

    async def test_no_invented_target(self):
        await self.voice.watch("watch", dict(target="橘子"), "苹果在哪")
        self.assertIsNone(self.session.row())

    async def test_edit_resets_vendor_context_only_and_delete_discards_worker(self):
        self.voice.refresh = AsyncMock()
        self.voice.router.close = AsyncMock()
        self.voice.start = lambda: None
        await self.voice.reset(erase=False)
        self.voice.refresh.assert_awaited_once_with(True)
        self.voice.router.close.assert_not_called()
        await self.voice.reset()
        self.voice.router.close.assert_awaited_once()

    async def test_hangup_does_not_wait_for_spare(self):
        self.voice.warmup = asyncio.create_task(asyncio.sleep(60))
        await asyncio.wait_for(self.voice.close(), 1)
        self.assertTrue(self.voice.warmup.cancelled())

    async def test_no_leak_before_approval(self):
        self.voice.router.infer = AsyncMock(return_value=dict(op="watch", target="帽子"))
        await self.voice.event(dict(type="response.audio.delta", delta="YQ=="))
        self.sent.assert_not_called()
        await self.voice.route(0, "帽子出现时提醒我")
        events = [json.loads(c.args[0][3:]) for c in self.sent.await_args_list]
        self.assertEqual(["status", "say"], [e["type"] for e in events])
        self.assertEqual("active", events[0]["state"])

    async def test_chat_only_one_reply(self):
        self.voice.router.infer = AsyncMock(return_value=dict(op="chat"))
        await self.voice.event(dict(type="response.audio.delta", delta="YQ=="))
        await self.voice.route(0, "路上有红车吗")
        self.sent.assert_awaited_once_with(b"a")
        self.assertIsNone(self.session.row())

    async def test_memory_disabled(self):
        await self.voice.commit("memory_off", {}, "", {})
        await self.voice.commit("fact", dict(quote="喜欢泡茶", kind="偏好", topic="茶"), "喜欢泡茶", {})
        self.assertFalse(self.store.rows())

    async def test_error_no_transfer(self):
        self.voice.router.infer = AsyncMock(side_effect=TimeoutError)
        await self.voice.route(0, "帮我看包")
        self.assertFalse(self.session.row())
        self.assertFalse(self.voice.allowed)

    async def test_privacy(self):
        self.voice.router.infer = AsyncMock()
        await self.voice.route(0, "同事的私人电话是虚构号码")
        self.voice.router.infer.assert_not_awaited()
        self.assertFalse(self.store.rows())


class TextModelTest(unittest.TestCase):
    def setUp(self):
        p = patch.dict(
            os.environ,
            {
                "VISION_PA_PROVIDER": "deepseek",
                "DEEPSEEK_API_KEY": "test",
                "VISION_PA_MODEL": "deepseek-flash",
            },
            clear=True,
        )
        p.start()
        self.addCleanup(p.stop)
        self.settings = config("unused", "unused")
        self.payload = dict(
            messages=[{"role": "user", "content": "synthetic JSON test"}],
            response_format={"type": "json_object"},
        )

    def test_missing_key(self):
        del os.environ["DEEPSEEK_API_KEY"]
        with self.assertRaises(ValueError):
            config("unused", "unused")

    def test_network_errors_no_fallback(self):
        with patch("text_model.HTTPSConnection") as http:
            con = http.return_value
            for status in (302, 401, 429, 503):
                con.getresponse.return_value.status = status
                with self.assertRaises(RuntimeError):
                    deepseek(self.settings, self.payload)
            con.getresponse.side_effect = TimeoutError
            with self.assertRaises(TimeoutError):
                deepseek(self.settings, self.payload)
            self.assertEqual(5, con.close.call_count)

    def test_no_cross_origin_or_audio(self):
        for conf, payload in [
            ({**self.settings, "url": "https://example.com"}, self.payload),
            (self.settings, dict(messages=[dict(content=[])])),
        ]:
            with self.assertRaises(ValueError):
                deepseek(conf, payload)

    def test_json_tools(self):
        with patch("text_model.HTTPSConnection") as http:
            con = http.return_value
            res = con.getresponse.return_value
            res.status = 200
            for msg in (dict(content='{"ok":true}'), dict(tool_calls=[{"function": {"name": "test"}}])):
                res.read.return_value = json.dumps(dict(choices=[dict(message=msg)])).encode()
                payload = (
                    self.payload
                    if "content" in msg
                    else dict(messages=self.payload["messages"], tools=[{"type": "function"}])
                )
                self.assertEqual(msg, deepseek(self.settings, payload))
                body = json.loads(con.request.call_args.kwargs["body"])
                self.assertEqual({"type": "disabled"}, body["thinking"])
                self.assertNotIn("enable_thinking", body)
                self.assertEqual("deepseek-flash", body["model"])
                http.assert_called_with("api.deepseek.com", timeout=7)


class AttentionTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        from perception import Perception

        self.clock = time.monotonic()
        self.session = SimpleNamespace(emit=AsyncMock(), row=lambda: None)
        self.voice = SimpleNamespace(
            session=self.session,
            memory=SimpleNamespace(enabled=False),
            closed=False,
            turn=None,
            frame=(1, self.clock, b"data"),
            responding=False,
            router=SimpleNamespace(lock=asyncio.Lock()),
        )
        self.perception = Perception(self.voice, "normal")
        self.sample = bytes([5] * 576)
        self.perception.turn("准备去上音乐课", "fact")
        self.perception.prev = self.sample
        self.result = dict(
            speak=True,
            id=0,
            confidence=98,
            relevance=92,
            necessity=90,
            evidence="谱架上的乐谱",
            advice="谱架上有乐谱，上课前可以带上。",
        )
        self.perception.infer = AsyncMock(return_value=(self.result, {0}))
        p = patch("perception.prepare", return_value=(self.sample, "encoded"))
        p.start()
        self.addCleanup(p.stop)

    async def test_no_repeated_frame(self):
        await self.perception.consider()
        self.session.emit.assert_awaited_once()
        self.perception.last = self.perception.last_spoken = -1000
        await self.perception.consider()
        self.perception.infer.assert_awaited_once()
        self.session.emit.assert_awaited_once()

    async def test_inflight_speech_blocks_tip(self):
        async def interrupt(*args):
            self.voice.responding = True
            return self.result, {0}

        self.perception.infer.side_effect = interrupt
        await self.perception.consider()
        self.session.emit.assert_not_awaited()

    async def test_inflight_revocation(self):
        async def revoke(*args):
            self.perception.stop()
            return self.result, {0}

        self.perception.infer.side_effect = revoke
        await self.perception.consider()
        self.session.emit.assert_not_awaited()

    async def test_loud_background(self):
        self.perception.audio(b"\x00\x30" * 960)
        await self.perception.consider()
        self.perception.infer.assert_not_awaited()

    async def test_no_advice_during_watch_or_playback(self):
        self.session.row = lambda: {"state": "active"}
        await self.perception.consider()
        self.session.row = lambda: None
        self.perception.busy_until = self.clock + 5
        await self.perception.consider()
        self.perception.infer.assert_not_awaited()

    async def test_insufficient_evidence(self):
        from perception import useful

        for bad in [
            dict(id=1),
            dict(speak=False),
            dict(evidence=""),
            dict(necessity=35),
            dict(relevance=50),
            dict(confidence=60),
            dict(advice="快去吃药。"),
        ]:
            self.assertFalse(useful({**self.result, **bad}, {0}))

    async def test_hard_limit(self):
        self.perception.processed = 60
        await self.perception.loop()
        self.perception.infer.assert_not_awaited()

    async def test_off_by_default(self):
        from perception import Perception

        attention = Perception(self.voice, "")
        attention.start()
        self.assertIsNone(attention.runner)

    async def test_scene_change_during_inference(self):
        with patch("perception.prepare", side_effect=[(self.sample, "a"), (b"\xff" * 576, "b")]):
            await self.perception.consider()
        self.session.emit.assert_not_awaited()

    async def test_no_duplicate_same_intent(self):
        self.perception.times[0] = self.clock
        await self.perception.consider()
        self.session.emit.assert_not_awaited()


class WatchIntegration(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = TestVoice.asyncSetUp

    async def test_two_nonmatches_are_never_truthy(self):
        self.voice.multimodal = True
        self.voice.perception.detect = AsyncMock(return_value="NO")
        s = self.session
        task = s.bridge.create(self.owner, "req", target="水杯")["id"]
        import server

        stamp = 0

        async def advance(seconds):
            nonlocal stamp
            stamp += 1
            if stamp > 4:
                s.bridge.change(self.owner, task, "pause")
            else:
                s.latest = (time.monotonic(), b"test")

        with patch.object(server.asyncio, "sleep", advance):
            await s.observe(task)
        self.assertGreaterEqual(self.voice.perception.detect.await_count, 2)
        self.assertEqual("paused", s.row()["state"])
        self.assertIsNone(s.row()["event"])
