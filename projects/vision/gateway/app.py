"""Foreground vision PoC. One independent realtime conversation per WebSocket."""
import asyncio
import base64
import hmac
import json
import os
import struct
import time
from contextlib import suppress
from urllib.parse import urlencode

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from websockets.asyncio.client import connect

from providers import PROVIDERS

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)


@app.get("/health")
def health():
    return {"status": "up"}


def unpack(packet):
    # Tag, Android elapsedRealtime milliseconds, payload.
    tag, stamp = struct.unpack(">cQ", packet[:9])
    data = packet[9:]
    if tag == b"J" and 4 <= len(data) <= 524288:
        if data.startswith(b"\xff\xd8") and data.endswith(b"\xff\xd9"):
            return tag, stamp, data
    if tag == b"A" and 0 < len(data) <= 9600 and len(data) % 2 == 0:
        return tag, stamp, data
    raise ValueError("bad media")


class Session:
    def __init__(self, client):
        self.client = client
        self.frame = None
        self.audio_ms = 0

    async def upload(self, ai, provider=None):
        echo = bytearray()
        echoed = False
        count = 0
        async for packet in self.client.iter_bytes():
            tag, stamp, data = unpack(packet)
            if tag == b"J":
                self.frame = stamp, time.monotonic(), data
                count += 1
                if ai is None and count % 4 == 1:
                    await self.client.send_text(f"frame:{count}")
                continue
            self.audio_ms = stamp
            if ai is not None:
                event = provider.audio(data)
                if event:
                    await ai.send(event)
            elif not echoed and self.frame:
                # A single two-second echo avoids a continuous speaker feedback loop.
                echo.extend(data)
                if len(echo) >= 96000:
                    await self.client.send_bytes(bytes(echo[:96000]))
                    echoed = True

    async def download(self, ai, provider):
        async for raw in ai:
            event = json.loads(raw)
            kind = event["type"]
            if kind == "session.updated":
                await self.client.send_text("ready")
            elif kind == "input_audio_buffer.speech_started":
                await self.client.send_text("interrupt")
                frame = self.frame
                if (not frame or time.monotonic() - frame[1] > 2
                        or abs(self.audio_ms - frame[0]) > 2000):
                    await self.client.send_text("stale")
                    return
                # Attach one recent image per question to limit cost and context growth.
                await ai.send(provider.image(frame[2]))
            elif kind == provider.audio_delta:
                await self.client.send_bytes(base64.b64decode(event["delta"], validate=True))
            elif kind == "error" or (kind == "response.done" and event["response"]["status"] == "failed"):
                await self.client.send_text("model_error")
                return

    async def live(self, key, provider):
        model = os.getenv("VISION_MODEL") or provider.default_model
        url = provider.endpoint + "?" + urlencode({"model": model})
        async with connect(url, additional_headers={"Authorization": "Bearer " + key},
                           open_timeout=10, close_timeout=2) as ai:
            await ai.send(provider.setup())
            tasks = [asyncio.create_task(fn(ai, provider)) for fn in (self.upload, self.download)]
            try:
                done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
                for task in done:
                    task.result()
            finally:
                for task in tasks:
                    task.cancel()
                await asyncio.gather(*tasks, return_exceptions=True)


@app.websocket("/ws/{mode}")
async def gateway(client: WebSocket, mode: str):
    token = os.getenv("VISION_TOKEN", "")
    supplied = client.headers.get("authorization", "")
    if (mode not in ("echo", "live") or len(token) < 24 or
            not hmac.compare_digest(supplied.encode(), ("Bearer " + token).encode())):
        await client.close()
        return
    await client.accept()
    session = Session(client)
    try:
        async with asyncio.timeout(2100):
            if mode == "echo":
                await client.send_text("ready")
                await session.upload(None)
            elif not (provider := PROVIDERS.get(os.getenv("VISION_PROVIDER", "qwen"))):
                await client.send_text("model_error")
            elif key := os.getenv(provider.key_name):
                await session.live(key, provider())
            else:
                await client.send_text("no_key")
    except WebSocketDisconnect:
        pass
    except (struct.error, ValueError, KeyError):
        with suppress(Exception):
            await client.close(code=1003)
    except Exception:
        with suppress(Exception):
            await client.close(code=1011)
    finally:
        with suppress(Exception):
            await client.close()
