# Run 2: the site is down and Telegram refuses the alert

- workflow run: https://github.com/ahmed-default/uptime-check-telegram/actions/runs/53013303993
- commit: e0b30d3
- job: `when telegram says no`, ubuntu-latest, 9s
- script: `scripts/telegram-down.sh`

Copied from the run summary:

```
1. the first run only remembers the site
2. the site is down and telegram answers 401: the run must exit 1
alert not delivered for demo-page: telegram answered 401: Unauthorized
DOWN  demo-page  no answer  5ms  URLError: <urlopen error [Errno 111] Connection refused>
exit code: 1

3. the state still says the site was up, so the next run tries again
{
  "targets": {
    "demo-page": {
      "ok": true,
      "since": "2026-12-31T18:02:17+00:00",
      "status": 200
    }
  },
  "version": 1
}

4. telegram works again: the same alert goes out, once
DOWN  demo-page  no answer  5ms  URLError: <urlopen error [Errno 111] Connection refused>
--- sent to telegram ---
DOWN demo-page
http://127.0.0.1:8097/
no answer (URLError: <urlopen error [Errno 111] Connection refused>) in 5ms
first seen down 2026-12-31T18:02:17+00:00

messages the fake api received in this step: 1

one outage, one message, and a run that refused to pretend the alert went out.
```

The fake Bot API answers 401 with `{"ok": false, "description": "Unauthorized"}`,
which is what the real API does with a wrong token. Three things happen, and each
one is the difference between a monitor and a script that looks like one:

1. the run exits 1, so whatever runs the check (cron, Actions, a systemd timer)
   sees the failure;
2. the state file still says the site was up, so the next run does not believe it
   already spoke and sends the message again;
3. when Telegram works again the alert goes out once, with the original time the
   site was first seen down, not the time of the retry.
