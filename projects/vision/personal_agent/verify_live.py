"""Explicit paid integration test, only with synthetic/public fixtures. No physical playback."""
import asyncio
import audioop
import json
import os
from pathlib import Path
import secrets
import struct
import time
import wave

from websockets.asyncio.client import connect
from websockets.exceptions import InvalidStatus

URL = "wss://vision.wingtao.com/ws/live"


def speech(name="speech.wav"):
    with wave.open(name) as f:
        assert f.getsampwidth() == 2 and f.getnchannels() == 1
        return audioop.ratecv(f.readframes(f.getnframes()), 2, 1, f.getframerate(), 24000, None)[0]


async def main(stage):
    device = Path("test-device")
    if stage in ('create','voice','plain'):
        device.write_text(secrets.token_hex(16))
    headers = {"Authorization": "Bearer " + os.environ["VISION_TOKEN"],
               "X-Vision-PA":"1", "X-Vision-Device":device.read_text()}
    if stage == "plain":
        headers = {"Authorization":headers["Authorization"]}
    if stage == "create":
        try:
            async with connect(URL, proxy=None, additional_headers={**headers,"Authorization":"Bearer wrong"}):
                raise AssertionError("auth")
        except InvalidStatus as e:
            assert e.response.status_code == 403
            print("bad token rejected")
    async with connect(URL, additional_headers=headers, proxy=None, compression=None) as ws:
        replies = asyncio.Queue()
        ready = asyncio.Event()
        seen = []
        audio = []
        start = time.monotonic()

        async def read():
            async for msg in ws:
                if isinstance(msg,bytes):
                    audio.append(len(msg))
                elif msg.startswith("pa:"):
                    event = json.loads(msg[3:])
                    seen.append(event)
                    print(round(time.monotonic()-start,1),event["type"],event.get("state") or
                          event.get("text","")[:40],flush=True)
                    await replies.put(event)
                elif msg != "interrupt":
                    if msg == "ready":
                        ready.set()
                    print("gateway", msg[:20], flush=True)

        async def wait(kind, state=None, text=None):
            async with asyncio.timeout(55):
                while True:
                    r = await replies.get()
                    if r['type'] == kind and (not state or r["state"]==state) and (
                            not text or text in r["text"]):
                        return r

        async def send(op, **kw):
            await ws.send("pa:" + json.dumps({"op":op, **kw}))

        async def feed(seconds, image="none.jpg", talk=False, command=False):
            jpeg = Path(image).read_bytes()
            data = bytes(24000) + speech() if talk else b""
            if command:
                data = bytes(9600) + speech("command.wav")
            zero = time.monotonic()
            for i in range(round(seconds*25)):
                stamp = struct.pack(">Q", int(time.monotonic()*1000))
                if i%13 == 0:
                    await ws.send(b'J'+stamp+jpeg)
                await ws.send(b'A'+stamp+data[1920*i:1920*(i+1)].ljust(1920,b'\x00'))
                await asyncio.sleep(max(0,zero+(i+1)*.04-time.monotonic()))

        reader = asyncio.create_task(read())
        try:
            if stage == "plain":
                await asyncio.wait_for(ready.wait(), 15)
                await feed(9,talk=True)
                assert sum(audio) > 0 and not seen
                print("PASS plain",sum(audio))
                return
            r = await wait("status")
            if stage == "voice":
                await send("listen", request=secrets.token_hex(16))
                await wait("info",text="收音")
                await feed(4.2,command=True)
                await wait("status","active")
                await send("cancel")
                await wait("status","cancelled")
            elif stage == "create":
                assert r["state"]=="idle"
                await send("command",text="记住我喜欢猫",request=secrets.token_hex(16))
                await wait('info',text='已保存')
                await asyncio.sleep(1)
                await send("command",text="当看到宠物后提醒我",request=secrets.token_hex(16))
                await feed(8,talk=True)
                print("concurrent_realtime_audio_bytes",sum(audio))
                assert sum(audio)>0
                await wait("status","active")
                await feed(5)
                assert not any(m["type"] == "reminder" for m in seen)
            elif stage == "resume":
                assert r['state']=='paused'
                await send("command",text="查询偏好")
                await wait("info",text="我喜欢猫")
                await feed(3,"pet.jpg")
                assert not any(m['type']=='reminder' for m in seen)
                await send("resume", task=r["task"])
                await wait("status","active")
                await feed(6)
                assert not any(m['type']=='reminder' for m in seen)
                await feed(15,"pet.jpg")
                alert = await wait("reminder")
                assert '猫' in alert['text']
                await send("status")
                r = await wait("status","pending")
                assert r["event"] == alert["event"]
                assert sum(m['type']=='reminder' for m in seen)==1
                Path('test-receipt').write_text(r['event'])
            elif stage == "ack":
                assert r["state"]=="pending" and r["event"]==Path('test-receipt').read_text()
                await feed(2,"pet.jpg")
                assert not any(m['type']=='reminder' for m in seen)
                await send("ack",task=r["task"],event="0"*32)
                await wait("status","pending")
                # Protocol simulation only, for this test identity, never real user tasks.
                for _ in range(2):
                    await send("ack",task=r["task"],event=r["event"])
                    await wait("status","delivered")
            elif stage == "final":
                assert r["state"]=="delivered"
                await feed(3,"pet.jpg")
                assert not any(m['type']=='reminder' for m in seen)
                await send("command",text="忘记偏好")
                await wait("info",text="已清除")
            print("PASS",stage,flush=True)
        finally:
            reader.cancel()
            await asyncio.gather(reader,return_exceptions=True)


if __name__ == "__main__":
    import sys
    asyncio.run(main(sys.argv[1]))
