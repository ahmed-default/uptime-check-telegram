#!/usr/bin/env python3
"""Check a list of URLs and print what each one answered.

One file and no dependencies: urllib makes the request, json reads the target
list. The request is the easy part. What you do with the answer is the subject
of the rest of this repository.
"""

import argparse
import json
import sys
import time
import urllib.error
import urllib.request

DEFAULT_TIMEOUT = 10.0
USER_AGENT = "uptime-check/1.0 (+https://github.com/ahmed-default/uptime-check-telegram)"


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


def main(argv=None):
    parser = argparse.ArgumentParser(description="check a list of urls once")
    parser.add_argument("--targets", default="targets.json", help="path to the target list")
    parser.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT, help="seconds per request")
    parser.add_argument("--json", action="store_true", help="print the results as json")
    parser.add_argument(
        "--fail-on-down",
        action="store_true",
        help="exit 1 when a target is down (useful in CI, off by default)",
    )
    args = parser.parse_args(argv)

    try:
        targets = load_targets(args.targets)
    except (OSError, ValueError) as exc:
        print(f"cannot read targets: {exc}", file=sys.stderr)
        return 2

    results = check_all(targets, args.timeout)
    if args.json:
        print(json.dumps(results, indent=2))
    else:
        for result in results:
            print(describe(result))

    if args.fail_on_down and not all(result["ok"] for result in results):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
