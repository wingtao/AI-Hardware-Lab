"""Paid tests via real WSS with a new synthetic device. No human speech or private media."""

import asyncio
import json
import os
import secrets
import sys
import time
from contextlib import asynccontextmanager
from websockets.asyncio.client import connect
from verify_live import URL
from verify_minutes import fixtures
from verify_voice import Phone, synthesize


class Client(Phone):
    async def send(self, op, **kwargs):
        await self.ws.send("pa:" + json.dumps(dict(op=op, **kwargs)))

    async def utter(self, pcm):
        self.first = None
        self.audio.clear()
        self.pcm = pcm
        start = len(self.events)
        end = time.monotonic() + len(pcm) / 48000
        while not self.first and time.monotonic() < end + 18:
            await asyncio.sleep(0.1)
        await asyncio.sleep(1.6)
        print(
            "answer",
            round((self.first or time.monotonic()) - end, 2),
            len(self.audio),
            [e.get("text", e["type"]) for e in self.events[start:]],
        )
        assert self.first

    async def report(self):
        start = len(self.events)
        await self.send("results")
        async with asyncio.timeout(5):
            while True:
                for e in self.events[start:]:
                    if e["type"] == "memory" and e["text"] != "已更新委托":
                        print(e["text"])
                        return e["text"]
                await asyncio.sleep(0.1)

    async def see(self, name, count=0, delay=8):
        start = len(self.events)
        t = time.monotonic()
        self.image = name
        while time.monotonic() - t < (18 if count else delay):
            actions = [e for e in self.events[start:] if e["type"] == "action"]
            if actions:
                break
            await asyncio.sleep(0.1)
        print(
            "image",
            name,
            round(time.monotonic() - t, 2),
            [e.get("text", e["type"]) for e in self.events[start:]],
        )
        assert len(actions) == count
        for e in actions:
            duration = await asyncio.to_thread(synthesize, e["text"])
            await asyncio.sleep(duration)
            await self.send("action_ack", event=e["event"])
            await asyncio.sleep(0.8)
        return await self.report()


@asynccontextmanager
async def phone(key, tips=False, timeline=False):
    p = Client()
    headers = {
        "Authorization": "Bearer " + os.environ["VISION_TOKEN"],
        "X-Vision-Device": key,
        "X-Vision-Insight": "normal" if tips else "off",
        "X-Vision-Acoustic": "1" if tips else "0",
    }
    headers.update(
        {
            "X-Vision-" + k: "1"
            for k in ["PA", "Voice", "Observe", "Multimodal", "Memory", "Goals", "Notes-Offer"]
        }
    )
    if timeline:
        headers["X-Vision-Timeline"] = "1"
    async with connect(URL, proxy=None, additional_headers=headers) as p.ws:
        assert await asyncio.wait_for(p.ws.recv(), 12) == "ready"
        p.origin = time.monotonic()
        tasks = [asyncio.create_task(p.upload()), asyncio.create_task(p.read())]
        try:
            await asyncio.sleep(1)
            yield p
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
    await asyncio.sleep(4)


