"""Send a device-scoped snapshot only for fresh, explicitly dated personal promises."""

import re
import time
from memory import BLOCK, UNCERTAIN, ZONE, norm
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


DAY = r"(?:今天|明天|后天)"
CLOCK = r"(?:早上|上午|中午|下午|晚上)[零一二两三四五六七八九十0-9]{1,3}点(?:半|[零一二两三四五六七八九十0-9]{1,3}分)?"
PROMISED = r"我(?:已经|已)?(?:答应|保证|承诺|约好)"


# Unambiguous self-repair only: same action repeated, one explicit day.
def repaired_time(text):
    m = re.fullmatch(
        f"({PROMISED})({DAY})({CLOCK})([一-鿿]{{2,18}})[。，, ]+(?:不对|说错了|更正一下)[，, ]*是?({CLOCK})([一-鿿]{{2,18}})[。！! ]*",
        text,
    )
    if (
        not m
        or m[4] != m[6]
        or re.search("他|她|别人|不|没|让|如果|要是|再|或|改|说|等|给我|答应|点|时|早|晚", m[4])
    ):
        return None
    return m[2] + m[5]


def separate_promises(text):
    # Only explicitly dated parallel clauses with shared first-person subject.
    if (
        not eligible(text)
        or not re.match(PROMISED, text)
        or re.search(
            "他|她|别人|各自|不|没|让|如果|要是|否则|或|改|说|等|先后|之后|然后|才能|前提|除非|可能|再决定|安排|通知|替|转述|必须|(?:公司|设计组|团队|老师|经理)",
            text,
        )
    ):
        return []
    parts = [x.strip() for x in re.split("[，,。；;]", text.strip("。！! "))]
    if not 2 <= len(parts) <= 4:
        return []
    for item in parts:
        if not re.fullmatch(f"(?:{PROMISED})?{DAY}{CLOCK}[一-鿿]{{2,20}}", item):
            return []
    return parts


def calendar_time(text, now):
    from timeline import deadline

    if AMBIGUOUS.search(text) or UNCERTAIN.search(text):
        return None
    # Unqualified parts of the day mean today only. Never silently roll into tomorrow.
    text = repaired_time(text) or text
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

    def track(self, i, text, revision, *, now):
        ts = calendar_time(text, now)
        if not eligible(text, revision) or not ts:
            return None
        with self.db:
            self.db.execute("UPDATE followup SET due=? WHERE id=?", (ts, i))
            self.db.execute("INSERT OR REPLACE INTO local_grants VALUES(?,?)", (i, self.grant))
        return spoken_time(ts, now)

    def batch(self, parts):
        """Atomically save validated, literal clauses. Never replace an existing fact."""
        import sqlite3

        now = int(time.time())
        dates = [calendar_time(part, now) for part in parts]
        if not parts or not all(dates) or len(set(dates)) != len(parts):
            return None
        try:
            with self.db:
                for text, ts in zip(parts, dates):
                    key = self.db.execute(
                        "INSERT INTO facts VALUES(NULL,?,?,?,?,?,?,?)",
                        (text, norm(text), "定时承诺", "承诺", "语音", now, ts + 86400),
                    ).lastrowid
                    self.t.store.index(key, text, "定时承诺")
                    self.db.execute("INSERT INTO followup(id,due) VALUES(?,?)", (key, ts))
                    self.db.execute("INSERT INTO local_grants VALUES(?,?)", (key, self.grant))
        except sqlite3.IntegrityError:
            return None
        return "、".join(spoken_time(ts, now) for ts in dates)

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
            previous = {row["id"] for row in self.previous or []}
            self.previous = rows
            return [row["id"] for row in rows if row["id"] not in previous]
        return []


# Only substitute a clock in an existing literal. Do not turn a new ASR label into the task.
STAMP = re.compile(f"(?:{DAY})?{CLOCK}|[零一二两三四五六七八九十0-9]{{1,3}}分钟(?:之内|以?内|以后|后)")


def subject(text):
    raw = EDIT.split(text, 1)[0]
    return re.sub(
        r"^(?:请|把|将|帮我|给我|我想)+|(?:这件事|这件事情|的时间|的提醒|这个安排|的安排|时间|这项任务)+$",
        "",
        norm(raw),
    )


def matches(label, fact):
    body = norm(STAMP.sub("", re.sub("^" + PROMISED, "", fact)))
    if not 2 <= len(label) <= 32 or re.search("这件|那个|这个|原来|提醒|事情|安排|任务|一下", label):
        return False
    if label in body:
        return True
    # A short verb-object label can also name a 把-object-verb phrase.
    return bool(re.search("把" + re.escape(label[1:] + label[0]), body))


def revised_quote(items, key, text):
    label = subject(text)
    selected = [x for x in items if matches(label, x["text"])]
    if len(selected) != 1 or selected[0]["id"] != str(key):
        return None
    original = selected[0]["text"]
    times = list(STAMP.finditer(original))
    new = EDIT.split(text, 1)[-1].strip(" ，,。！! ")
    if len(times) != 1 or not STAMP.fullmatch(new):
        return None
    return STAMP.sub(lambda _: new, original, count=1)
