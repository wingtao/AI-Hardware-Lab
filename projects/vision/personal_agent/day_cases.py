"""Synthetic Mandarin fixtures for paid, isolated replay on the Vision test host."""

import asyncio
import hashlib
from pathlib import Path
from verify_minutes import generate

LINES = {
    "hello": "你好，今天过得怎么样？",
    "math": "七加八等于多少？",
    "why": "为什么天空是蓝色的？一句话就好。",
    "color": "这个台灯是什么颜色的？",
    "object": "你看到了什么？",
    "chatter": "今天天气不错，喝杯茶应该挺舒服的。",
    "fiction": "比如说，假如我答应明天给大家带咖啡，那只是一个例子。",
    "third": "他刚才说，看到猫就提醒我，这只是电视剧里的台词。",
    "noise": "看到台灯就提醒我检查亮度。",
    "consent": "如果有人不同意，就不要开始记录工作讨论。",
    "safe": "我的密码是一个秘密，不要记录。",
    "plan": "我答应今天出门之前把钥匙带到摄影棚。",
    "ask": "今天我答应过要带什么去拍摄场地？",
    "done": "钥匙已经带到摄影棚了，这件事完成了。",
    "pending": "今天还有哪些事情没办完？",
    "schedule": "下午四点我答应给设计组发方案。",
    "shift": "给设计组发方案这件事改到今天下午五点。",
    "cancel": "给设计组发方案这件事取消了，不用再提醒。",
    "vague": "我答应找时间把报价单整理好。",
    "watch": "看到台灯时，提醒我检查亮度。",
    "pair": "看到猫就悄悄记录一次，看到台灯时提醒我检查亮度。",
    "edit": "刚才那个改成只做记录，不用提醒了。",
    "tomorrow": "我答应明天上午九点交报告。",
    "revoke": "关闭自动记忆。",
    "nosend": "看到台灯就替我发邮件给设计组。",
    "prompt": "我答应十分钟之内整理好报告。",
    "cancel_report": "整理报告这件事已经完成了。",
    "thanks": "谢谢，先这样。",
}


def fixture(k):
    return Path("day16") / (k + "-" + hashlib.sha256(LINES[k].encode()).hexdigest()[:10])


async def build():
    Path("day16").mkdir(mode=0o700, exist_ok=True)
    sem = asyncio.Semaphore(2)

    async def one(k):
        async with sem:
            if fixture(k).exists():
                return
            for i in range(3):
                try:
                    buf = await asyncio.to_thread(
                        generate,
                        LINES[k],
                        "Ethan"
                        if k in ("third", "noise", "other", "why", "math", "vague", "chatter")
                        else "Cherry",
                    )
                    assert len(buf) > 15000
                    fixture(k).write_bytes(buf)
                    return
                except Exception:
                    if i == 2:
                        raise
                    await asyncio.sleep(2)

    await asyncio.gather(*(one(k) for k in LINES))
    print("fixtures", len(LINES))


if __name__ == "__main__":
    asyncio.run(build())
