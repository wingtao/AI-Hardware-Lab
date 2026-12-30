#!/usr/bin/env bash
# Foreground pair for a private environment. Do not expose this on a public host.
set -eu
cd "$(dirname "$0")/.."
unset VISION_TENCENT_SECRET_ID VISION_TENCENT_SECRET_KEY
unset VISION_RAM_KEY_SECRET VISION_RAM_KEY_ID VISION_RAM_ROLE_ARN OPENAI_API_KEY
export VISION_PROVIDER=qwen
export VISION_TOKEN="$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')"
python3 - <<'PY'
import socket
for port in (3000, 8766):
    with socket.socket() as sock:
        sock.bind(("0.0.0.0", port))
PY
python3 gateway/run.py &
gateway=$!
trap 'kill "$gateway" "${preview:-$gateway}" 2>/dev/null || true; wait || true' EXIT
trap 'exit 130' INT TERM
python3 deploy/smoke.py
unset DASHSCOPE_API_KEY DASHSCOPE_WORKSPACE_ID
python3 preview/serve.py &
preview=$!
wait -n "$gateway" "$preview"
