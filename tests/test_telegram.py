"""What the monitor actually puts on the wire, and what it does when Telegram says no."""

import os
import socket
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import uptime
from fake_telegram import start

TOKEN = "123456:test-token"
CHAT = "-1001234567890"


class SendTest(unittest.TestCase):
    def fake(self, mode="ok"):
        server, recorder = start(mode)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return f"http://127.0.0.1:{server.server_address[1]}", recorder

    def test_the_message_goes_to_the_bot_endpoint_as_a_form_post(self):
        base, recorder = self.fake()
        uptime.send_telegram("DOWN site", TOKEN, CHAT, base)
        self.assertEqual(len(recorder.calls), 1)
        call = recorder.calls[0]
        self.assertEqual(call["path"], f"/bot{TOKEN}/sendMessage")
        self.assertIn("application/x-www-form-urlencoded", call["content_type"])
        self.assertEqual(call["fields"]["chat_id"], CHAT)
        self.assertEqual(call["fields"]["text"], "DOWN site")

    def test_a_200_with_ok_false_is_a_failure(self):
        base, recorder = self.fake("ok-false")
        with self.assertRaises(uptime.TelegramError) as caught:
            uptime.send_telegram("DOWN site", TOKEN, CHAT, base)
        self.assertIn("chat not found", str(caught.exception))

    def test_a_401_is_a_failure_with_the_description(self):
        base, recorder = self.fake("unauthorized")
        with self.assertRaises(uptime.TelegramError) as caught:
            uptime.send_telegram("DOWN site", TOKEN, CHAT, base)
        self.assertIn("401", str(caught.exception))
        self.assertIn("Unauthorized", str(caught.exception))

    def test_a_dead_endpoint_is_a_failure_not_a_crash(self):
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        with self.assertRaises(uptime.TelegramError) as caught:
            uptime.send_telegram("DOWN site", TOKEN, CHAT, f"http://127.0.0.1:{port}", timeout=2)
        self.assertIn("could not reach telegram", str(caught.exception))


if __name__ == "__main__":
    unittest.main()
