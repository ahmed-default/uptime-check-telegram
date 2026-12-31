"""Tests for the check itself: a real http server, on a port the OS picks."""

import json
import os
import socket
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import uptime


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/ok":
            self.answer(200, b"ok")
        elif self.path == "/bad":
            self.answer(500, b"no")
        elif self.path == "/missing":
            self.answer(404, b"?")
        elif self.path == "/redirect":
            self.send_response(302)
            self.send_header("Location", "/ok")
            self.send_header("Content-Length", "0")
            self.end_headers()
        else:
            self.answer(404, b"?")

    def answer(self, status, body):
        self.send_response(status)
        self.send_header("Content-Type", "text/plain")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


class CheckTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        cls.base = f"http://127.0.0.1:{cls.server.server_address[1]}"
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def test_ok(self):
        result = uptime.check({"name": "ok", "url": self.base + "/ok"})
        self.assertTrue(result["ok"])
        self.assertEqual(result["status"], 200)
        self.assertEqual(result["error"], "")
        self.assertIsInstance(result["ms"], int)

    def test_server_error_is_down(self):
        result = uptime.check({"name": "bad", "url": self.base + "/bad"})
        self.assertFalse(result["ok"])
        self.assertEqual(result["status"], 500)

    def test_not_found_is_down(self):
        result = uptime.check({"name": "missing", "url": self.base + "/missing"})
        self.assertFalse(result["ok"])
        self.assertEqual(result["status"], 404)

    def test_a_target_can_expect_another_code(self):
        result = uptime.check({"name": "missing", "url": self.base + "/missing", "expect": 404})
        self.assertTrue(result["ok"])

    def test_redirect_is_followed(self):
        result = uptime.check({"name": "redirect", "url": self.base + "/redirect"})
        self.assertTrue(result["ok"])
        self.assertEqual(result["status"], 200)

    def test_no_answer_is_down_with_an_error(self):
        port = free_port()
        result = uptime.check({"name": "closed", "url": f"http://127.0.0.1:{port}/"}, timeout=2)
        self.assertFalse(result["ok"])
        self.assertIsNone(result["status"])
        self.assertTrue(result["error"])

    def test_describe_says_up_and_down(self):
        self.assertTrue(uptime.describe({"name": "a", "ok": True, "status": 200, "ms": 5}).startswith("UP"))
        down = uptime.describe({"name": "a", "ok": False, "status": None, "ms": 5, "error": "refused"})
        self.assertTrue(down.startswith("DOWN"))
        self.assertIn("refused", down)


class TargetsTest(unittest.TestCase):
    def write(self, document):
        handle = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8")
        json.dump(document, handle)
        handle.close()
        self.addCleanup(os.unlink, handle.name)
        return handle.name

    def test_loads_a_target(self):
        path = self.write({"targets": [{"name": "a", "url": "http://a/"}]})
        self.assertEqual(uptime.load_targets(path)[0]["url"], "http://a/")

    def test_empty_list_is_an_error(self):
        path = self.write({"targets": []})
        with self.assertRaises(ValueError):
            uptime.load_targets(path)

    def test_target_without_url_is_an_error(self):
        path = self.write({"targets": [{"name": "a"}]})
        with self.assertRaises(ValueError):
            uptime.load_targets(path)


class MainTest(unittest.TestCase):
    def setUp(self):
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.base = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def targets_file(self, path):
        handle = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8")
        json.dump({"targets": [{"name": "t", "url": self.base + path}]}, handle)
        handle.close()
        self.addCleanup(os.unlink, handle.name)
        return handle.name

    def state_file(self):
        handle = tempfile.NamedTemporaryFile(suffix=".json", delete=False)
        handle.close()
        os.unlink(handle.name)
        self.addCleanup(lambda: os.path.exists(handle.name) and os.unlink(handle.name))
        return handle.name

    def test_exit_zero_when_up(self):
        args = ["--targets", self.targets_file("/ok"), "--state", self.state_file()]
        self.assertEqual(uptime.main(args), 0)

    def test_fail_on_down_exits_one(self):
        args = ["--targets", self.targets_file("/bad"), "--state", self.state_file(), "--fail-on-down"]
        self.assertEqual(uptime.main(args), 1)

    def test_down_without_the_flag_still_exits_zero(self):
        args = ["--targets", self.targets_file("/bad"), "--state", self.state_file()]
        self.assertEqual(uptime.main(args), 0)

    def test_broken_targets_file_exits_two(self):
        handle = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8")
        handle.write("not json")
        handle.close()
        self.addCleanup(os.unlink, handle.name)
        self.assertEqual(uptime.main(["--targets", handle.name, "--state", self.state_file()]), 2)


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


if __name__ == "__main__":
    unittest.main()
