"""Original Qwen socket only. Synthetic follow-up while the first reply is streaming."""
import asyncio
import os
from websockets.asyncio.client import connect
from verify_voice import Phone
from verify_live import speech, URL


async def run():
    headers={"Authorization":"Bearer "+os.environ["VISION_TOKEN"]}
    phone=Phone()
    async with connect(URL,proxy=None,additional_headers=headers) as ws:
        assert await asyncio.wait_for(ws.recv(),15)=="ready"
        phone.ws=ws
        phone.image="car"
        phone.origin=asyncio.get_running_loop().time()
        upload=asyncio.create_task(phone.upload())
        try:
            await asyncio.sleep(.65)
            phone.pcm=speech("mem-chat.wav")
            counts=[0,0,0]
            turns=0
            async with asyncio.timeout(22):
                async for msg in ws:
                    if msg=="interrupt":
                        turns+=1
                    if isinstance(msg,bytes):
                        assert len(msg)%2==0
                        counts[turns]+=len(msg)
                        if turns==1 and counts[1]==len(msg):
                            phone.pcm=speech("v10-visual.wav")
                        if turns==2 and counts[2]>=19200:
                            break
            assert turns==2 and counts[0]==0 and counts[1]>0 and counts[2]>0
            print("PASS original VAD interrupts",turns,"PCM byte counts",counts)
        finally:
            upload.cancel()
            await asyncio.gather(upload,return_exceptions=True)


if __name__=="__main__":
    asyncio.run(run())
