#!/usr/bin/env python3
"""Check a list of URLs and tell me on Telegram when something changes.

One file, standard library only. The request is the easy part; the rest of this
file is about when to speak. A site that is down is one message, not one every
five minutes, and a site that comes back is the second one. The small state file
is what makes that possible: it is the memory of what the last run saw.
"""

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone

DEFAULT_TIMEOUT = 10.0
DEFAULT_STATE = "state.json"
DEFAULT_API_BASE = "https://api.telegram.org"
STATE_VERSION = 1
USER_AGENT = "uptime-check/1.0 (+https://github.com/ahmed-default/uptime-check-telegram)"


# --- the check ---------------------------------------------------------------


def load_targets(path):
    """Read the target list, and say plainly what is wrong when it is wrong."""
    with open(path, encoding="utf-8") as handle:
        document = json.load(handle)
    targets = document.get("targets")
    if not isinstance(targets, list) or not targets:
        raise ValueError(f'{path}: expected a non-empty "targets" list')
    for target in targets:
        if "name" not in target or "url" not in target:
            raise ValueError(f"{path}: every target needs a name and a url, got {target!r}")
    return targets


def check(target, timeout=DEFAULT_TIMEOUT):
    """Request one url and return what happened. It never raises."""
    started = time.monotonic()
    status = None
    error = ""
    try:
        request = urllib.request.Request(target["url"], headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(request, timeout=timeout) as response:
            status = response.status
            response.read(256)
    except urllib.error.HTTPError as exc:
        # 404 and 500 are answers, not failures of the check itself.
        status = exc.code
    except Exception as exc:  # timeout, DNS, refused, TLS, bad redirect
        error = f"{type(exc).__name__}: {exc}"
    elapsed_ms = round((time.monotonic() - started) * 1000)
    expected = target.get("expect", 200)
    return {
        "name": target["name"],
        "url": target["url"],
        "ok": status == expected,
        "status": status,
        "expect": expected,
        "ms": elapsed_ms,
        "error": error,
    }


def check_all(targets, timeout=DEFAULT_TIMEOUT):
    return [check(target, timeout) for target in targets]


def describe(result):
    if result["ok"]:
        return f"UP    {result['name']}  {result['status']}  {result['ms']}ms"
    if result["status"] is None:
        return f"DOWN  {result['name']}  no answer  {result['ms']}ms  {result['error']}"
    return f"DOWN  {result['name']}  {result['status']} but expected {result['expect']}  {result['ms']}ms"


# --- the memory of the last run ----------------------------------------------


def utc_now():
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def load_state(path):
    """Read what the last run saw. A missing file is a first run, not an error."""
    try:
        with open(path, encoding="utf-8") as handle:
            document = json.load(handle)
    except FileNotFoundError:
        return {}
    except json.JSONDecodeError as exc:
        raise ValueError(f"{path} is not json: {exc}") from exc
    if document.get("version") != STATE_VERSION:
        raise ValueError(f"{path}: expected version {STATE_VERSION}, found {document.get('version')!r}")
    return document.get("targets", {})


def save_state(path, state):
    """Write the state so a crash halfway through cannot leave half a file."""
    document = {"version": STATE_VERSION, "targets": state}
    temporary = path + ".tmp"
    with open(temporary, "w", encoding="utf-8") as handle:
        json.dump(document, handle, indent=2, sort_keys=True)
        handle.write("\n")
    os.replace(temporary, path)


def next_state(previous, result, now):
    """The entry to store for this target after this run."""
    if previous is None:
        return {"ok": result["ok"], "since": now, "status": result["status"]}
    changed = bool(previous.get("ok")) != result["ok"]
    return {
        "ok": result["ok"],
        "since": now if changed else previous.get("since", now),
        "status": result["status"],
    }


def event_for(previous, result):
    """What this run has to say about one target: 'down', 'up', or nothing."""
    if previous is None:
        # The first time we look at a target we only remember it. A monitor that
        # shouts on its very first run teaches people to ignore it.
        return None
    if previous.get("ok") and not result["ok"]:
        return "down"
    if not previous.get("ok") and result["ok"]:
        return "up"
    return None


def seconds_between(start, end):
    try:
        first = datetime.fromisoformat(start)
        second = datetime.fromisoformat(end)
    except (TypeError, ValueError):
        return None
    return max(0, round((second - first).total_seconds()))


def human_duration(seconds):
    if seconds is None:
        return None
    if seconds < 60:
        return f"{seconds} second" + ("" if seconds == 1 else "s")
    if seconds < 3600:
        minutes = round(seconds / 60)
        return f"{minutes} minute" + ("" if minutes == 1 else "s")
    return f"{seconds / 3600:.1f} hours"


def alert_text(kind, result, previous, now):
    if kind == "down":
        if result["status"] is None:
            reason = f"no answer ({result['error']})"
        else:
            reason = f"answered {result['status']} but expected {result['expect']}"
        return "\n".join(
            [
                f"DOWN {result['name']}",
                result["url"],
                f"{reason} in {result['ms']}ms",
                f"first seen down {now}",
            ]
        )
    how_long_duration = human_duration(seconds_between(previous.get("since"), now)) if previous else None
    how_long = f"after {how_long_duration} down" if how_long_duration else "it is back"
    return "\n".join(
        [
            f"BACK UP {result['name']}",
            result["url"],
            f"answered {result['status']} in {result['ms']}ms, {how_long}",
        ]
    )


# --- the alert channel -------------------------------------------------------


class TelegramError(RuntimeError):
    """The alert did not reach Telegram. The one failure a monitor must not swallow."""


def send_telegram(text, token, chat_id, api_base=DEFAULT_API_BASE, timeout=10.0):
    """POST one message to the Bot API and return its answer, or raise."""
    url = f"{api_base}/bot{token}/sendMessage"
    body = urllib.parse.urlencode(
        {"chat_id": chat_id, "text": text, "disable_web_page_preview": "true"}
    ).encode()
    request = urllib.request.Request(
        url,
        data=body,
        method="POST",
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read()
    except urllib.error.HTTPError as exc:
        raw = exc.read()
        try:
            description = json.loads(raw).get("description", "")
        except ValueError:
            description = raw[:200].decode("utf-8", "replace")
        raise TelegramError(f"telegram answered {exc.code}: {description}") from exc
    except Exception as exc:
        raise TelegramError(f"could not reach telegram: {type(exc).__name__}: {exc}") from exc
    try:
        payload = json.loads(raw)
    except ValueError as exc:
        raise TelegramError(f"telegram answered something that is not json: {raw[:200]!r}") from exc
    if not payload.get("ok"):
        # The Bot API can answer 200 with ok=false. A monitor that reads only the
        # status code thinks the alert went out.
        raise TelegramError(f"telegram said no: {payload.get('description', 'no description')}")
    return payload


# --- the run -----------------------------------------------------------------


def main(argv=None):
    parser = argparse.ArgumentParser(description="check urls and alert on changes")
    parser.add_argument("--targets", default="targets.json", help="path to the target list")
    parser.add_argument("--state", default=DEFAULT_STATE, help="where the last run is remembered")
    parser.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT, help="seconds per request")
    parser.add_argument("--dry-run", action="store_true", help="print the alerts instead of sending them")
    parser.add_argument("--json", action="store_true", help="print the run as json")
    parser.add_argument(
        "--fail-on-down",
        action="store_true",
        help="exit 1 when a target is down (useful in CI, off by default)",
    )
    args = parser.parse_args(argv)

    try:
        targets = load_targets(args.targets)
        state = load_state(args.state)
    except (OSError, ValueError) as exc:
        print(f"cannot start: {exc}", file=sys.stderr)
        return 2

    token = os.environ.get("TELEGRAM_BOT_TOKEN", "")
    chat_id = os.environ.get("TELEGRAM_CHAT_ID", "")
    api_base = os.environ.get("TELEGRAM_API_BASE", DEFAULT_API_BASE)
    now = utc_now()

    results = check_all(targets, args.timeout)
    alerts = []
    delivered = 0
    failures = 0

    for result in results:
        previous = state.get(result["name"])
        kind = event_for(previous, result)
        entry = next_state(previous, result, now)
        if kind:
            text = alert_text(kind, result, previous, now)
            if args.dry_run:
                alerts.append({"kind": kind, "name": result["name"], "text": text, "sent": False})
            elif not (token and chat_id):
                print(
                    "there is an alert to send but TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID are not set",
                    file=sys.stderr,
                )
                print(text, file=sys.stderr)
                return 3
            else:
                try:
                    send_telegram(text, token, chat_id, api_base)
                    delivered += 1
                    alerts.append({"kind": kind, "name": result["name"], "text": text, "sent": True})
                except TelegramError as exc:
                    failures += 1
                    alerts.append({"kind": kind, "name": result["name"], "text": text, "sent": False})
                    print(f"alert not delivered for {result['name']}: {exc}", file=sys.stderr)
                    # Keep what the last run knew, so the next run tries again
                    # instead of believing it already said this.
                    entry = previous if previous is not None else entry
        state[result["name"]] = entry

    try:
        save_state(args.state, state)
    except OSError as exc:
        print(f"cannot write the state file: {exc}", file=sys.stderr)
        return 2

    if args.json:
        print(
            json.dumps(
                {"results": results, "alerts": alerts, "delivered": delivered, "failures": failures},
                indent=2,
            )
        )
    else:
        for result in results:
            print(describe(result))
        for alert in alerts:
            if args.dry_run:
                print(f"--- would send ---\n{alert['text']}")
            elif alert["sent"]:
                print(f"--- sent to telegram ---\n{alert['text']}")

    if failures:
        return 1
    if args.fail_on_down and not all(result["ok"] for result in results):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
