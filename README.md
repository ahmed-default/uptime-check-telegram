# uptime-check-telegram

A small uptime check that tells me on Telegram when a site goes down, and when it
comes back.

The interesting part is not the request. `curl` already does the request. The part
worth writing down is what a monitor does with the answer: when it should speak,
when it should stay quiet, and what it does when its own alert channel is broken.

## What is here now

`uptime.py` checks a list of URLs from `targets.json` and prints one line per
target: the status code it got, how long it took, and whether that is what the
target expected.

```console
$ python3 uptime.py --targets targets.json
UP    example  200  126ms
UP    github-api  200  89ms
```

A target can expect a code other than 200, which is how you watch something like a
`/healthz` that answers 204:

```json
{ "name": "api-health", "url": "https://api.example.com/healthz", "expect": 204 }
```

`--json` prints the same results as data. `--fail-on-down` makes the exit code 1
when a target is down; without it the exit code only says whether the check itself
could run, which is what a cron job wants.

## Running it

```console
$ python3 uptime.py --targets targets.json
$ python3 -m unittest discover -s tests -v
```

No dependencies: urllib, json and unittest from the standard library. The tests
start a real HTTP server on a port the OS picks, so a 500, a 404, a redirect and a
closed port are all real answers rather than mocks.

## CI

`.github/workflows/uptime.yml` runs the tests, then checks two real sites from the
runner and copies the output into the run summary.

## What this does not do yet

It checks once and prints. It does not remember anything between runs, and it does
not send anything anywhere. That is the next session.
