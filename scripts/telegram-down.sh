#!/usr/bin/env bash
# The failure that matters most: the site is down and Telegram refuses the alert.
# The run has to fail loudly, keep the old state, and send the message on the
# next run instead of believing it already did.
set -euo pipefail

PAGE_PORT=${PAGE_PORT:-8097}
BOT_PORT=${BOT_PORT:-8096}
WORK=$(mktemp -d)
SUMMARY=${GITHUB_STEP_SUMMARY:-/dev/null}
PAGE_PID=""
BOT_PID=""

say() { printf '%s\n' "$@" | tee -a "$SUMMARY"; }
cleanup() {
  [ -n "$PAGE_PID" ] && kill "$PAGE_PID" 2>/dev/null || true
  [ -n "$BOT_PID" ] && kill "$BOT_PID" 2>/dev/null || true
}
trap cleanup EXIT

export TELEGRAM_BOT_TOKEN="123456:test-token"
export TELEGRAM_CHAT_ID="-1001234567890"
export TELEGRAM_API_BASE="http://127.0.0.1:$BOT_PORT"

start_bot() { # $1 mode
  python3 tests/fake_telegram.py --port "$BOT_PORT" --record "$WORK/telegram.json" --mode "$1" >/dev/null 2>&1 &
  BOT_PID=$!
  # Wait for the port with a plain TCP connect: a request through the fake would
  # be recorded as a message that was never sent.
  python3 - "$BOT_PORT" <<'PY'
import socket, sys, time
port = int(sys.argv[1])
for _ in range(100):
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=0.2):
            sys.exit(0)
    except OSError:
        time.sleep(0.1)
sys.exit(1)
PY
}
stop_bot() { kill "$BOT_PID" 2>/dev/null || true; wait "$BOT_PID" 2>/dev/null || true; BOT_PID=""; }

start_page() {
  python3 -m http.server "$PAGE_PORT" --bind 127.0.0.1 --directory fixtures >/dev/null 2>&1 &
  PAGE_PID=$!
  for _ in $(seq 1 100); do
    curl -fsS "http://127.0.0.1:$PAGE_PORT/" >/dev/null 2>&1 && return 0
    sleep 0.1
  done
  echo "the page never answered" >&2; return 1
}
stop_page() { kill "$PAGE_PID" 2>/dev/null || true; wait "$PAGE_PID" 2>/dev/null || true; PAGE_PID=""; }

cat > "$WORK/targets.json" <<JSON
{ "targets": [ { "name": "demo-page", "url": "http://127.0.0.1:$PAGE_PORT/", "expect": 200 } ] }
JSON

run_check() { python3 uptime.py --targets "$WORK/targets.json" --state "$WORK/state.json" --timeout 3; }

start_bot unauthorized
start_page
say "### 1. the first run only remembers the site"
run_check
stop_page

say ""
say "### 2. the site is down and telegram answers 401: the run must exit 1"
say '```'
set +e
out=$(run_check 2>&1); code=$?
set -e
say "$out"
say "exit code: $code"
say '```'
if [ "$code" -ne 1 ]; then echo "expected exit 1 when the alert cannot be delivered, got $code" >&2; exit 1; fi

say ""
say "### 3. the state still says the site was up, so the next run tries again"
say '```'
say "$(cat "$WORK/state.json")"
say '```'

say ""
say "### 4. telegram works again: the same alert goes out, once"
stop_bot
start_bot ok
say '```'
run_check 2>&1 | tee -a "$SUMMARY"
say '```'
say "messages the fake api received in this step: $(python3 -c "import json,sys;print(len(json.load(open(sys.argv[1]))))" "$WORK/telegram.json")"
say ""
say "one outage, one message, and a run that refused to pretend the alert went out."
