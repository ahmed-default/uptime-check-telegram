# uptime-check-telegram

A small uptime check that tells me on Telegram when a site goes down, and when it
comes back.

`curl` already does the request. The part worth writing down is what a monitor does
with the answer: when it should speak, when it should stay quiet, and what it does
when its own alert channel is broken. Every number below was printed by
`.github/workflows/uptime.yml` on GitHub Actions and copied out of the run summary.

## The result

One outage, two messages, and nothing in between. From
[run #14](https://github.com/ahmed-default/uptime-check-telegram/actions/runs/53013303993)
(commit `e0b30d3`, all four jobs green):

| step | what the checker saw | what it sent |
| --- | --- | --- |
| first run, page up | `UP demo-page 200 9ms` | nothing: the first look only remembers |
| page killed | `DOWN demo-page no answer 14ms` | the DOWN message |
| next run, still down | `DOWN demo-page no answer 10ms` | nothing |
| page back | `UP demo-page 200 9ms` | the BACK UP message, "after 3 seconds down" |

The fake Bot API in that job recorded exactly two calls, both
`POST /bot<token>/sendMessage`, form encoded:

```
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
```

Both transcripts are committed in `evidence/`, each with the run URL it came from.

## Why one message and not one every five minutes

A checker with no memory sends a message every time it looks, which is once per
run for as long as the site is down. People do not read forty identical messages;
they mute the channel, and then they miss the outage that mattered.

`uptime.py` writes what it saw to a small state file (`state.json`) and compares
the next answer with it:

| last run | this run | what happens |
| --- | --- | --- |
| nothing | up or down | remember it, say nothing |
| up | down | one DOWN message |
| down | down | nothing |
| down | up | one BACK UP message, with how long it was down |

The state file is written to a temporary name and renamed, so a crash halfway
through a write cannot leave half a state file behind.

## When Telegram says no

The failure that matters is the one where the site is down and the alert does not
arrive, and it is easy to build a monitor that hides it. The Bot API can answer
`200` with `{"ok": false}` in the body, and a 401 with a JSON description when the
token is wrong. `uptime.py` reads the body, not just the status code, and when an
alert cannot be delivered it:

1. exits 1, so whatever runs the check sees the failure;
2. leaves the old state in place, so the next run sends the message again instead
   of believing it already did;
3. keeps the original "first seen down" time, so the retry is not a new outage.

`evidence/2-when-telegram-says-no.md` has the run where the fake API answers 401:
the alert fails, the run exits 1, the state still says the site was up, and the
same alert goes out once when the API works again.

## Running it yourself

```console
$ python3 uptime.py --targets targets.json          # check once, print, remember
$ python3 uptime.py --targets targets.json --dry-run # print the alerts instead of sending
$ python3 -m unittest discover -s tests -v           # 40 tests
```

The three settings are environment variables:

```console
$ export TELEGRAM_BOT_TOKEN="123456:..."   # from @BotFather
$ export TELEGRAM_CHAT_ID="-100..."        # the chat the bot should write to
$ export TELEGRAM_API_BASE="https://api.telegram.org"  # only for tests
```

A cron entry every five minutes is enough, because the state file makes the
frequency safe:

```cron
*/5 * * * * cd /srv/uptime && set -a && . ./.env && set +a && python3 uptime.py --targets targets.json
```

`--fail-on-down` makes the exit code 1 whenever a target is down, which is what CI
wants and what a monitor does not.

## What this does not prove

- No real bot token was used anywhere. The evidence proves the message leaves the
  program, is addressed the way the Bot API requires, and that the answer is read.
  It does not prove Telegram accepted a message for a real chat; that needs a token
  and a chat id from the account the alerts should reach.
- The demonstration checks a local page and talks to a fake Bot API, both on the
  runner. It is a real HTTP request and a real state file, but not a real site.
- The state lives on one machine. Two checkers watching the same site will
  disagree, and moving the check to another machine starts from "nothing known",
  which is silent by design.
- There is no history, no dashboard and no retry backoff. It is one check per run
  and two messages per outage, which is the scope of this project.

## The files

```
uptime.py                 the check, the state, the message (standard library only)
targets.json              the sites, with the code each one should answer
tests/test_uptime.py      the check against a real http server on a free port
tests/test_state.py       the run that should say nothing, and the run that should speak
tests/test_telegram.py    what goes on the wire, and what a 200 with ok:false means
tests/test_scenario.py    up, down, one message, silence, recovery, in one test
tests/fake_telegram.py    a fake Bot API that records every call
scripts/scenario.sh       the whole story as separate processes, for the run summary
scripts/telegram-down.sh  the run where Telegram refuses the alert
fixtures/index.html       a page for the check to hit
evidence/                 the two runs, copied out of the run summaries
```

## CI

Four jobs on every push: `unit tests` (40 tests), `a real check on the runner`
(two real sites, `UP example 200 73ms` and `UP github-api 200 122ms` in run #14),
`one outage, one message` (the scenario above, written into the run summary) and
`when telegram says no` (the 401 run).
