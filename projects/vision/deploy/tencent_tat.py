"""Tokyo Lighthouse: inspect the agent, check a host, or update an initialized gateway."""
import argparse
import base64
import json
import os
import re
import subprocess
import sys
import time

from tencentcloud.common.credential import Credential
from tencentcloud.common.exception.tencent_cloud_sdk_exception import TencentCloudSDKException
from tencentcloud.common.profile.client_profile import ClientProfile
from tencentcloud.tat.v20201028 import models, tat_client

import publish

REGION = "ap-tokyo"
KEYS = ("VISION_TENCENT_SECRET_ID", "VISION_TENCENT_SECRET_KEY")
TARGET = "VISION_TENCENT_INSTANCE_ID"
CHECK = """set -eu
test "$(id -un)" = ubuntu
. /etc/os-release
printf 'system=%s-%s arch=%s\\n' "$ID" "$VERSION_ID" "$(uname -m)"
for port in 443 8766; do
    listeners=$(ss -H -ltn "sport = :$port")
    if [ -n "$listeners" ]; then state=busy; else state=free; fi
    printf 'port=%s %s\\n' "$port" "$state"
done
for package in caddy nginx docker; do
    if command -v "$package" >/dev/null; then printf 'found=%s\\n' "$package"; fi
done
if id vision >/dev/null 2>&1; then echo 'account=vision'; fi
"""
SMOKE = """set -eu
test "$(id -un)" = vision
export PATH="$HOME/engine/usr/bin:$PATH"
export XDG_RUNTIME_DIR="/run/user/$(id -u)"
export DOCKER_HOST="unix://$XDG_RUNTIME_DIR/docker.sock"
"$HOME/vision/deploy.sh" check
"""


def request(cls, **fields):
    obj = cls()
    obj.from_json_string(json.dumps(fields))
    return obj


def online(client, instance):
    if not re.fullmatch(r"lhins-[a-z0-9]{8,32}", instance):
        raise ValueError("Expected a Lighthouse instance ID in " + TARGET)
    reply = client.DescribeAutomationAgentStatus(request(
        models.DescribeAutomationAgentStatusRequest, InstanceIds=[instance]))
    agents = reply.AutomationAgentSet or []
    if (len(agents) != 1 or agents[0].InstanceId != instance or
            agents[0].AgentStatus != "Online" or agents[0].Environment != "Linux"):
        raise RuntimeError("The selected Tokyo Linux agent is not confirmed online.")


def run(client, instance, mode):
    online(client, instance)
    if mode == "status":
        print("Tokyo Lighthouse Linux agent is online.")
        return
    if mode == "preflight":
        script, user = CHECK, "ubuntu"
    elif mode == "check":
        script, user = SMOKE, "vision"
    elif mode == "publish":
        env = {k: os.environ[k] for k in ("PATH", "LANG", "LC_ALL") if k in os.environ}
        subprocess.run([sys.executable, "-B", "-m", "unittest", "test_gateway"],
                       cwd=publish.GATEWAY, env=env, check=True)
        script, user = publish.source_command(), "vision"
    else:
        raise ValueError("Unsupported action")
    payload = base64.b64encode(("#!/bin/bash\n" + script).encode()).decode()
    if len(payload) > 65536:
        raise ValueError("TAT payload exceeds 64 KiB")
    result = client.RunCommand(request(
        models.RunCommandRequest, CommandName="vision-" + mode, CommandType="SHELL",
        InstanceIds=[instance], Username=user, WorkingDirectory="/home/" + user,
        Timeout=120, Content=payload, SaveCommand=False, EnableParameter=False))
    invocation = result.InvocationId
    if not invocation:
        raise RuntimeError("No invocation ID. Check TAT before retrying.")
    deadline = time.monotonic() + 155
    while time.monotonic() < deadline:
        reply = client.DescribeInvocationTasks(request(
            models.DescribeInvocationTasksRequest, HideOutput=mode != "preflight",
            Filters=[{"Name": "invocation-id", "Values": [invocation]}]))
        tasks = reply.InvocationTaskSet or []
        if tasks:
            if (len(tasks) != 1 or tasks[0].InvocationId != invocation or
                    tasks[0].InstanceId != instance):
                raise RuntimeError("Unmatched invocation result")
            task = tasks[0]
            if task.TaskStatus == "SUCCESS":
                if not task.TaskResult or task.TaskResult.ExitCode != 0:
                    raise RuntimeError("No confirmed zero exit code")
                if mode == "preflight":
                    report = base64.b64decode(task.TaskResult.Output, validate=True).decode()
                    for line in report.splitlines():
                        if re.fullmatch(r"system=ubuntu-[0-9.]+ arch=[a-z0-9_]+|port=(443|8766) (free|busy)|found=(caddy|nginx|docker)|account=vision", line):
                            print(line)
                print("Vision " + mode + " completed.")
                return
            if task.TaskStatus not in ("PENDING", "DELIVERING", "DELIVER_DELAYED", "RUNNING"):
                raise RuntimeError("TAT did not succeed. Inspect the task in the Tencent console.")
        time.sleep(3)
    raise RuntimeError("TAT result timed out. Verify the existing task before retrying.")


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("action", choices=("status", "preflight", "check", "publish"), nargs="?", default="status")
    args = cli.parse_args()
    names = (*KEYS, TARGET)
    values = [os.getenv(k, "").strip() for k in names]
    missing = [name for name, value in zip(names, values) if not value]
    if missing:
        cli.error("Missing environment variables: " + ", ".join(missing))
    # The SDK passes certifi explicitly, overriding the trust bundle configured
    # by the managed environment. Keep verification on even without overrides.
    profile = ClientProfile()
    profile.httpProfile.certification = (os.getenv("REQUESTS_CA_BUNDLE") or
                                         os.getenv("SSL_CERT_FILE") or None)
    client = tat_client.TatClient(Credential(*values[:2]), REGION, profile)
    try:
        run(client, values[2], args.action)
    except TencentCloudSDKException as exc:
        code = exc.get_code() or ""
        safe = code if re.fullmatch(r"[A-Za-z.]{1,80}", code) else "SDK request failed"
        sys.exit("Tencent API: " + safe)
    except (ValueError, RuntimeError, subprocess.CalledProcessError) as exc:
        sys.exit(str(exc))


if __name__ == "__main__":
    main()
