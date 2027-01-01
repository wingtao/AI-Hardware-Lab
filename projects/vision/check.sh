#!/usr/bin/env bash
# Run with gateway dependencies installed and JDK/Android SDK configured.
set -eu
(cd "$(dirname "$0")/personal_agent" && python3 -B -m unittest test_personal_agent test_memory test_voice test_acoustic test_minutes test_goals test_timeline test_local_follow)
cd "$(dirname "$0")/gateway"
python3 -m unittest -v
export VISION_TEST_TOKEN="$(python3 -c 'import secrets;print(secrets.token_hex(24))')"
VISION_TOKEN="$VISION_TEST_TOKEN" python3 run.py &
pid=$!
trap 'kill "$pid" 2>/dev/null || true' EXIT
sleep 1
kill -0 "$pid"
curl -fsS http://127.0.0.1:8766/health
cd ../android
"${GRADLE:-./gradlew}" testDebugUnitTest assembleDebug --rerun-tasks
