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


def packet(kind, data, stamp=1000):
    return struct.pack(">cQ", kind, stamp) + data


JPEG = b"\xff\xd8test\xff\xd9"
PCM = bytes(range(240)) * 8


class Flow(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.token = secrets.token_hex(16)
        self.enterContext(patch.dict(os.environ, VISION_TOKEN=self.token, OPENAI_API_KEY=""))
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

    async def test_live(self):
        seen = []

        async def fake(ai):
            seen.append(json.loads(await ai.recv())["session"]["type"])
            await ai.send('{"type":"session.updated"}')
            seen.append(json.loads(await ai.recv())["audio"])
            await ai.send('{"type":"input_audio_buffer.speech_started"}')
            seen.append(json.loads(await ai.recv())["item"]["content"][0]["image_url"])
            await ai.send(json.dumps({"type":"response.output_audio.delta","delta":app.encoded(PCM)}))
            await ai.recv()
            await ai.send('{"type":"input_audio_buffer.speech_started"}')
            await ai.wait_closed()

        async with asyncio.timeout(6), serve(fake, "127.0.0.1", 0) as mock:
            url = f"ws://127.0.0.1:{mock.sockets[0].getsockname()[1]}"
            with patch.object(app, "REALTIME", url), patch.dict(os.environ, OPENAI_API_KEY="local-test"):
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
            self.assertEqual(seen, ["realtime", app.encoded(PCM), "data:image/jpeg;base64," + app.encoded(JPEG)])
