"""Publish only the two approved gateway sources through a single Workbench exec."""
import argparse
import base64
import hashlib
import io
import os
from pathlib import Path
import re
import subprocess
import sys
import tarfile
import textwrap

import ram_workbench

GATEWAY = Path(__file__).resolve().parents[1] / "gateway"


def source_command():
    data = io.BytesIO()
    with tarfile.open(fileobj=data, mode="w:gz") as archive:
        for name in ("app.py", "providers.py", "requirements.txt", "Dockerfile"):
            file = GATEWAY / name
            if file.is_symlink() or not file.is_file():
                raise ValueError(f"Expected regular file {name}")
            archive.add(file, arcname=name, recursive=False)
    bundle = data.getvalue()
    body = textwrap.fill(base64.b64encode(bundle).decode("ascii"), 120)
    if len(body) > 48000:
        raise ValueError("Source bundle too large for an inline deployment")
    return f"""set -eu
test "$(id -un)" = vision
cd "$HOME"
export PATH="$HOME/engine/usr/bin:$PATH"
export XDG_RUNTIME_DIR="/run/user/$(id -u)"
export DOCKER_HOST="unix://$XDG_RUNTIME_DIR/docker.sock"
umask 077
release=$(mktemp -d)
trap 'rm -rf -- "$release"' EXIT
base64 -d > "$release/source.tar.gz" <<'PAYLOAD'
{body}
PAYLOAD
echo '{hashlib.sha256(bundle).hexdigest()}  '"$release/source.tar.gz" | sha256sum --check --status
tar -C "$release" -xzf "$release/source.tar.gz"
"$HOME/vision/deploy.sh" publish "$release"
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("instance", help="authorized Beijing ECS instance ID")
    args = parser.parse_args()
    if not re.fullmatch("i-[a-z0-9]{8,32}", args.instance):
        parser.error("Invalid instance ID")
    test_env = {k: v for k, v in os.environ.items()
                if k not in ram_workbench.KEYS and k not in ("DASHSCOPE_API_KEY", "OPENAI_API_KEY", "VISION_TOKEN")}
    subprocess.run([sys.executable, "-B", "-m", "unittest", "test_gateway"],
                   cwd=GATEWAY, env=test_env, check=True)
    return ram_workbench.main(["exec", "-i", args.instance, "-r", "cn-beijing",
                               "-u", "vision", "--timeout", "120", "-c", source_command()], verify_exec=True)


if __name__ == "__main__":
    sys.exit(main())
