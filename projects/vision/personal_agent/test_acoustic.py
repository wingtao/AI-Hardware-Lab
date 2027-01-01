import asyncio
import json
import time
import unittest
from unittest.mock import AsyncMock, patch
import test_voice
from acoustic import WINDOW, label
from perception import Perception


class SoundTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        await test_voice.TestVoice.asyncSetUp(self)
        self.voice.perception = self.p = Perception(self.voice, "normal", True)
        self.ear = self.p.ear
        self.ear.previous = time.monotonic()
        self.voice.frame = None
        self.answer = dict(
            speak=True, id=0, confidence=95, relevance=97, necessity=94, advice="可以采集所需的音效。"
        )
        self.voice.router.infer = AsyncMock(return_value=self.answer)
        self.p.turn("我正在采集犬吠音效", "fact")

    async def listen(self):
        await self.p.sound("dog_bark", time.monotonic(), self.ear.generation)

    async def test_label_strict(self):
        for s in [
            "{}",
            "not json",
            "null",
            "[]",
            '{"event":"knock","confidence":true}',
            '{"event":"dog_bark","confidence":86}',
            '{"event":"forget","confidence":100}',
        ]:
            self.assertEqual("unknown", label(s))
        self.assertEqual("dog_bark", label('{"event":"dog_bark","confidence":97}'))

    async def test_consent(self):
        self.assertIsNone(Perception(self.voice, "normal").ear)
        self.assertIsNone(Perception(self.voice, "", True).ear)
        self.p.stop()
        self.p.audio(b"00" * 960)
        self.assertEqual(0, len(self.ear.buf))
        await self.listen()
        self.sent.assert_not_awaited()

    async def test_bound_and_revoke(self):
        for _ in range(200):
            self.p.audio(bytes(1920))
        self.assertEqual(len(self.ear.buf), WINDOW)
        self.p.stop()
        self.assertEqual(len(self.ear.buf), 0)

    async def test_foreground_evidence_once_per_turn(self):
        with patch("acoustic.classify", new_callable=AsyncMock, return_value="foreground") as model:
            self.ear.begin()
            self.ear.tail -= 2
            self.p.audio(b"00" * 960)
            self.p.audio(b"00" * 960)
            self.ear.finish()
            self.assertEqual("foreground", await self.ear.guard)
            model.assert_awaited_once()

    async def test_brief_peak_does_not_authorize_quiet_turn(self):
        with patch("acoustic.classify", new_callable=AsyncMock, return_value="foreground"):
            clip = (1200).to_bytes(2, "little") * 12000 + (400).to_bytes(2, "little") * 12000
            self.assertEqual(
                "quiet", await self.ear.inspect(clip, time.monotonic(), self.ear.generation, True)
            )

    async def test_vad_noise_never_becomes_speech(self):
        with (
            patch("acoustic.classify", side_effect=["ambient", "dog_bark"]) as model,
            patch.object(self.ear, "notify", new_callable=AsyncMock) as notify,
        ):
            self.ear.begin()
            self.ear.finish()
            self.assertEqual("unknown", await self.ear.guard)
            while self.ear.jobs:
                await asyncio.gather(*self.ear.jobs)
            self.assertEqual(2, model.await_count)
            self.assertEqual(1, self.ear.samples)
            notify.assert_awaited_once()

    async def test_ambient_parser_cannot_grant_foreground(self):
        self.assertEqual("unknown", label('{"event":"foreground","confidence":99}'))

    async def test_quiet_speech_veto(self):
        with patch("acoustic.classify", new_callable=AsyncMock, return_value="foreground"):
            self.ear.begin()
            self.p.audio(b"\x10\x00" * 4800)
            self.ear.finish()
            self.assertEqual("unknown", await self.ear.guard)

    async def test_nonvoice_never_a_command(self):
        for verdict in ["unknown", "knock", "unavailable"]:
            self.ear.guard = asyncio.create_task(asyncio.sleep(0, result=verdict))
            await self.voice.route(0, "记住我最喜欢喝茶，看到小猫提醒我")
        self.voice.router.infer.assert_not_awaited()
        self.assertFalse(self.store.rows())
        self.assertIsNone(self.session.row())

    async def test_ack_after_dispatch_once(self):
        await self.listen()
        self.sent.assert_awaited_once()
        tip = json.loads(self.sent.await_args.args[0][3:])
        self.assertEqual("sound", tip["source"])
        self.assertFalse(self.p.ack("bad"))
        self.assertTrue(self.p.ack(tip["event"]))
        self.assertFalse(self.p.ack(tip["event"]))
        self.assertFalse(self.store.rows())
        await self.listen()
        self.sent.assert_awaited_once()

    async def test_string_id_must_resolve_to_real_goal(self):
        from perception import plan_id

        for raw in ["0", "#0", "1", "#1", "1234"]:
            self.assertEqual(int(raw.strip("#")), plan_id(raw))
        for raw in ["+0", "id=0", "0.0", "00", "-1", "0e5", " 0", None]:
            self.assertEqual(raw, plan_id(raw))
        self.answer["id"] = "3"
        await self.listen()
        self.sent.assert_not_awaited()
        self.answer["id"] = "0"
        await self.listen()
        self.sent.assert_awaited_once()

    async def test_last_slot_then_stop(self):
        self.p.processed = 59
        await self.listen()
        self.sent.assert_awaited_once()
        self.assertEqual(60, self.p.processed)
        self.assertFalse(self.p.available())

    async def test_privacy_stop_even_when_over_budget(self):
        self.ear.turns = 80
        await self.voice.route(0, "先暂停主动建议")
        self.assertFalse(self.p.listening)
        self.voice.router.infer.assert_not_awaited()

    async def test_capture_lost(self):
        self.ear.previous -= 4
        await self.listen()
        self.sent.assert_not_awaited()

    async def test_late_ack(self):
        await self.listen()
        self.p.deadline = 0
        self.assertFalse(self.p.ack(self.p.pending))

    async def test_plan_review_has_no_task_authority(self):
        self.ear.guard = asyncio.create_task(asyncio.sleep(0, result="foreground"))
        self.voice.router.infer.side_effect = [
            {"op": "chat"},
            {"confirmed": True, "topic": "项目", "op": "watch"},
        ]
        await self.voice.route(0, "我正在为展会收集资料。")
        self.assertEqual(self.store.rows()[0]["kind"], "计划")
        self.assertIsNone(self.session.row())

    async def test_no_review_on_question(self):
        self.ear.guard = asyncio.create_task(asyncio.sleep(0, result="foreground"))
        self.voice.router.infer.return_value = {"op": "chat"}
        await self.voice.route(0, "我现在应该做什么？")
        self.voice.router.infer.assert_awaited_once()
        self.assertFalse(self.store.rows())

    async def test_no_goal(self):
        self.p.clear()
        await self.listen()
        self.voice.router.infer.assert_not_awaited()

    async def test_paused(self):
        task = self.db.create(self.owner, "req", target="台灯")["id"]
        self.db.change(self.owner, task, "pause")
        await self.listen()
        self.sent.assert_not_awaited()

    async def test_interrupt_discards_decision(self):
        async def interrupt(data):
            self.ear.begin()
            return self.answer

        self.voice.router.infer.side_effect = interrupt
        await self.listen()
        self.sent.assert_not_awaited()

    async def test_no_speculation(self):
        self.answer["advice"] = "门外有人来了"
        await self.listen()
        self.sent.assert_not_awaited()

    async def test_inflight_stop(self):
        started = asyncio.Event()

        async def stall(*_):
            started.set()
            await asyncio.sleep(30)

        with patch("acoustic.classify", side_effect=stall):
            self.ear.begin()
            self.ear.finish()
            task = self.ear.guard
            await started.wait()
            self.p.stop()
            await asyncio.gather(task, return_exceptions=True)
            self.assertTrue(task.cancelled())

    async def test_turn_cap(self):
        self.ear.turns = 80
        self.ear.begin()
        self.ear.finish()
        self.assertIsNone(self.ear.guard)
        await self.voice.route(0, "看到台灯提醒我")
        self.voice.router.infer.assert_not_awaited()
