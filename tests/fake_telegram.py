"""A stand-in for the Telegram Bot API that records what it was asked to send.

Used two ways: imported by the tests (start() returns a running server and a
recorder), and run as a script by scripts/scenario.sh so the demonstration talks
to it over a real socket from a separate process.
"""

import argparse
import json
import sys
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class Recorder:
    def __init__(self, mode="ok", path=None):
        self.mode = mode
        self.path = path
        self.calls = []

    def record(self, path, content_type, fields):
        self.calls.append({"path": path, "content_type": content_type, "fields": fields})
        if self.path:
            # Written after every call, so another process can read it while this
            # one is still running.
            with open(self.path, "w", encoding="utf-8") as handle:
                json.dump(self.calls, handle, indent=2)


class Handler(BaseHTTPRequestHandler):
    recorder = None

    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0"))
        body = self.rfile.read(length).decode("utf-8")
        fields = dict(urllib.parse.parse_qsl(body))
        self.recorder.record(self.path, self.headers.get("Content-Type", ""), fields)

        if self.recorder.mode == "unauthorized":
            self.reply(401, {"ok": False, "error_code": 401, "description": "Unauthorized"})
        elif self.recorder.mode == "ok-false":
            self.reply(200, {"ok": False, "error_code": 400, "description": "Bad Request: chat not found"})
        else:
            self.reply(200, {"ok": True, "result": {"message_id": len(self.recorder.calls)}})

    def reply(self, status, payload):
        body = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


def start(mode="ok", port=0):
    """Start a recording fake on a free port. Returns (server, recorder)."""
    recorder = Recorder(mode)
    handler = type("BoundHandler", (Handler,), {"recorder": recorder})
    server = ThreadingHTTPServer(("127.0.0.1", port), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, recorder


def main(argv=None):
    parser = argparse.ArgumentParser(description="a fake telegram bot api that records calls")
    parser.add_argument("--port", type=int, default=8098)
    parser.add_argument("--record", required=True, help="file to write the recorded calls to")
    parser.add_argument("--mode", default="ok", choices=["ok", "unauthorized", "ok-false"])
    args = parser.parse_args(argv)

    recorder = Recorder(args.mode, args.record)
    handler = type("BoundHandler", (Handler,), {"recorder": recorder})
    server = ThreadingHTTPServer(("127.0.0.1", args.port), handler)
    with open(args.record, "w", encoding="utf-8") as handle:
        json.dump([], handle)
    try:
        print(f"fake telegram api on http://127.0.0.1:{args.port} ({args.mode})", flush=True)
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
