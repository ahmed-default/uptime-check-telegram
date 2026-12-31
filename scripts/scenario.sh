#!/usr/bin/env bash
# The whole story in one run, with real processes and a real state file:
# a page that is up, a page that goes down, a page that is still down, a page
# that comes back, and the two messages the fake Telegram API received.
#
# The numbers and the transcript here are what the README quotes.
set -euo pipefail

PAGE_PORT=${PAGE_PORT:-8099}
BOT_PORT=${BOT_PORT:-8098}
WORK=$(mktemp -d)
SUMMARY=${GITHUB_STEP_SUMMARY:-/dev/null}
BOT_PID=""
PAGE_PID=""

say() { printf '%s\n' "$@" | tee -a "$SUMMARY"; }

cleanup() {
  [ -n "$PAGE_PID" ] && kill "$PAGE_PID" 2>/dev/null || true
  [ -n "$BOT_PID" ] && kill "$BOT_PID" 2>/dev/null || true
}
trap cleanup EXIT

start_page() {
  python3 -m http.server "$PAGE_PORT" --bind 127.0.0.1 --directory fixtures >/dev/null 2>&1 &
  PAGE_PID=$!
  for _ in $(seq 1 100); do
    if curl -fsS "http://127.0.0.1:$PAGE_PORT/" >/dev/null 2>&1; then return 0; fi
    sleep 0.1
  done
  echo "the page never answered" >&2
  return 1
}

stop_page() {
  kill "$PAGE_PID" 2>/dev/null || true
  wait "$PAGE_PID" 2>/dev/null || true
  PAGE_PID=""
}

run_check() {
  say ""
  say "### $1"
  say '```'
  python3 uptime.py --targets "$WORK/targets.json" --state "$WORK/state.json" --timeout 3 2>&1 | tee -a "$SUMMARY"
  say '```'
}

python3 tests/fake_telegram.py --port "$BOT_PORT" --record "$WORK/telegram.json" --mode ok >/dev/null 2>&1 &
BOT_PID=$!

export TELEGRAM_BOT_TOKEN="123456:test-token"
export TELEGRAM_CHAT_ID="-1001234567890"
export TELEGRAM_API_BASE="http://127.0.0.1:$BOT_PORT"

cat > "$WORK/targets.json" <<JSON
{ "targets": [ { "name": "demo-page", "url": "http://127.0.0.1:$PAGE_PORT/", "expect": 200 } ] }
JSON

start_page
run_check "1. the page is up: the first run only remembers it"
stop_page
run_check "2. the page is gone: one alert"
run_check "3. still gone: nothing, which is the whole point"
sleep 3
start_page
run_check "4. the page is back: one recovery alert"
stop_page

say ""
say "### what the fake telegram api received"
say '```'
python3 - "$WORK/telegram.json" <<'PY' | tee -a "$SUMMARY"
import json
import sys

with open(sys.argv[1], encoding="utf-8") as handle:
    calls = json.load(handle)
print(f"{len(calls)} calls")
for number, call in enumerate(calls, start=1):
    print(f"--- call {number}: POST {call['path']} ({call['content_type']})")
    print(f"    chat_id: {call['fields']['chat_id']}")
    for line in call["fields"]["text"].splitlines():
        print(f"    | {line}")
PY
say '```'

count=$(python3 -c "import json,sys;print(len(json.load(open(sys.argv[1]))))" "$WORK/telegram.json")
if [ "$count" -ne 2 ]; then
  echo "expected 2 messages, the fake api received $count" >&2
  exit 1
fi
say ""
say "two messages, one for the outage and one for the recovery, and nothing in between."