async def main(stage):
    key = secrets.token_hex(16)
    texts = {
        "pair": ["等会看到一只猫，就悄悄记录一下，看到台灯就提醒我检查亮度。"],
        "stop": ["每次看见猫就做个记录，直到看到台灯为止，最后告诉我一共看见几次。"],
        "count": ["帮我数一下猫出现了几次，累计到两次再给我总结，中间别说话。"],
        "change": [
            "帮我留意台灯，看到时提醒我检查亮度。",
            "再加一项，看到猫就提醒我拍照。",
            "修改一下关于猫的委托，看到猫就只做记录，不要出声提醒。",
            "只取消台灯那一项。",
            "继续之前观察猫的委托。",
        ],
        "context": ["我马上要出门，今天一定要带钥匙。", "帮我留意一下钥匙。"],
        "control": [],
        "archive": ["看到台灯时，请根据上海试点的工作纪要，提醒我包装最终选了什么颜色。"],
        "keys": ["我马上要出门，今天一定要带钥匙。"],
        "sound": ["我现在正在采集狗叫声，想录一段犬吠音效。"],
        "dog": ["听到狗叫声就提醒我录下这个音效。"],
        "handoff": ["帮我留意台灯，看到时提醒我检查亮度。", "大家都同意了，开始记录工作讨论。"],
        "recall": ["我明天去参加摄影活动，钥匙需要带到摄影棚。", "帮我留意一下钥匙。"],
        "review": ["看见猫帮我记一次，五秒后再复查看它还在不在，告诉我结果。"],
        "todo": [
            "如果看到台灯，请在我的待办清单里记一项检查灯泡，不用提醒。",
            "帮我查一下台灯的委托记录。",
            "请删除台灯的委托和记录。",
        ],
    }[stage]
    speech = await fixtures(texts)
    if stage == "archive":
        from pathlib import Path

        key = Path("notes-test-id").read_text()
    if stage == "recall":
        async with phone(key) as p:
            await p.utter(speech.pop(0))
            assert any(e["type"] == "saved" for e in p.events)
    if stage == "handoff":
        async with phone(key) as p:
            await p.utter(speech[0])
            assert "进行中" in await p.report()
            p.pcm = speech[1]
            async with asyncio.timeout(15):
                while not any(e["type"] == "minutes_enter" for e in p.events):
                    await asyncio.sleep(0.1)
        async with phone(key) as p:
            assert "暂停" in await p.report()
            await p.send("erase_goals", id="all")
            assert "没有更多" in await p.report()
        print("PASS handoff")
        return
    async with phone(key, stage in ("control", "sound", "keys", "dog")) as p:
        for pcm in speech[: {"change": 4, "todo": 1}.get(stage, len(speech))]:
            await p.utter(pcm)
        if stage == "archive":
            assert "绿色" in await p.see("lamp", 1)
        if stage == "pair":
            first = await p.see("pet")
            assert "记录" in first and "台灯 进行中 0次" in first
            second = await p.see("lamp", 1)
            assert "已播报" in second and "亮度" in second and second.count("1次") >= 2
        if stage == "stop":
            assert "记录" in await p.see("pet")
            assert "已结束" in await p.see("lamp", 1)
        if stage == "count":
            assert "1次" in await p.see("pet", delay=11)
            assert "1次" in await p.see("none")
            assert "2次" in await p.see("pet", 1)
        if stage == "change":
            states = await p.report()
            assert "台灯 已取消" in states and "猫 进行中" in states
            assert sum(e["type"] == "say" and "记录" in e["text"] for e in p.events) == 1
        if stage == "control":
            await p.see("keys", delay=12)
            assert not any(e["type"] == "tip" for e in p.events)
        if stage == "review":
            result = await p.see("pet", 1)
            assert "复查" in result and "还能看到猫" in result and "已播报" in result
        if stage in ("sound", "dog", "keys"):
            await asyncio.sleep(3)
            if stage == "keys":
                p.image = "keys"
            else:
                from verify_acoustic import clip

                p.pcm = await asyncio.to_thread(clip, "bark")
            async with asyncio.timeout(21):
                while not any(e["type"] in ("action", "tip") for e in p.events):
                    await asyncio.sleep(0.1)
            [action] = [e for e in p.events if e["type"] in ("action", "tip")]
            print(action["type"], action["text"])
            assert action["type"] == ("action" if stage == "dog" else "tip")
            await asyncio.sleep(await asyncio.to_thread(synthesize, action["text"]))
            await p.send(action["type"] + "_ack", event=action["event"])
            await asyncio.sleep(0.5)
            if stage == "dog":
                assert "已播报" in await p.report()
        if stage in ("context", "recall"):
            reply = await p.see("keys", 1)
            assert "钥匙" in reply
            if stage == "recall":
                assert "摄影" in reply
        if stage == "todo":
            assert "待办" in await p.see("lamp")
            await p.utter(speech[1])
            assert "灯泡" in p.events[-1]["text"]
            await p.utter(speech[2])
            assert "暂无" in p.events[-2].get("text", "") or "没有更多" in await p.report()
        if stage != "change":
            await p.send("erase_goals", id="all")
            assert "没有更多" in await p.report()
    if stage == "change":
        async with phone(key) as p:
            assert "暂停" in await p.report()
            await p.utter(speech[-1])
            assert "记录" in await p.see("pet")
            await p.send("erase_goals", id="all")
            assert "没有更多" in await p.report()
    print("PASS", stage)


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1]))
