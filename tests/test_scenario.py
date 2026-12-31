"""The whole story in one test: up, down, one message, silence, recovery.

A real page on a real port, a real state file, and the fake Telegram API on
another port counting what it received.
"""

import io
import json
import os
import sys
import tempfile
import threading
import unittest
from contextlib import redirect_stderr, redirect_stdout
from http.server import ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import uptime
from fake_telegram import start
from test_uptime import Handler

TOKEN = "123456:test-token"
CHAT = "-1001234567890"


class ScenarioTest(unittest.TestCase):
    def setUp(self):
        self.work = tempfile.mkdtemp()
        self.saved_env = {name: os.environ.get(name) for name in
                          ("TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID", "TELEGRAM_API_BASE")}
        self.addCleanup(self.restore_env)
        self.page_port = None
        self.page = None
        self.bot, self.recorder = start("ok")
        self.addCleanup(self.bot.server_close)
        self.addCleanup(self.bot.shutdown)
        self.state = os.path.join(self.work, "state.json")

    def restore_env(self):
        for name, value in self.saved_env.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value

    def start_page(self):
        self.page = ThreadingHTTPServer(("127.0.0.1", self.page_port or 0), Handler)
        self.page_port = self.page.server_address[1]
        threading.Thread(target=self.page.serve_forever, daemon=True).start()

    def stop_page(self):
        self.page.shutdown()
        self.page.server_close()

    def targets(self):
        path = os.path.join(self.work, "targets.json")
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(
                {"targets": [{"name": "demo", "url": f"http://127.0.0.1:{self.page_port}/ok"}]}, handle
            )
        return path

    def run_once(self):
        os.environ["TELEGRAM_BOT_TOKEN"] = TOKEN
        os.environ["TELEGRAM_CHAT_ID"] = CHAT
        os.environ["TELEGRAM_API_BASE"] = f"http://127.0.0.1:{self.bot.server_address[1]}"
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = uptime.main(["--targets", self.targets(), "--state", self.state, "--timeout", "3"])
        return code, out.getvalue(), err.getvalue()

    def test_one_message_down_and_one_message_up(self):
        self.start_page()
        code, out, _ = self.run_once()
        self.assertEqual(code, 0)
        self.assertIn("UP    demo", out)
        self.assertEqual(self.recorder.calls, [], "the first run should remember the site, not announce it")

        self.stop_page()
        code, out, _ = self.run_once()
        self.assertEqual(code, 0)
        self.assertIn("DOWN  demo", out)
        self.assertEqual(len(self.recorder.calls), 1)
        self.assertIn("DOWN demo", self.recorder.calls[0]["fields"]["text"])

        code, out, _ = self.run_once()
        self.assertEqual(len(self.recorder.calls), 1, "a site that is still down must not be announced again")

        self.start_page()
        code, out, _ = self.run_once()
        self.assertEqual(code, 0)
        self.assertEqual(len(self.recorder.calls), 2)
        self.assertIn("BACK UP demo", self.recorder.calls[1]["fields"]["text"])

    def test_a_failed_alert_is_tried_again_on_the_next_run(self):
        self.start_page()
        self.run_once()
        self.recorder.mode = "unauthorized"
        self.stop_page()
        code, out, err = self.run_once()
        self.assertEqual(code, 1)
        self.assertIn("alert not delivered", err)
        with open(self.state, encoding="utf-8") as handle:
            self.assertTrue(json.load(handle)["targets"]["demo"]["ok"])

        self.recorder.mode = "ok"
        code, out, err = self.run_once()
        self.assertEqual(len(self.recorder.calls), 2)
        self.assertIn("DOWN demo", self.recorder.calls[1]["fields"]["text"])

    def test_without_credentials_it_says_so_and_exits_three(self):
        self.start_page()
        self.run_once()
        self.stop_page()
        for name in ("TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID"):
            os.environ.pop(name, None)
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = uptime.main(["--targets", self.targets(), "--state", self.state, "--timeout", "3"])
        self.assertEqual(code, 3)
        self.assertIn("TELEGRAM_BOT_TOKEN", err.getvalue())


if __name__ == "__main__":
    unittest.main()
