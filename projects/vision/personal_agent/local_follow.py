"""Send a device-scoped snapshot only for fresh, explicitly dated personal promises."""

import re
import time
from memory import BLOCK, UNCERTAIN, ZONE
from datetime import datetime
from perception import RISK

GRANT = re.compile("[a-f0-9]{32}")
AMBIGUOUS = re.compile(
    r"大概|或许|左右|明年|下个|下周|周[一二三四五六日]|星期|礼拜|[月号]|昨天|前天|上周|每[天周月]|取消|算了|不必|不用|不再|不想|不打算|别人|他们|你说|他说|她说|视频里|台词|提醒我|之前说|[“”]|[？?]|如果|可能|举例|保密|[0-9]+日"
)
PROMISE = re.compile("我(?:已|已经)?(?:答应|承诺|保证|约好)")
EDIT = re.compile("改到|改成|改在|改为|推迟到|提前到|换到|挪到")


def eligible(text, revision=False):
    return bool(
        0 < len(text) <= 130
        and not (BLOCK.search(text) or RISK.search(text) or UNCERTAIN.search(text) or AMBIGUOUS.search(text))
        and (PROMISE.search(text) or revision and EDIT.search(text))
    )


def calendar_time(text, now):
    from timeline import deadline

    if AMBIGUOUS.search(text) or UNCERTAIN.search(text):
        return None
    # Unqualified parts of the day mean today only. Never silently roll into tomorrow.
    text = EDIT.sub("", text).replace("，", "").replace(" ", "")
    if not re.search("今天|明天|后天|今晚", text):
        text = re.sub("上午|早上|中午|下午|晚上", lambda m: "今天" + m[0], text, count=1)
    if len(re.findall("今天|明天|后天|今晚", text)) > 1:
        return None
    ts = deadline(text, now)
    return ts if ts and now < ts <= now + 3 * 86400 else None


def spoken_time(ts, now):
    at = datetime.fromtimestamp(ts, ZONE)
    days = (at.date() - datetime.fromtimestamp(now, ZONE).date()).days
    date = ("今天", "明天", "后天")[days] if 0 <= days <= 2 else f"{at.month}月{at.day}日"
    part = (
        "凌晨"
        if at.hour < 6
        else "上午"
        if at.hour < 12
        else "中午"
        if at.hour == 12
        else "下午"
        if at.hour < 18
        else "晚上"
    )
    minutes = "" if at.minute == 0 else "半" if at.minute == 30 else f"{at.minute}分"
    return f"{date}{part}{at.hour % 12 or 12}点{minutes}"


class LocalFollow:
    def __init__(self, timeline, grant):
        if not GRANT.fullmatch(grant):
            raise ValueError("grant")
        self.t = timeline
        self.grant = grant
        self.db = timeline.store.db
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS local_grants(
          id INTEGER PRIMARY KEY, grant_id TEXT NOT NULL);
        CREATE TRIGGER IF NOT EXISTS forget_grant AFTER DELETE ON facts BEGIN
          DELETE FROM local_grants WHERE id=old.id;
        END;
        """)
        self.previous = None

    def owns(self, i):
        return bool(
            self.db.execute(
                """SELECT 1 FROM local_grants l JOIN followup f ON f.id=l.id
          WHERE l.id=? AND l.grant_id=? AND f.state='待办'""",
                (i, self.grant),
            ).fetchone()
        )

    def track(self, i, text, revision):
        now = int(time.time())
        ts = calendar_time(text, now)
        if not eligible(text, revision) or not ts:
            return None
        with self.db:
            self.db.execute("UPDATE followup SET due=? WHERE id=?", (ts, i))
            self.db.execute("INSERT OR REPLACE INTO local_grants VALUES(?,?)", (i, self.grant))
        return spoken_time(ts, now)

    def items(self):
        if not self.t.enabled:
            return []
        now = int(time.time())
        rows = self.db.execute(
            """SELECT f.id,f.fact,s.due FROM facts f JOIN followup s ON s.id=f.id
          JOIN local_grants l ON l.id=f.id WHERE l.grant_id=? AND f.kind='承诺'
          AND s.state='待办' AND s.due>? AND (f.expires IS NULL OR f.expires>?)
          ORDER BY s.due,f.id""",
            (self.grant, now - 3600, now),
        )
        return [dict(id=str(i), due=due * 1000, text=body) for i, body, due in rows]

    async def sync(self):
        rows = self.items()
        if rows != self.previous:
            await self.t.v.session.emit("local", items=rows)
            self.previous = rows
