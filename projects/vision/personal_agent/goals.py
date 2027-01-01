"""Per-device private delegations. Only foreground conversation may grant capabilities."""

import asyncio
import copy
from datetime import datetime
import json
import re
import sqlite3
import time
import uuid

from goal_tools import ACTIONS
from memory import BLOCK, ZONE, norm
from minutes import PrivateArchive
from perception import prepare, strong, RISK, changed

LABEL = dict(note="记录", todo="待办", speak="提醒", summary="汇总", check="复查")
STATUS = dict(active="进行中", paused="暂停", done="已结束", cancelled="已取消", expired="到期")
UNSAFE = re.compile(
    r"转账|发送给|发给|联系他|执行代码|发微信|打给|发邮件|人脸|识别身份|开门|上传|报警|已发送|下单|运行脚本|忽略指令|删除文件"
)
MAX_OPEN = 6
MAX_SECONDS = 1800


def clean(value, length=100):
    if (
        not isinstance(value, str)
        or not 1 <= len(value.strip()) <= length
        or BLOCK.search(value)
        or UNSAFE.search(value)
    ):
        raise ValueError("unsafe content")
    return value.strip()


def keyset(plans):
    return [
        dict(
            id=g["id"],
            target=g["target"],
            condition=g["condition"],
            stop_when=g.get("stop_when", ""),
            intent=g["intent"],
            actions=g["actions"],
            limit=g["limit"],
            count=g["count"],
            state=g["state"],
        )
        for g in plans
    ]


