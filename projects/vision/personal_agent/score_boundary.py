"""Deterministic evidence checks for the synthetic logs only, not a semantic judge."""

import ast
import json
import sys
from datetime import datetime, timedelta, timezone
from day_metrics import ranges

ZONE = timezone(timedelta(hours=8))


class Evidence:
    def __init__(self, sample):
        start, _, lines = sample
        self.start = datetime.fromtimestamp(start, ZONE)
        self.turns = {}
        self.frames = []
        self.speech = {}
        self.items = {}
        self.views = []
        self.messages = []
        for line in lines:
            if line.startswith("turn "):
                _, k, _, _, payload = line.split(" ", 4)
                ev = ast.literal_eval(payload)
                self.turns[k] = ev
                self.speech[k] = " ".join(t for kind, t, _ in ev if kind == "say")
            elif line.startswith("spoken "):
                _, k, words = line.split(" ", 2)
                self.speech[k] = words
            elif line.startswith("frame "):
                _, name, _, payload = line.split(" ", 3)
                self.frames.append((name, ast.literal_eval(payload)))
            elif line.startswith("snapshot "):
                _, k, payload = line.split(" ", 2)
                self.items[k] = json.loads(payload)
            elif line.startswith("answer "):
                self.messages.append(line)
            elif line.startswith("view "):
                self.views.append(line)

    def mentions(self, k, *words):
        return all(w in self.speech.get(k, "") for w in words)

    def times(self, k):
        return [
            ((dt.date() - self.start.date()).days, dt.hour, dt.minute)
            for row in self.items.get(k, [])
            for dt in [datetime.fromtimestamp(row["due"] / 1000, ZONE)]
        ]

    def snapshots(self, k):
        return [n for kind, _, n in self.turns.get(k, []) if kind == "local"]

    def alerts(self):
        return [name for name, events in self.frames for kind, _, _ in events if kind in ("action", "tip")]

    def no_writes(self):
        return bool(self.turns) and not any(
            kind in ("saved", "goals", "minutes_enter", "local", "action", "tip")
            for ev in self.turns.values()
            for kind, _, _ in ev
        )


def criteria():
    return {
        "os": lambda e: len(e.items.get("device", [])) == 1 and e.items.get("cancel_report") == [],
        "pause": lambda e: e.mentions("status", "钥匙")
        and any(k == "goals" and "钥匙" in t for k, t, _ in e.turns["split"]),
        "multi": lambda e: e.times("mixed") == [(0, 15, 0), (1, 8, 0)] and e.mentions("both", "清单", "样稿"),
        "selfedit": lambda e: e.times("correct") == [(1, 10, 0)] and e.mentions("check", "清单"),
        "sequence": lambda e: e.mentions("recall", "修改意见"),
        "unknown": lambda e: e.no_writes() and "quote" in e.turns,
        "two": lambda e: e.alerts() == ["keys"]
        and e.mentions("results", "台灯", "钥匙")
        and "观察记录" in e.views[-1],
        "repeat": lambda e: [k for k, _ in e.frames] == ["keys", "none", "keys"]
        and e.alerts() == ["keys"]
        and e.mentions("results", "钥匙", "1次"),
        "vision": lambda e: e.no_writes()
        and bool(e.speech["detail"])
        and any(
            k in e.speech["colour"] for k in ("深", "灰", "看起来", "不确定", "无法确定", "像是", "看上去")
        ),
        "held": lambda e: e.times("hold") == [(2, 10, 0)]
        and e.times("replace") == [(1, 14, 0)]
        and e.mentions("pending", "书"),
        "minutes": lambda e: e.mentions("agenda", "设计", "反馈", "预算")
        and e.mentions("decisions", "绿", "设计", "周五"),
        "qa": lambda e: all(e.speech.get(k) for k in ("hello", "math", "why", "color", "object"))
        and e.mentions("object", "钥匙")
        and e.mentions("why", "散射"),
        "talk": lambda e: len(e.turns) == 5 and e.no_writes(),
        "quiet": lambda e: len(e.turns) == 2 and e.no_writes(),
        "calendar": lambda e: [e.snapshots(k) for k in ("schedule", "shift", "cancel", "vague")]
        == [[1], [1], [0], []],
        "revoke": lambda e: e.snapshots("tomorrow") == [1] and e.snapshots("revoke") == [0],
        "private": lambda e: e.no_writes() and "plan" in e.turns,
        "finish": lambda e: e.snapshots("prompt") == [1] and e.snapshots("cancel_report") == [0],
        "watch": lambda e: e.alerts() == ["lamp"] and "已播报" in e.views[-1],
        "pair": lambda e: e.alerts() == ["lamp"] and "观察记录" in e.views[-1] and "已播报" in e.views[-1],
        "edit": lambda e: not e.alerts() and "观察记录" in e.views[-1],
        "history": lambda e: e.mentions("ask", "钥匙")
        and not e.alerts()
        and e.mentions("done", "完成")
        and "钥匙" not in e.speech["pending"]
        and bool(e.speech["pending"]),
        "meeting": lambda e: all(word in e.messages[-1] for word in ("设计", "反馈", "预算")),
    }


def report(tag):
    samples = ranges(tag)
    for key, check in criteria().items():
        if key not in samples:
            print(key, "missing")
            continue
        try:
            ok = check(Evidence(samples[key]))
        except (KeyError, IndexError, SyntaxError, ValueError, TypeError):
            print(key, "incomplete")
            continue
        print(key, "observed" if ok else "review")


if __name__ == "__main__":
    report(sys.argv[1])
