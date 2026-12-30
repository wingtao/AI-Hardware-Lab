"""Use a private, temporary Workbench CLI profile. No arguments checks it offline."""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile


CLI = "/workspace/vision-tools/bin/workbench"
KEYS = ("VISION_RAM_KEY_ID", "VISION_RAM_KEY_SECRET", "VISION_RAM_ROLE_ARN")


def main(args, *, verify_exec=False):
    env = os.environ.copy()
    for key in ("DASHSCOPE_API_KEY", "OPENAI_API_KEY", "VISION_TOKEN",
                "VISION_TENCENT_SECRET_ID", "VISION_TENCENT_SECRET_KEY"):
        env.pop(key, None)
    missing = [name for name in KEYS if not env.get(name, "").strip()]
    if missing:
        sys.exit("Missing personal variables: " + ", ".join(missing))
    key_id, secret, role = (env.pop(name).strip() for name in KEYS)
    if not re.fullmatch(r"acs:ram::[0-9]{8,20}:role/vision-deploy", role):
        sys.exit("Check the vision-deploy role ARN in RAM.")
    if not os.access(CLI, os.X_OK):
        sys.exit("Install Workbench CLI in /workspace/vision-tools/bin first.")
    profile = dict(mode="RamRoleArn", access_key_id=key_id, access_key_secret=secret,
                   ram_role_arn=role, role_session_name="vision-codex")
    with tempfile.TemporaryDirectory(prefix="vision-wb-", dir="/tmp") as home:
        env["HOME"] = home
        folder = Path(home) / ".workbench"
        folder.mkdir(mode=0o700)
        config = folder / "config.json"
        with os.fdopen(os.open(config, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "w") as f:
            json.dump({"current": "default", "profiles": {"default": profile}}, f)
        if not args:
            result = subprocess.run([CLI, "config", "list", "--output", "json"],
                                    env=env, capture_output=True, timeout=15)
            if result.returncode or b"default" not in result.stdout:
                sys.exit("Could not load temporary Workbench profile.")
            print("Local profile loaded. No cloud authentication or remote command attempted.")
            return 0
        if args[0] not in {"exec", "upload", "download"}:
            sys.exit("Expected exec, upload or download.")
        try:
            if not verify_exec:
                return subprocess.run([CLI, *args], env=env).returncode
            result = subprocess.run([CLI, *args, "--output", "json"], env=env, capture_output=True)
            try:
                remote = json.loads(result.stdout)
            except ValueError:
                remote = {}
            if result.returncode or remote.get("exit_code") != 0:
                print("Release failed. Check Workbench access and the gateway health.", file=sys.stderr)
                return 1
            print("Remote release and gateway smoke test passed.")
            return 0
        finally:
            # This CLI daemon is private to our temporary HOME, never the user's normal one.
            for action in (["session", "close", "--all"], ["daemon", "stop"]):
                try:
                    result = subprocess.run([CLI, *action], env=env, capture_output=True, timeout=20)
                    if result.returncode:
                        print(f"Workbench {action[0]} cleanup not confirmed", file=sys.stderr)
                except subprocess.TimeoutExpired:
                    print(f"Workbench {action[0]} cleanup timed out", file=sys.stderr)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
