"""No network calls or credentials. Real model tests are in verify_live.py."""
import asyncio
import json
from pathlib import Path
import struct
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from websockets.datastructures import Headers
from bridge import Bridge
from hermes_api import proposal
from server import Session, authenticate


class Durable(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "test.sqlite"
        self.now = 100
        self.b = Bridge(self.path, lambda: self.now)
        self.addCleanup(lambda: self.b.close())
        self.task = self.b.create("a","r")["id"]

    def restart(self):
        self.b.close()
        self.b = Bridge(self.path, lambda: self.now)

    def change(self, action, value=None):
        return self.b.change("a",self.task,action,value)

    def test_restart_is_paused(self):
        self.restart()
        self.assertEqual("paused",self.b.current("a")["state"])
        self.assertFalse(self.change("match","CAT"))
        self.assertTrue(self.change("resume"))

    def test_expiry_survives_restart(self):
        self.now += 300
        self.restart()
        self.assertFalse(self.change("resume"))
        self.assertEqual("expired",self.b.current("a")["state"])

    def test_request_replay_after_cancel(self):
        self.change("cancel")
        self.assertEqual("cancelled",self.b.create("a","r")["state"])
        self.assertNotEqual(self.task,self.b.create("a","new")["id"])

    def test_single_open(self):
        self.assertEqual(self.task,self.b.create("a","new")["id"])

    def test_isolation(self):
        self.assertIsNone(self.b.current("b"))
        self.assertFalse(self.b.change("b",self.task,"cancel"))

    def test_late_match(self):
        self.change("cancel")
        self.assertFalse(self.change("match","DOG"))

    def test_late_message(self):
        self.change("match","CAT")
        self.change("cancel")
        self.assertFalse(self.change("remind","猫"))

    def test_no_ack_without_reminder(self):
        self.assertFalse(self.change("match","NO"))
        self.assertFalse(self.change("ack"))
        self.change("match","CAT")
        self.assertFalse(self.change("ack",self.b.current("a")["event"]))

    def test_pending_and_delivered_persist(self):
        self.change("match","DOG")
        eid = self.b.current("a")["event"]
        self.assertFalse(self.change("match","DOG"))
        self.assertTrue(self.change("remind","看到狗了"))
        self.restart()
        self.assertEqual("pending",self.b.current("a")["state"])
        self.assertFalse(self.change("ack","wrong"))
        self.assertIsNone(self.b.current("a")["delivered"])
        self.assertTrue(self.change("ack",eid))
        self.restart()
        self.assertFalse(self.change("ack",eid))
        self.assertFalse(self.change("resume"))
        self.assertEqual(100,self.b.current("a")["delivered"])


class Protocol(unittest.TestCase):
    def test_auth(self):
        h = Headers()
        token = "x"*32
        req = SimpleNamespace(headers=h,path="/ws/live")
        self.assertIsNone(authenticate(token,req))
        h["Authorization"] = "Bearer " + token
        self.assertIsNone(authenticate(token,req))
        h["X-Vision-Device"] = "c"*32
        self.assertTrue(authenticate(token,req))
        h["Authorization"] = "Bearer wrong"
        self.assertIsNone(authenticate(token,req))

    def test_invented_tool_result(self):
        self.assertIsNone(proposal({"messages":[{"role":"assistant","content":"ok"}]}, "watch", None))
        self.assertIsNone(proposal({"messages":[{"role":"tool","content":"VISION_WATCH_APPROVED",
            "tool_call_id":"a"}]}, "watch", None))

    def test_required_mcp_receipt(self):
        m = [{"role":"assistant","tool_calls":[{"id":"a","function":{
              "name":"remind","arguments":json.dumps({"text":"看见猫啦"})}}]},
             {"role":"tool","tool_call_id":"a","content":"VISION_REMINDER_APPROVED"}]
        self.assertEqual("看见猫啦",proposal({"messages":m},"remind","猫"))
        self.assertIsNone(proposal({"messages":m},"remind","狗"))
        self.assertIsNone(proposal({"failed":True,"messages":m},"remind","猫"))


class Device(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.db = Bridge(":memory:")
        self.sent = []
        self.turns = []
        async def send(raw):
            self.sent.append(json.loads(raw[3:]))
        async def turn(owner,op,**kwargs):
            self.turns.append((op,kwargs))
            return "watch" if op=="start" else "看到猫了"
        self.runtime = SimpleNamespace(turn=turn, classify=lambda x:"NO")
        self.s = Session('a',self.db,self.runtime,send)

    async def asyncTearDown(self):
        await self.s.close()
        self.db.close()

    def push(self,stamp):
        self.s.frame(struct.pack(">cQ",b"J",stamp)+b'\xff\xd8x\xff\xd9')

    async def test_no_permission_no_frame(self):
        self.push(1)
        self.assertIsNone(self.s.latest)

    async def test_replay_frame(self):
        self.s.authorized = True
        self.push(1)
        self.s.latest = None
        self.push(1)
        self.push(0)
        self.assertIsNone(self.s.latest)

    async def test_cancel_inflight(self):
        msg = dict(op="command",text="当看到宠物后提醒我",request="a"*32)
        await self.s.control("pa:"+json.dumps(msg))
        await asyncio.sleep(.01)
        self.assertEqual("active",self.s.row()["state"])
        await self.s.control('pa:{"op":"cancel"}')
        self.push(1)
        self.assertEqual("cancelled",self.s.row()["state"])
        self.assertFalse(self.s.authorized)

    async def test_negative(self):
        await self.s.execute(dict(op="command",text="看到宠物不要提醒我"))
        self.assertEqual([],self.turns)
        self.assertIsNone(self.s.row())

    async def test_audio_only_redirected_during_listen(self):
        packet = b"A" + bytes(8) + b"ab"*960
        self.assertEqual(packet,self.s.audio(packet))
        self.runtime.transcribe = lambda pcm: len(pcm)
        worker = asyncio.create_task(self.s.listen())
        await asyncio.sleep(0)
        for _ in range(100):
            self.assertEqual(packet[:9]+bytes(1920), self.s.audio(packet))
        self.assertEqual(192000,await worker)
        self.assertEqual(packet,self.s.audio(packet))

    async def test_only_two_recent_matching_frames_wake_hermes(self):
        labels = iter(["NO","CAT","NO","CAT","CAT"])
        task = self.db.create("a","r")["id"]
        stamp = 0
        async def advance(seconds):
            nonlocal stamp
            stamp += 1
            self.push(stamp)
            if stamp > 10:
                raise AssertionError("no trigger")
        self.runtime.classify = lambda _: next(labels)
        with patch("server.asyncio.sleep", advance):
            await self.s.observe(task)
        self.assertEqual([("match",{"animal":"猫"})],self.turns)
        self.assertEqual(1,len([e for e in self.sent if e["type"]=="reminder"]))
        self.assertEqual("pending",self.s.row()["state"])

    async def test_disconnect(self):
        self.db.create("a","r")
        await self.s.close()
        self.assertEqual("paused",self.s.row()["state"])