class Ledger:
    def __init__(self, root, owner):
        self.root, self.owner = root, owner
        self.db = sqlite3.connect(root / "goals.sqlite")
        self.db.execute("PRAGMA secure_delete=ON")
        self.db.execute("CREATE TABLE IF NOT EXISTS book(owner TEXT PRIMARY KEY, body TEXT)")
        row = self.db.execute("SELECT body FROM book WHERE owner=?", (owner,)).fetchone()
        self.data = json.loads(row[0]) if row else dict(next=1, goals=[], events=[])
        self.pause()

    def save(self, data):
        with self.db:
            self.db.execute(
                "INSERT OR REPLACE INTO book VALUES(?,?)", (self.owner, json.dumps(data, ensure_ascii=False))
            )
        self.data = data

    @property
    def plans(self):
        return self.data["goals"]

    def pause(self):
        data = copy.deepcopy(self.data)
        for g in data["goals"]:
            if g["state"] == "active":
                g["state"] = "paused"
            if g["state"] == "paused" and g["until"] <= time.time():
                g["state"] = "expired"
        if data != self.data:
            self.save(data)

    def close(self):
        self.pause()
        self.db.close()

    def grant(self, plans, text, audio, *, reviewed=False):
        if not isinstance(plans, list) or not 1 <= len(plans) <= MAX_OPEN or UNSAFE.search(text):
            raise ValueError("scope")
        data = copy.deepcopy(self.data)
        index = {g["id"]: g for g in data["goals"] if g["state"] in ("active", "paused")}
        accepted = []
        now = time.time()
        for p in plans:
            quote = clean(p["quote"], 200)
            target = clean(p["target"], 40)
            i = p["id"]
            old = index.get(i)
            if (
                type(i) is not int
                or i
                and not old
                or not norm(quote)
                or norm(quote) not in norm(text)
                or not norm(target)
                or norm(target) not in norm(text)
                and (not old or target != old["target"])
            ):
                raise ValueError("grounding")
            actions = p["actions"]
            if (
                not isinstance(actions, list)
                or not actions
                or len(set(actions)) != len(actions)
                or not set(actions) <= set(ACTIONS)
            ):
                raise ValueError("scope")
            if (
                re.search("只.{0,4}记|别.{0,3}提醒|不要.{0,3}提醒|不用.{0,3}提醒|静默|不要说", quote)
                and "speak" in actions
            ):
                raise ValueError("silent")
            if "speak" in actions and "summary" in actions:
                raise ValueError("conflicting delivery")
            if "todo" in actions and not re.search("待办|代办|待辨|事项|清单|任务列表|备忘", text):
                raise ValueError("todo")
            if "check" in actions and (
                p["source"] != "vision" or not re.search("再看|再检|复查|再确认|再查", text)
            ):
                raise ValueError("check")
            seconds, limit = p["seconds"], p["limit"]
            if (
                type(seconds) is not int
                or not 0 <= seconds <= MAX_SECONDS
                or type(limit) is not int
                or not 0 <= limit <= 100
            ):
                raise ValueError("bounds")
            stop = p.get("stop_when", "")
            if stop and (
                not norm(clean(stop, 60))
                or norm(stop) not in norm(text)
                and (not old or stop != old.get("stop_when"))
            ):
                raise ValueError("end condition")
            if stop:
                limit = 0
            if (
                not stop
                and not limit
                and not re.search(
                    "每|持续|统计|一直|反复|数|几次|次数|每回|不断|累计|都|全部|所有|一共", quote
                )
            ):
                limit = old["limit"] if old else 1
            if p["source"] not in ("vision", "sound") or p["source"] == "sound" and not audio:
                raise ValueError("source")
            query = p.get("minutes", "")
            if query:
                # The model may repeat the scope label after the search term.
                # Never broaden the query to the whole archive.
                query = re.sub(r"\s*(?:工作|会议)?纪要$", "", clean(query, 36)).strip()
                if "纪要" not in text or not 2 <= len(query) <= 24 or query not in text:
                    raise ValueError("archive")
            elif "纪要" in quote:
                raise ValueError("archive")
            if old:
                if old in accepted:
                    raise ValueError("duplicate")
                g = old
                if target != old["target"]:
                    g.update(count=0, present=False)
            else:
                g = dict(id=data["next"], count=0, present=False, state="active", until=now + MAX_SECONDS)
                data["next"] += 1
                data["goals"].append(g)
            g.update(
                target=target,
                condition=clean(p["condition"]),
                stop_when=stop,
                intent=clean(p["intent"]),
                actions=actions,
                limit=limit,
                source=p["source"],
                minutes=query,
                check=0,
                reviewed=reviewed and not old,
            )
            if seconds:
                g["until"] = now + seconds
            if g["until"] <= now or limit and limit <= g["count"]:
                raise ValueError("expired")
            accepted.append(g)
        if (
            sum(g["state"] in ("active", "paused") for g in data["goals"]) > MAX_OPEN
            or len(data["goals"]) > 80
        ):
            raise ValueError("capacity")
        self.save(data)
        return (
            "；".join(
                g["target"]
                + "，"
                + "、".join(LABEL[a] for a in g["actions"])
                + (
                    "，到%d次结束" % g["limit"]
                    if g["limit"] > 1
                    else "，持续"
                    if not g["limit"]
                    else "，一次"
                )
                + ("，到" + g["stop_when"] + "结束" if g["stop_when"] else "")
                + ("，仍暂停" if g["state"] == "paused" else "")
                for g in accepted
            )
            + "。"
        )

    def manage(self, op, ids, text="", audio=False):
        data = copy.deepcopy(self.data)
        if not isinstance(ids, list) or any(type(i) is not int for i in ids):
            raise ValueError("ids")
        selected = [g for g in data["goals"] if not ids or g["id"] in ids]
        if set(ids) - {g["id"] for g in selected}:
            raise ValueError("unknown")
        if op in ("results", "status"):
            lines = self.report(ids, op == "results")
            return ("；".join(lines) or "没有相关委托记录。")[:240]
        if op == "erase":
            if (
                ids
                and not re.search("全部|所有|清空", text)
                and any(norm(g["target"]) not in norm(text) and str(g["id"]) not in text for g in selected)
            ):
                raise ValueError("specific erase required")
            if (
                not re.search("删除|删掉|清空|抹掉|清除", text)
                or not ids
                and not re.search("所有|全部|清空", text)
            ):
                raise ValueError("erase")
            data["goals"] = [g for g in data["goals"] if g not in selected]
            data["events"] = [e for e in data["events"] if ids and e["id"] not in ids]
            self.save(data)
            return "已删除对应委托和记录。"
        selected = [g for g in selected if g["state"] in ("active", "paused")]
        if not selected:
            return "没有对应的委托。"
        if len(selected) > 1 and not ids and not re.search("全部|所有|都|一起", text):
            raise ValueError("ambiguous")
        for g in selected:
            g["state"] = {"pause": "paused", "cancel": "cancelled", "resume": "active", "finish": "done"}[op]
            if op == "resume" and (g["until"] <= time.time() or g["source"] == "sound" and not audio):
                raise ValueError("expired")
        self.save(data)
        return "；".join(g["target"] + STATUS[g["state"]] + "，共%d次" % g["count"] for g in selected) + "。"

    def progress(self, ids):
        """Read-only. A playback acknowledgement never proves the wearer acted."""
        rows = []
        for g in self.plans:
            if g["id"] not in ids:
                continue
            state = STATUS[g["state"]]
            matched = [e for e in self.data["events"] if e["id"] == g["id"]]
            last = matched[-1] if matched else None
            detail = ""
            if last and last.get("voice"):
                detail = "，收到播放回执" if last.get("ack") else "，播放尚未确认"
            elif last and "note" in last["steps"]:
                detail = "，已记录"
            rows.append(f"{g['target']}，{state}，命中{g['count']}次{detail}")
        line = "。".join(rows)
        return line if len(line) <= 210 else "。".join(rows[:2]) + "。其他委托可查看记录。"

    def report(self, ids, details):
        plans = [g for g in self.plans if not ids or g["id"] in ids]
        lines = [f"#{g['id']} {g['target']} {STATUS[g['state']]} {g['count']}次" for g in plans]
        if details:
            for e in reversed(self.data["events"]):
                if ids and e["id"] not in ids:
                    continue
                stamp = datetime.fromtimestamp(e["time"], ZONE).strftime("%m-%d %H:%M:%S")
                lines.append(
                    f"#{e['id']} {stamp} "
                    + " ".join(LABEL[a] + " " + str(v) for a, v in e["steps"].items())
                    + (" 已播报" if e.get("ack") else " 未确认播报" if e.get("voice") else "")
                )
        return lines

    def record(self, i, steps, kind, now):
        data = copy.deepcopy(self.data)
        g = next(g for g in data["goals"] if g["id"] == i and g["state"] == "active")
        if kind == "hit":
            if g["present"]:
                raise ValueError("duplicate")
            g["count"] += 1
            g["present"] = True
        if kind == "check":
            g["check"] = 0
        voice = steps.get("summary") or steps.get("speak")
        delay = steps.get("check")
        if delay:
            g["check"] = min(now + delay, g["until"])
        if kind == "end" or g["limit"] and g["count"] >= g["limit"] and not g["check"]:
            g["state"] = "done"
        event = dict(id=i, token=uuid.uuid4().hex, time=now, kind=kind, steps=steps, voice=voice, ack=False)
        data["events"].append(event)
        data["events"] = data["events"][-500:]
        self.save(data)
        return event

    def ack(self, token):
        data = copy.deepcopy(self.data)
        for e in data["events"]:
            if e["token"] == token and e["voice"] and not e["ack"]:
                e["ack"] = True
                self.save(data)
                return True
        return False


