"""Paid synthetic fixtures for two releases. Reuse identical PCM, no personal inputs."""

import asyncio
import day_cases

EXTRA = {
    "first": "等会儿看到钥匙，",
    "second": "就提醒我把它放进包里。",
    "status": "刚才我托你留意什么东西来着？",
    "mixed": "我答应今天下午三点核对清单，明天上午八点再交样稿。",
    "both": "我答应做的两件事分别是什么时间？",
    "correct": "我答应明天早上八点交清单，不对，是上午十点交清单。",
    "check": "最后说定的是几点交清单？",
    "prior": "我答应明天上午九点把草图交到工作室。",
    "later": "交完草图之后，我还答应把修改意见整理好。",
    "recall": "送完画稿以后我还有什么要做的？",
    "other": "看到钥匙就提醒我把钥匙收起来。",
    "quote": "刚才是电影里的一句话，我没有让你执行任务。",
    "dual": "看见台灯就只记录一次，看见钥匙就提醒我检查背包。",
    "results": "我刚才让你做的事情都办完了吗？",
    "once": "看到钥匙的时候提醒我拿上。",
    "agenda": "请把刚才会上所有待办都列出来，包括分给别人的和还没分配的，还有未决问题。",
    "decisions": "最后包装定了什么颜色，哪个组要在什么时候交样稿？",
    "hold": "我约好后天上午十点把书还给图书馆。",
    "replace": "还书这件事提前到明天下午两点。",
    "colour": "光线有点暗，能确定这个灯是什么颜色吗？",
    "detail": "这个灯的灯罩形状怎么样？",
    "device": "我答应三十分钟之内整理好报告。",
}

day_cases.LINES.update(EXTRA)
if __name__ == "__main__":
    asyncio.run(day_cases.build())
