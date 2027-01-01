"""Read numeric timing and usage counters within synthetic replay windows. No request contents."""

from collections import defaultdict
from pathlib import Path
import json
import math
import statistics
import subprocess
import sys


def summary(values):
    values = sorted(values)
    return [len(values), round(statistics.median(values), 3), values[math.ceil(len(values) * 0.95) - 1]]


def ranges(version):
    tests = {}
    for file in sorted(Path("day16").glob(version + "-*.log")):
        case = None
        for line in file.read_text().splitlines():
            if line.startswith("case "):
                _, case, ts = line.split()
                start = float(ts)
                rows = []
            elif line.startswith("end ") and case:
                tests[case] = (start, float(line.split()[-1]), rows)
                case = None
            elif case:
                rows.append(line)
    return tests


def report(version):
    result = ranges(version)
    if not result:
        return
    costs = defaultdict(lambda: [0, 0, 0, 0])
    samples = defaultdict(list)
    actions = 0
    for name, (start, end, rows) in result.items():
        for row in rows:
            parts = row.split()
            if not parts:
                continue
            if parts[0] == "turn" and parts[2] != "None" and float(parts[2]) >= 0:
                samples["turn"].append(float(parts[2]))
                if parts[1] in ("once", "watch", "pair", "dual", "split"):
                    samples["visual_request"].append(float(parts[2]))
                if name == "qa":
                    samples["qa"].append(float(parts[2]))
            if parts[0] == "frame" and "'action'" in row:
                samples["visual_action"].append(float(parts[2]))
                if parts[1] == "lamp":
                    samples["lamp"].append(float(parts[2]))
            if parts[0] == "tts_proxy":
                samples["proxy"].append(float(parts[1]))
        data = subprocess.check_output(
            [
                "journalctl",
                "--user",
                "-u",
                "vision-pa",
                "-o",
                "cat",
                "--since",
                f"@{start:.5f}",
                "--until",
                f"@{end:.5f}",
            ],
            text=True,
        )
        for line in data.splitlines():
            fields = line.split()
            if not fields:
                continue
            if fields[0] == "pa_usage":
                _, kind, inp, out, cached = fields
                key = "model"
            elif fields[0] == "ear_usage":
                _, inp, out, cached, ms = fields
                key = "ear"
                samples["ear_ms"].append(int(ms))
            elif fields[0] in ("voice_ms", "goal_ms"):
                samples[fields[1] + "_ms"].append(int(fields[2]))
                continue
            else:
                actions += int(line == "goal_ack")
                continue
            costs[key] = [x + y for x, y in zip(costs[key], (1, int(inp), int(out), int(cached)))]
    print(version, "completed", list(result), "action_ack", actions)
    print("usage", json.dumps(costs))
    print("distribution", json.dumps({k: summary(v) for k, v in samples.items()}))
    print("qa", samples["qa"], "lamp", samples["lamp"])


if __name__ == "__main__":
    report(sys.argv[1])