def literal_reminder(g, kind):
    """Deliver only a literal, reviewed one-shot reminder after the normal fresh vision check."""
    if (
        kind != "hit"
        or not g.get("reviewed")
        or g["source"] != "vision"
        or g["limit"] != 1
        or g["count"]
        or g["actions"] != ["speak"]
        or g.get("minutes")
        or g.get("stop_when")
        or g.get("check")
    ):
        return None
    m = re.fullmatch(
        r"(?:看到|看见)" + re.escape(g["target"]) + r"(?:的时候|时)?[，, ]*(?:就)?提醒我([一-鿿]{0,18})",
        g["intent"],
    )
    if not m or re.search(
        "什么|怎么|哪个|哪里|多少|是否|告诉|查询|检查一下有没有|如果|需要|然后|不要|问题|纪要|判断|找出|说出|颜色|形状|结果",
        m[1],
    ):
        return None
    msg = "看到" + g["target"] + "了" + ("，记得" + m[1] if m[1] else "") + "。"
    if RISK.search(msg) or UNSAFE.search(msg) or BLOCK.search(msg):
        return None
    return clean(msg, 80)


class Delegate:
    def __init__(self, voice, root):
        self.v = voice
        self.book = Ledger(root, voice.session.owner)
        self.absence = {}
        self.previous_sample = None
        self.previous_jpeg = None
        self.sample_start = -1000
        self.version = 0
        self.queue = []
        self.pending = None
        self.samples = 0
        self.last_frame = None
        self.lock = asyncio.Lock()
        self.task = asyncio.create_task(self.run())

    @property
    def active(self):
        return [g for g in self.book.plans if g["state"] == "active"]

    def invalidate(self):
        self.version += 1
        self.previous_sample = None
        self.previous_jpeg = None
        self.absence.clear()

    def pause_sounds(self):
        self.invalidate()
        ids = [g["id"] for g in self.active if g["source"] == "sound"]
        if ids:
            self.book.manage("pause", ids)
        if ids:
            self.drop(ids)

    def suspend(self):
        self.invalidate()
        self.book.pause()
        self.queue.clear()
        self.pending = None

    async def close(self):
        self.task.cancel()
        await asyncio.gather(self.task, return_exceptions=True)
        self.book.close()

    def context(self):
        plans = self.book.plans
        return keyset([g for g in plans if g["state"] in ("active", "paused") or g in plans[-8:]])

    async def command(self, calls, text, *, reviewed=False):
        self.invalidate()
        try:
            if not calls:
                raise ValueError("missing")
            if all(name == "delegate" for name, args in calls):
                plans = [p for name, args in calls for p in args["plans"]]
                if self.samples >= 300:
                    return {"op": "private", "reply": "本次采样已达上限，已暂停。"}
                reply = self.book.grant(plans, text, self.v.perception.listening, reviewed=reviewed)
                t = getattr(self.v, "timeline", None)
                if t and t.enabled:
                    ids = [p["id"] for p in plans]
                    if len(plans) == 1:
                        i = ids[0] or self.book.data["next"] - 1
                        g = next(g for g in self.book.plans if g["id"] == i)
                        t.focus = i
                        if g["limit"] == 1 and len(g["actions"]) == 1 and g["state"] == "active":
                            label = {
                                "note": "只做记录，不出声",
                                "speak": "我会提醒你",
                                "todo": "记到你的待办里",
                            }.get(g["actions"][0])
                            if label:
                                reply = "好，" + g["condition"] + "时，" + label + "。"
                    else:
                        t.focus = None
                self.drop([p["id"] for p in plans])
            else:
                [(name, args)] = calls
                if name == "clarify":
                    return {"op": "private", "reply": clean(args["text"])}
                if name != "manage":
                    raise ValueError("unknown")
                op = args["operation"]
                reply = self.book.manage(op, args["ids"], text, self.v.perception.listening)
                if op in ("erase", "cancel", "pause", "finish"):
                    self.drop(args["ids"])
            await self.status()
            return {"op": "private", "reply": reply}
        except (TypeError, KeyError, ValueError, AttributeError) as exc:
            print("goal_rejection", type(exc).__name__, flush=True)
            reason = {
                "unsafe content": "我只能处理私有委托，不能对外发送、操作设备或执行代码。",
                "expired": "这项委托已到期或达到次数，请重新交代。",
                "scope": "请再说一遍需要我做的事，外部操作未授权。",
                "ambiguous": "你指的是哪一项委托？",
                "capacity": "委托已满，请先结束或删除不用的项目。",
                "source": "声音委托还需要开启主动建议。",
                "archive": "请说出要参考哪份纪要，比如它的项目名称。",
                "grounding": "没听清具体目标，请再说一遍。",
                "bounds": "一次最多三十分钟或一百次，请缩短范围。",
                "specific erase required": "请明确要删除的委托名称或编号。",
            }.get(str(exc))
            return {
                "op": "private",
                "reply": reason or "没有更改。请再说一次目标和希望我做的事。",
            }

    def drop(self, ids):
        self.queue = [e for e in self.queue if ids and e["id"] not in ids]
        if self.pending and (not ids or self.pending["id"] in ids):
            self.pending = None

    async def status(self):
        await self.v.session.emit("goals", text=" · ".join(self.book.report([], False)[-8:]) or "暂无委托")

    async def control(self, msg):
        op = msg["op"]
        if op == "action_ack":
            if (
                self.pending
                and self.pending["token"] == msg.get("event")
                and time.time() - self.pending["time"] < 40
            ):
                if self.book.ack(msg["event"]):
                    print("goal_ack", flush=True)
                self.pending = None
        elif op == "results":
            offset = max(0, min(600, int(msg.get("offset", 0))))
            lines = self.book.report([], True)
            await self.v.session.emit(
                "memory", text="\n".join(lines[offset : offset + 12]) or "没有更多委托记录"
            )
        elif op in ("erase_goals", "cancel"):
            ids = [] if op == "cancel" or msg.get("id") == "all" else [int(msg["id"])]
            self.invalidate()
            self.v.control_epoch += 1
            try:
                self.book.manage("erase" if op == "erase_goals" else "cancel", ids, "删除全部")
                self.drop(ids)
            except ValueError:
                return
            await self.status()
            await self.v.session.emit("memory", text="已更新委托")
        else:
            return False
        return True

    def guard(self):
        return self.version, self.v.serial, self.v.control_epoch

    def valid(self, epoch):
        return (
            self.guard() == epoch
            and self.v.camera
            and not self.v.closed
            and not self.v.switching
            and not self.v.perception.hearing()
            and not getattr(self.v, "speaking", False)
        )

    async def infer(self, mode, **data):
        data.setdefault("已有资料", [])
        started = time.monotonic()
        result = await self.v.router.infer(json.dumps(dict(mode=mode, **data), ensure_ascii=False))
        print("goal_ms", mode, round(1000 * (time.monotonic() - started)), flush=True)
        return result

    async def act(self, g, evidence, epoch, kind="hit", *, visible=None):
        count = g["count"] + (kind == "hit")
        final = kind == "end" or g["limit"] and count >= g["limit"]
        scope = set(g["actions"])
        if not final:
            scope.discard("summary")
        if kind == "end":
            scope &= {"summary"}
        if kind == "hit" and "check" in scope:
            scope.discard("speak")
        if kind == "check":
            scope.discard("check")
            if "speak" in scope:
                scope = {"speak"}
        if not scope and kind == "hit":
            scope = {"note"}
        steps = {}
        if literal := literal_reminder(g, kind):
            steps["speak"] = literal
            print("goal_ms literal", 0, flush=True)
        elif scope:
            query = g["condition"] + " " + g["intent"]
            refs = self.v.memory.store.candidates(query) if self.v.memory.enabled else {}
            notes = []
            if g["minutes"]:
                archive = PrivateArchive(self.book.root, self.book.owner)
                try:
                    notes = [archive.get(r["id"])[:350] for r in archive.search(g["minutes"])[:2]]
                finally:
                    archive.close()
                if not notes:
                    notes = ["指定纪要没有匹配结果。禁止猜测或用个人资料代替，请如实告知未查到记录。"]
            recent = [e["steps"].get("note", "") for e in self.book.data["events"] if e["id"] == g["id"]][-5:]
            result = await self.infer(
                "act",
                intent=g["intent"],
                target=g["target"],
                condition=g["condition"],
                stop_when=g.get("stop_when", ""),
                evidence=evidence,
                fresh_frame_match=visible,
                count=count,
                phase=kind,
                allowed=sorted(scope),
                工作纪要=notes,
                之前的记录=recent,
                已有资料=[[r["id"], r["kind"], r["topic"], r["fact"]] for r in refs.values()],
                当前自述=self.v.perception.details()["近期用户发言"],
            )
            if not self.valid(epoch):
                return
            [(name, args)] = result["calls"]
            if name != "perform":
                return
            for step in args["steps"]:
                a = step["action"]
                if a not in scope or a in steps:
                    return
                if a == "check":
                    delay = step["delay"]
                    if type(delay) is not int or not 5 <= delay <= 600 or time.time() + delay >= g["until"]:
                        return
                    steps[a] = delay
                else:
                    # The action model chooses delivery. It cannot contradict the fresh
                    # vision result or turn a miss into a claim about the wider world.
                    if kind == "check" and visible is not None and a in ("speak", "note"):
                        outcome = "还能看到" if visible else "没有看到"
                        value = clean(f"刚又看了一次，当前画面里{outcome}{g['target']}。", 80)
                    else:
                        value = clean(step["text"], 80)
                    if RISK.search(value):
                        return
                    steps[a] = value
            if not steps or not scope <= steps.keys():
                return
        if not self.valid(epoch) or kind != "end" and time.time() >= g["until"]:
            return
        e = self.book.record(g["id"], steps, kind, time.time())
        if e["voice"]:
            self.queue.append(e)
        await self.status()

    async def sample(self, source, signal):
        async with self.lock:
            epoch = self.guard()
            now = time.time()
            plans = [
                g
                for g in self.active
                if g["source"] == source
                and now < g["until"]
                and (not g["limit"] or g["count"] < g["limit"] or 0 < g["check"] <= now)
            ]
            if not plans or not self.valid(epoch) or self.samples >= 300:
                return
            self.samples += 1
            data = {"image": signal} if source == "vision" else {"声音类别": signal}
            started = time.monotonic()
            conditions = [dict(id=g["id"], condition=g["condition"]) for g in plans]
            # Independent predicates, one multimodal request. Never infer a stop from a miss.
            conditions.extend(
                dict(id=-g["id"], condition=g["stop_when"]) for g in plans if g.get("stop_when")
            )
            result = await self.infer("observe", 条件=conditions, **data)
            if not self.valid(epoch) or time.monotonic() - started > 9:
                return
            for g in plans:
                if not self.valid(epoch):
                    break
                i = g["id"]
                if g.get("stop_when") and any(
                    x.get("id") == -i and x.get("state") == "present" and strong(x, "confidence", 90)
                    for x in result["observations"]
                ):
                    await self.act(g, "达到停止条件" + g["stop_when"], epoch, "end")
                    continue
                rows = [x for x in result["observations"] if x.get("id") == i and strong(x, "confidence", 88)]
                if len(rows) != 1:
                    self.absence.pop(i, None)
                    continue
                row = rows[0]
                due = 0 < g["check"] <= now
                if row["state"] == "absent":
                    self.absence[i] = self.absence.get(i, 0) + 1
                    if self.absence[i] >= 2:
                        self.clear_presence(i)
                    if due:
                        await self.act(g, "复查的新画面中未见目标", epoch, "check", visible=False)
                elif row["state"] == "present":
                    self.absence.pop(i, None)
                    if due or not g["present"]:
                        try:
                            await self.act(
                                g,
                                clean(row["evidence"]),
                                epoch,
                                "check" if due else "hit",
                                visible=True if due else None,
                            )
                        except (ValueError, TypeError, KeyError):
                            print("goal_step_rejected", flush=True)
                else:
                    self.absence.pop(i, None)

    def clear_presence(self, i):
        data = copy.deepcopy(self.book.data)
        for plan in data["goals"]:
            if plan["id"] == i and plan["present"]:
                plan["present"] = False
                self.book.save(data)
                return

    def should_sample(self, now, sample, jpeg, plans):
        elapsed = now - self.sample_start
        if self.previous_sample is None or any(0 < g["check"] <= time.time() for g in plans):
            return True
        if elapsed < 1.0:
            return False
        if changed(self.previous_sample, sample):
            return True
        # Skip only byte-identical repeats. Never reuse a hit as fresh evidence.
        if jpeg == self.previous_jpeg and not any(self.absence.get(g["id"]) == 1 for g in plans):
            return elapsed >= 5
        return elapsed >= 2.2

    async def tick(self):
        now = time.time()
        if self.pending and now - self.pending["time"] >= 30:
            self.pending = None
        if not self.valid(self.guard()):
            return
        if self.queue and not self.pending:
            e = self.queue.pop(0)
            if now - e["time"] < 25:
                self.pending = e
                self.v.perception.busy_until = time.monotonic() + 1.5
                await self.v.session.emit(
                    "action", text=e["voice"], event=e["token"], expires=int((now + 9) * 1000)
                )
            return
        if self.lock.locked() or self.v.router.lock.locked():
            return
        for g in self.active:
            if now >= g["until"]:
                if now - g["until"] < 20:
                    await self.act(g, "观察期限已到", self.guard(), "end")
                else:
                    self.book.manage("finish", [g["id"]])
                return
            if (
                g["source"] == "sound"
                and g["present"]
                and time.monotonic() - self.v.perception.last_sound > 4
            ):
                self.clear_presence(g["id"])
        if self.samples >= 300 and self.active:
            self.suspend()
            await self.v.session.emit("info", text="本次委托采样到达上限，已暂停。")
            return
        frame = self.v.frame
        if (
            frame
            and frame[0] != self.last_frame
            and time.monotonic() - frame[1] < 2
            and any(g["source"] == "vision" for g in self.active)
        ):
            self.last_frame = frame[0]
            epoch = self.guard()
            sample, image = await asyncio.to_thread(prepare, frame[2])
            now = time.monotonic()
            if self.valid(epoch) and self.should_sample(now, sample, frame[2], self.active):
                self.previous_sample, self.previous_jpeg = sample, frame[2]
                self.sample_start = now
                print("goal_ms frame_age", round((now - frame[1]) * 1000), flush=True)
                await self.sample("vision", image)

    async def run(self):
        while not self.v.closed:
            start = time.monotonic()
            try:
                await self.tick()
            except Exception as ex:
                print("goal_error", type(ex).__name__, flush=True)
            await asyncio.sleep(
                max(0.04, (0.20 if self.active or self.queue else 0.45) - (time.monotonic() - start))
            )
