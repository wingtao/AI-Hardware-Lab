"""Exercise both WebSocket hops through local sockets. No external accounts."""
import asyncio
import json
import os
import secrets
import socket
import struct
import unittest
from unittest.mock import patch

import uvicorn
from websockets.asyncio.client import connect
from websockets.asyncio.server import serve
from websockets.exceptions import InvalidStatus, ConnectionClosed

import app
from providers import OpenAI, Qwen, encoded


def packet(kind, data, stamp=1000):
    return struct.pack(">cQ", kind, stamp) + data


JPEG = b"\xff\xd8test\xff\xd9"
PCM = bytes(range(240)) * 8


class Flow(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.token = secrets.token_hex(16)
        self.enterContext(patch.dict(os.environ, VISION_TOKEN=self.token, OPENAI_API_KEY="", DASHSCOPE_API_KEY=""))
        os.environ.pop("DASHSCOPE_WORKSPACE_ID", None)
        os.environ.pop("VISION_PROVIDER", None)
        os.environ.pop("VISION_MODEL", None)
        self.sock = socket.socket()
        self.sock.bind(("127.0.0.1", 0))
        self.url = f"ws://127.0.0.1:{self.sock.getsockname()[1]}/ws/"
        config = uvicorn.Config(app.app, log_level="error", lifespan="off", ws="websockets-sansio"
                                if hasattr(uvicorn.config, "WS_PROTOCOLS") and
                                "websockets-sansio" in uvicorn.config.WS_PROTOCOLS else "websockets")
        self.server = uvicorn.Server(config)
        self.task = asyncio.create_task(self.server.serve(sockets=[self.sock]))
        async with asyncio.timeout(5):
            while not self.server.started:
                await asyncio.sleep(.01)

    async def asyncTearDown(self):
        self.server.should_exit = True
        await self.task
        self.sock.close()

    def client(self, mode):
        return connect(self.url + mode, additional_headers={"Authorization": "Bearer " + self.token}, proxy=None)

    async def test_auth(self):
        with self.assertRaises(InvalidStatus) as err:
            async with connect(self.url + "live", proxy=None):
                self.fail()
        self.assertEqual(err.exception.response.status_code, 403)

    async def test_no_key(self):
        async with self.client("live") as ws:
            self.assertEqual(await ws.recv(), "no_key")

    async def test_echo(self):
        async with self.client("echo") as ws:
            self.assertEqual(await ws.recv(), "ready")
            await ws.send(packet(b"J", JPEG))
            self.assertEqual(await ws.recv(), "frame:1")
            for _ in range(50):
                await ws.send(packet(b"A", PCM))
            self.assertEqual(await ws.recv(), PCM * 50)

    async def test_bad_frame(self):
        async with self.client("echo") as ws:
            await ws.recv()
            await ws.send(packet(b"J", b"invalid"))
            with self.assertRaises(ConnectionClosed) as err:
                await ws.recv()
            self.assertEqual(err.exception.rcvd.code, 1003)

    async def test_openai_opt_in(self):
        seen = []

        async def fake(ai):
            seen.append(json.loads(await ai.recv())["session"]["type"])
            await ai.send('{"type":"session.updated"}')
            seen.append(json.loads(await ai.recv())["audio"])
            await ai.send('{"type":"input_audio_buffer.speech_started"}')
            seen.append(json.loads(await ai.recv())["item"]["content"][0]["image_url"])
            await ai.send(json.dumps({"type":"response.output_audio.delta","delta":encoded(PCM)}))
            await ai.recv()
            await ai.send('{"type":"input_audio_buffer.speech_started"}')
            await ai.wait_closed()

        async with asyncio.timeout(6), serve(fake, "127.0.0.1", 0) as mock:
            url = f"ws://127.0.0.1:{mock.sockets[0].getsockname()[1]}"
            with patch.object(OpenAI, "endpoint", url), patch.dict(os.environ, VISION_PROVIDER="openai", OPENAI_API_KEY="local-test"):
                async with self.client("live") as ws:
                    self.assertEqual(await ws.recv(), "ready")
                    await ws.send(packet(b"J", b"\xff\xd8old\xff\xd9"))
                    await ws.send(packet(b"J", JPEG))
                    await ws.send(packet(b"A", PCM))
                    self.assertEqual(await ws.recv(), "interrupt")
                    self.assertEqual(await ws.recv(), PCM)
                    await ws.send(packet(b"A", PCM, stamp=4000))
                    self.assertEqual(await ws.recv(), "interrupt")
                    self.assertEqual(await ws.recv(), "stale")
            self.assertEqual(seen, ["realtime", encoded(PCM), "data:image/jpeg;base64," + encoded(JPEG)])

    async def test_qwen_default(self):
        received = []

        async def fake(ai):
            received.append(ai.request.path)
            received.append(ai.request.headers["Authorization"])
            received.append(json.loads(await ai.recv()))
            await ai.send('{"type":"session.updated"}')
            received.append(json.loads(await ai.recv()))
            await ai.send('{"type":"input_audio_buffer.speech_started"}')
            received.append(json.loads(await ai.recv()))
            await ai.send(json.dumps({"type": "response.audio.delta", "delta": encoded(PCM)}))
            await ai.recv()
            await ai.send('{"type":"error"}')
            await ai.wait_closed()

        async with asyncio.timeout(6), serve(fake, "127.0.0.1", 0) as mock:
            url = f"ws://127.0.0.1:{mock.sockets[0].getsockname()[1]}/api-ws/v1/realtime"
            with patch.object(Qwen, "endpoint", url), patch.dict(os.environ, DASHSCOPE_API_KEY="local-test"):
                async with self.client("live") as ws:
                    self.assertEqual(await ws.recv(), "ready")
                    await ws.send(packet(b"J", JPEG))
                    await ws.send(packet(b"A", PCM))
                    self.assertEqual(await ws.recv(), "interrupt")
                    self.assertEqual(await ws.recv(), PCM)
                    await ws.send(packet(b"A", PCM))
                    self.assertEqual(await ws.recv(), "model_error")
        path, auth, setup, audio, image = received
        self.assertEqual(path, "/api-ws/v1/realtime?model=qwen3.5-omni-flash-realtime")
        self.assertEqual(auth, "Bearer local-test")
        self.assertEqual(setup["type"], "session.update")
        config = setup["session"]
        self.assertNotIn("voice", config)
        self.assertEqual(config["audio"]["input"]["format"]["sample_rate"], 16000)
        self.assertEqual(config["audio"]["output"]["format"]["sample_rate"], 24000)
        self.assertEqual(config["turn_detection"]["type"], "server_vad")
        self.assertEqual(audio["type"], "input_audio_buffer.append")
        self.assertNotEqual(audio["audio"], encoded(PCM))
        self.assertEqual(image["type"], "input_image_buffer.append")
        self.assertEqual(image["image"], encoded(JPEG))
        self.assertEqual(len({e["event_id"] for e in (setup, audio, image)}), 3)

    async def test_no_implicit_fallback(self):
        with patch.dict(os.environ, OPENAI_API_KEY="unused"):
            async with self.client("live") as ws:
                self.assertEqual(await ws.recv(), "no_key")


class Workspace(unittest.TestCase):
    def test_workspace_host(self):
        with patch.dict(os.environ, DASHSCOPE_WORKSPACE_ID="llm-example"):
            self.assertEqual(Qwen().endpoint, "wss://llm-example.cn-beijing.maas.aliyuncs.com/api-ws/v1/realtime")
            del os.environ["DASHSCOPE_WORKSPACE_ID"]
            self.assertEqual(Qwen().endpoint, "wss://dashscope.aliyuncs.com/api-ws/v1/realtime")

    def test_reject_url_or_empty_workspace(self):
        for value in ("", "other.example", "llm-x/redirect", "llm-x@other", "x" * 64):
            with self.subTest(value=value), patch.dict(os.environ, DASHSCOPE_WORKSPACE_ID=value):
                with self.assertRaises(ValueError):
                    Qwen()


class Audio(unittest.TestCase):
    def test_streaming_rate(self):
        import base64
        qwen = Qwen()
        converted = 0
        for _ in range(25):
            event = qwen.audio(PCM)
            if event:
                converted += len(base64.b64decode(json.loads(event)["audio"]))
        # One second of audio minus the streaming filter's small tail.
        self.assertAlmostEqual(converted, 32000, delta=1280)
