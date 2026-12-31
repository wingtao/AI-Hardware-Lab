import asyncio
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch
import test_voice
from minutes import Capture, PrivateArchive, command, invitation, render, archive
from meeting import Meeting


class ArchiveTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)
        self.store = PrivateArchive(self.path, "a")
        self.addCleanup(self.store.close)
        self.key = "1" * 32
        self.line = "决定试点新项目"
        self.router = SimpleNamespace(
            infer=AsyncMock(return_value={"work": True, "topic": "项目", "decisions": [self.line]})
        )
        self.session = Capture(self.router, self.store, AsyncMock(), "产品")
        self.addAsyncCleanup(self.session.discard)

    async def test_restart_and_separation(self):
        self.store.put(self.key, "产品", "内部稿")
        other = PrivateArchive(self.path, "b")
        self.addCleanup(other.close)
        self.assertFalse(other.search())
        self.assertFalse(other.get(self.key))
        with self.assertRaises(ValueError):
            other.edit(self.key, "编辑")
        other.remove(self.key)
        self.store.edit(self.key, "修改稿")
        after = PrivateArchive(self.path, "a")
        self.addCleanup(after.close)
        self.assertEqual(after.search("修改")[0]["id"], self.key)
        after.remove(self.key)
        self.store.put(self.key, "产品", "意外重放")
        self.assertFalse(self.store.search())

    async def test_lost_receipt(self):
        write = self.store.put
        n = 0

        def transient(*args):
            nonlocal n
            n += 1
            write(*args)
            if n == 1:
                raise OSError("lost reply")

        with patch.object(self.store, "put", side_effect=transient):
            await archive(self.store, self.key, "产品", "内部稿")
        self.assertEqual(n, 2)
        self.assertEqual(len(self.store.search()), 1)

    async def test_no_personal_archive(self):
        self.router.infer.return_value = {"work": False}
        await self.session.segment("今天天气好")
        await self.session.finish()
        self.assertFalse(self.store.search())

    async def test_pause_revoke(self):
        await self.session.segment("测试信息")
        await self.session.pause()
        await self.session.segment("不应听到")
        self.assertEqual(len(self.session.lines), 1)
        await self.session.discard()
        await self.session.finish()
        self.assertFalse(self.store.search())
        self.assertFalse(self.session.lines)

    async def test_private_filter(self):
        await self.session.segment("我的密码是某某")
        self.assertFalse(self.session.lines)
        self.assertTrue(self.session.partial)
        with self.assertRaises(ValueError):
            self.store.put(self.key, "../x", "ok")

    async def test_evidence(self):
        q = "需要核对反馈"
        body = render(
            {
                "work": True,
                "decisions": ["杜撰的决定"],
                "actions": [{"quote": q, "owner": "张三", "due": "明天"}],
            },
            [q],
        )
        self.assertNotIn("杜撰", body)
        self.assertIn("负责人 未明确，截止 未明确", body)
        self.assertNotIn("张三", body)

    async def test_changed_decision(self):
        q = "用旧款设计，由小王周五交稿"
        body = render(
            {
                "work": True,
                "decisions": ["用新款设计"],
                "actions": [{"quote": q, "owner": "小王", "due": "周五"}],
            },
            [q, "用新款设计"],
        )
        self.assertNotIn("旧款", body)
        self.assertIn("小王", body)

    async def test_control_only(self):
        self.assertEqual(command("小助理，暂停记录。"), "pause")
        self.assertEqual(command("继续记录"), "resume")
        self.assertEqual(command("先暂停一下这个项目"), "")
        self.assertEqual(command("今天就聊到这里吧。"), "finish")
        self.assertEqual(command("撤销记录"), "discard")
        self.assertTrue(invitation("大家都同意了，开始记录工作讨论。"))
        self.assertFalse(invitation("大家都没有同意，开始记录工作讨论。"))
        self.assertFalse(invitation("如果说大家都同意了开始记录工作讨论呢"))

    async def test_consent_required(self):
        ws = SimpleNamespace(send=AsyncMock())
        m = Meeting(ws, self.store, None, None)
        with patch("meeting.open_asr", new_callable=AsyncMock) as model:
            await m.packet(json.dumps(dict(op="begin", consent=1)))
            await m.packet(b"A" + bytes(28))
            model.assert_not_awaited()
            self.assertIsNone(m.record)

    async def test_longer_capture_updates_then_reviews_all(self):
        r = self.session
        r.lines = [self.line + str(i) for i in range(9)]
        r.revision = 9
        await r.summarize()
        r.lines.append("最后改用新项目")
        r.revision += 1
        await r.summarize()
        data = json.loads(self.router.infer.await_args.args[0])
        self.assertEqual(data["按时间排序的发言"], r.lines[-3:])
        self.assertIn("上次草稿", data)
        await r.finish()
        data = json.loads(self.router.infer.await_args.args[0])
        self.assertEqual(len(data["按时间排序的发言"]), 10)
        self.assertFalse(r.lines)

    async def test_late_asr_at_manual_end(self):
        m = Meeting(SimpleNamespace(send=AsyncMock()), self.store, None, None)
        m.record = self.session
        m.asr = SimpleNamespace(
            send=AsyncMock(),
            close=AsyncMock(),
            recv=AsyncMock(
                side_effect=[
                    json.dumps(
                        dict(
                            type="conversation.item.input_audio_transcription.completed",
                            item_id="turn",
                            transcript=self.line,
                        )
                    ),
                    json.dumps(dict(type="session.finished")),
                ]
            ),
        )
        await m.packet('{"op":"finish"}')
        self.assertEqual(1, len(self.store.search()))
        self.assertIsNone(m.asr)

    async def test_model_unconfirmed(self):
        self.router.infer.return_value = {"work": True, "decisions": ["这句话未被说过"]}
        await self.session.segment(self.line)
        await self.session.finish()
        self.assertEqual("retry", self.session.state)
        self.assertFalse(self.store.search())

    async def test_summary_retries(self):
        self.router.infer.side_effect = [TimeoutError(), {"work": True, "decisions": [self.line]}]
        await self.session.segment(self.line)
        await self.session.finish()
        self.assertEqual(self.session.state, "retry")
        await self.session.finish()
        await self.session.finish()
        self.assertEqual(len(self.store.search()), 1)
        self.assertFalse(self.session.lines)

    async def test_inflight_discard(self):
        started = asyncio.Event()

        async def slow(data):
            started.set()
            await asyncio.sleep(60)

        self.router.infer.side_effect = slow
        await self.session.segment(self.line)
        await started.wait()
        await self.session.discard()
        self.assertFalse(self.store.search())


class OfferTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = test_voice.TestVoice.asyncSetUp

    async def test_transfer_never_remembered(self):
        self.voice.notes_offer = True
        self.voice.router.infer = AsyncMock()
        await self.voice.route(0, "大家都同意了开始记录工作讨论")
        self.voice.router.infer.assert_not_called()
        self.assertTrue(self.voice.switching)
        self.assertFalse(self.store.rows())
        self.assertIn("minutes_enter", self.sent.await_args.args[0])
