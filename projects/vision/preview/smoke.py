"""Check the running bridge on loopback. No media devices, external traffic or AI."""
import asyncio
import http.client
import json
import os

from websockets.asyncio.client import connect
from websockets.exceptions import ConnectionClosedError, InvalidStatus

from serve import LOCAL

ORIGIN = os.getenv("VISION_PREVIEW_ORIGIN", LOCAL)


def ticket(origin, expected):
    client = http.client.HTTPConnection("127.0.0.1", 3000, timeout=4)
    try:
        client.request("POST", "/ticket", headers={"Origin": origin, "X-Vision": "phone"})
        reply = client.getresponse()
        assert reply.status == expected, reply.status
        assert reply.getheader("Cache-Control") == "no-store"
        if expected == 200:
            return json.load(reply)["ticket"]
    finally:
        client.close()


def channel(origin=ORIGIN):
    return connect("ws://127.0.0.1:3000/phone/echo", proxy=None, origin=origin, close_timeout=1)


async def check():
    ticket("https://other.invalid", 403)
    try:
        async with channel("https://other.invalid"):
            raise AssertionError("cross-origin socket allowed")
    except InvalidStatus as exc:
        assert exc.response.status_code == 403
    key = ticket(ORIGIN, 200)
    async with channel() as client:
        await client.send(key)
        assert await client.recv() == "ready"
        await client.send(b"J" + bytes(8) + b"\xff\xd8\xff\xd9")
        assert await client.recv() == "frame:1"
        audio = bytes(range(256)) * 375
        for i in range(0, len(audio), 2048):
            await client.send(b"A" + bytes(8) + audio[i:i+2048])
        assert await client.recv() == audio
    async with channel() as client:
        await client.send(key)
        try:
            await client.recv()
            raise AssertionError("ticket reused")
        except ConnectionClosedError as exc:
            assert exc.rcvd.code == 1008
    print("OK: origin, single-use ticket, image, PCM echo")


if __name__ == "__main__":
    asyncio.run(asyncio.wait_for(check(), 10))
