#!/bin/bash
# Local release from reviewed files. Does not edit Caddy, open ports or start an observation.
set -euo pipefail
umask 077
test "$(id -un)" = vision
base="$HOME/pa"
cd "$(dirname "$0")"
test -x "$base/hermes/.venv/bin/python"
test "$(stat -c %a "$HOME/.local/state/vision/gateway.env")" = 600
if ss -ntH state established 'sport = :8767' | grep -q .; then
    echo 'Active assistant socket, defer release' >&2
    exit 1
fi
curl -fsS http://127.0.0.1:8766/health | grep -q '"up"'
"$base/hermes/.venv/bin/python" -B -m unittest test_personal_agent test_memory test_voice test_acoustic test_minutes test_goals test_timeline test_local_follow
mkdir -p "$base/releases" "$HOME/.config/systemd/user"
dir=$(mktemp -d "$base/releases/pa.XXXXXXXX")
cp local_follow.py timeline.py goals.py goal_tools.py minutes.py meeting.py acoustic.py perception.py text_model.py natural.py semantic.py memory.py realtime.py server.py bridge.py hermes_api.py mcp_tools.py runtime.py vision-pa.service "$dir"
cd "$base"
old=$(readlink -f current || true)
activate() {
    ln -sfn "$1" current
    install -m 600 current/vision-pa.service "$HOME/.config/systemd/user/vision-pa.service"
    systemctl --user daemon-reload
    systemctl --user restart vision-pa.service
    sleep 2
    systemctl --user is-active --quiet vision-pa.service &&
        ss -ltnH 'sport = :8767' | grep -q '127.0.0.1:8767'
}
if ! activate "$dir"; then
    if [[ -n "$old" && -f "$old/vision-pa.service" && "$old" != "$dir" ]]; then
        activate "$old"
    else
        systemctl --user stop vision-pa.service
    fi
    exit 1
fi
systemctl --user enable vision-pa.service
printf 'Activated %s\nPrevious %s\n' "$dir" "$old"
