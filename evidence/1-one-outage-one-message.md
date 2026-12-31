# Run 1: one outage, one message, and silence in between

- workflow run: https://github.com/ahmed-default/uptime-check-telegram/actions/runs/53013303993
- commit: e0b30d3 (ci: move off the deprecated node 20 action versions)
- job: `one outage, one message`, ubuntu-latest, 6s. All four jobs in that run green.
- script: `scripts/scenario.sh`, the same file you can run on your own machine.

Copied from the run summary, not retyped:

```
1. the page is up: the first run only remembers it
UP    demo-page  200  9ms

2. the page is gone: one alert
DOWN  demo-page  no answer  14ms  URLError: <urlopen error [Errno 111] Connection refused>
--- sent to telegram ---
DOWN demo-page
http://127.0.0.1:8099/
no answer (URLError: <urlopen error [Errno 111] Connection refused>) in 14ms
first seen down 2026-12-31T18:02:22+00:00

3. still gone: nothing, which is the whole point
DOWN  demo-page  no answer  10ms  URLError: <urlopen error [Errno 111] Connection refused>

4. the page is back: one recovery alert
UP    demo-page  200  9ms
--- sent to telegram ---
BACK UP demo-page
http://127.0.0.1:8099/
answered 200 in 9ms, after 3 seconds down

what the fake telegram api received
2 calls
--- call 1: POST /bot123456:test-token/sendMessage (application/x-www-form-urlencoded)
    chat_id: -1001234567890
    | DOWN demo-page
    | http://127.0.0.1:8099/
    | no answer (URLError: <urlopen error [Errno 111] Connection refused>) in 14ms
    | first seen down 2026-12-31T18:02:22+00:00
--- call 2: POST /bot123456:test-token/sendMessage (application/x-www-form-urlencoded)
    chat_id: -1001234567890
    | BACK UP demo-page
    | http://127.0.0.1:8099/
    | answered 200 in 9ms, after 3 seconds down

two messages, one for the outage and one for the recovery, and nothing in between.
```

The page is a real `python3 -m http.server` on port 8099 and the Bot API is
`tests/fake_telegram.py` on port 8098. Both are separate processes from the
checker, so every message above crossed a socket. Step 3 is the point of the
whole repository: the site was still down and nothing was sent, because the state
file already said it was down.

## What this does not prove

No real bot token was used, so this proves the message leaves the program, is
addressed the way the Bot API requires (`POST /bot<token>/sendMessage`, form
encoded, `chat_id` and `text`), and that the checker reads the answer. It does not
prove Telegram accepted a message for a real chat. That needs a token and a chat
id from the account the alerts should reach.
