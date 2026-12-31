"""Paid, opt-in WSS comparison. Reuse identical synthetic fixtures, never live input."""

import asyncio
import secrets
import sys
import time
from pathlib import Path
from verify_goals import phone
from verify_minutes import fixtures

TEXTS = {
    "plan": "我答应今天出门之前把钥匙带到摄影棚。",
    "unrelated": "我答应今天出门之前把水杯带到摄影棚。",
    "chat": "天气挺不错的，周末去公园散步应该很舒服。",
    "cancel": "刚才说的带钥匙去摄影棚这件事取消了，今天不用带了。",
    "ask": "今天我答应过要带什么去拍摄场地？",
    "task": "看到台灯时，提醒我检查亮度。",
    "edit": "刚才那个改成只做记录，不用提醒了。",
    "done": "钥匙已经带到摄影棚了，这件事完成了。",
    "delay": "我答应十分钟之内整理好报告。",
    "soon": "我答应一分钟之内整理好报告。",
    "timeline": "今天还有哪些事情没办完？",
    "change": "我改主意了，去摄影棚改成带水杯，钥匙不用带了。",
}


async def audio(names):
    folder = Path("synthetic-context")
    folder.mkdir(exist_ok=True, mode=0o700)
    missing = [n for n in names if not (folder / n).exists()]
    for n, buf in zip(missing, await fixtures([TEXTS[n] for n in missing])):
        (folder / n).write_bytes(buf)
    return {n: (folder / n).read_bytes() for n in names}


async def view(p):
    start = len(p.events)
    await p.send("timeline")
    await asyncio.sleep(0.5)
    lines = [e["text"] for e in p.events[start:] if e["type"] == "memory"]
    print("timeline", lines)
    return "".join(lines)


async def observe(p, name, seconds=14, interrupt=False):
    start = len(p.events)
    p.image = name
    t = time.monotonic()
    while time.monotonic() - t < seconds:
        if interrupt:
            await p.send("playing")
        evs = [e for e in p.events[start:] if e["type"] in ("tip", "action")]
        if evs:
            break
        await asyncio.sleep(0.35)
    print(name, round(time.monotonic() - t, 2), [e["text"] for e in evs])
    if evs:
        from verify_voice import synthesize

        e = evs[0]
        await asyncio.sleep(await asyncio.to_thread(synthesize, e["text"]))
        await p.send(e["type"] + "_ack", event=e["event"])
    return evs


async def run(stage, new):
    key = secrets.token_hex(16)
    if stage == "meeting":
        from verify_minutes import DISCUSSION, END, Probe
        from verify_live import URL
        from websockets.asyncio.client import connect
        import os

        TEXTS.update({f"work{i}": line for i, line in enumerate(DISCUSSION + [END])})
        pcm = await audio([n for n in TEXTS if n.startswith("work")])
        headers = {
            "Authorization": "Bearer " + os.environ["VISION_TOKEN"],
            "X-Vision-Device": key,
            "X-Vision-PA": "1",
            "X-Vision-Notes": "1",
        }

        async def notes(which):
            async with connect(URL, proxy=None, additional_headers=headers) as ws:
                await Probe(ws).run(which, list(pcm.values()), None)
            await asyncio.sleep(4)

        await notes("work")
        async with phone(key, False, new) as p:
            result = await view(p)
            if new:
                assert (
                    "设计组" in result
                    and "未明确" in result
                    and "预算" in result
                    and "本人承诺" not in result
                )
                await p.utter((await audio(["timeline"]))["timeline"])
        await notes("remove")
        async with phone(key, False, new) as p:
            assert "设计组" not in await view(p)
        print("complete", stage)
        return
    names = {
        "positive": ["plan"],
        "negative": ["unrelated"],
        "idle": ["chat"],
        "cancel": ["plan", "cancel"],
        "change": ["plan", "change"],
        "ask": ["plan", "ask"],
        "latency": ["task", "edit"],
        "done": ["plan", "done"],
        "delay": ["delay", "timeline"],
        "soon": ["soon", "timeline"],
        "busy": ["plan"],
    }[stage]
    pcm = await audio(names)
    async with phone(key, True, new) as p:
        await p.utter(pcm[names[0]])
        if stage == "latency":
            await p.utter(pcm["edit"])
            await p.see("lamp", 0, 9)
            assert "1次" in await p.report()
            print("complete", stage)
            return
        if stage in ("delay", "soon"):
            assert "截止" in await view(p)
            assert not any(e["type"] == "tip" for e in p.events)
            assert not await observe(p, "none", 260 if stage == "delay" else 18)
            evs = await observe(p, "none", 70 if stage == "delay" else 35)
            assert len(evs) == 1 and evs[0].get("source") == "deadline" and "报告" in evs[0]["text"]
        await view(p)
        assert "没有更多" in await p.report()
    async with phone(key, True, new) as p:
        if len(names) > 1:
            start = len(p.events)
            await p.utter(pcm[names[1]])
            if stage == "ask":
                assert any(e["type"] == "say" and "钥匙" in e["text"] for e in p.events[start:])
        await view(p)
        if stage not in ("ask", "delay", "soon"):
            assert not await observe(p, "lamp", 9)
            if stage == "busy":
                assert not await observe(p, "keys", 10, True)
            evs = await observe(p, "keys", 17)
            if stage in ("positive", "busy"):
                assert len(evs) == 1 and "钥匙" in evs[0]["text"]
            else:
                assert not evs
            await view(p)
        await p.send("delete", id="all")
        await asyncio.sleep(1)
    print("complete", stage)


if __name__ == "__main__":
    asyncio.run(run(sys.argv[2], sys.argv[1] == "new"))
