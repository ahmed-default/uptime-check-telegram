"""The part that decides whether this run should say anything."""

import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import uptime

NOW = "2026-12-31T12:00:00+00:00"
LATER = "2026-12-31T12:12:00+00:00"


def result(ok, status=200):
    return {"name": "site", "url": "http://site/", "ok": ok, "status": status, "expect": 200, "ms": 40, "error": ""}


class EventTest(unittest.TestCase):
    def test_first_look_says_nothing(self):
        self.assertIsNone(uptime.event_for(None, result(True)))
        self.assertIsNone(uptime.event_for(None, result(False, 500)))

    def test_up_to_down_is_down(self):
        self.assertEqual(uptime.event_for({"ok": True}, result(False, 500)), "down")

    def test_down_again_says_nothing(self):
        self.assertIsNone(uptime.event_for({"ok": False}, result(False, 500)))

    def test_down_to_up_is_up(self):
        self.assertEqual(uptime.event_for({"ok": False}, result(True)), "up")

    def test_up_again_says_nothing(self):
        self.assertIsNone(uptime.event_for({"ok": True}, result(True)))


class NextStateTest(unittest.TestCase):
    def test_since_is_kept_while_nothing_changes(self):
        previous = {"ok": True, "since": NOW, "status": 200}
        self.assertEqual(uptime.next_state(previous, result(True), LATER)["since"], NOW)

    def test_since_moves_when_the_answer_changes(self):
        previous = {"ok": True, "since": NOW, "status": 200}
        entry = uptime.next_state(previous, result(False, 500), LATER)
        self.assertEqual(entry["since"], LATER)
        self.assertFalse(entry["ok"])
        self.assertEqual(entry["status"], 500)

    def test_first_entry(self):
        self.assertEqual(uptime.next_state(None, result(True), NOW), {"ok": True, "since": NOW, "status": 200})


class TextTest(unittest.TestCase):
    def test_down_message_says_what_happened(self):
        text = uptime.alert_text("down", result(False, 502), {"ok": True}, NOW)
        self.assertIn("DOWN site", text)
        self.assertIn("http://site/", text)
        self.assertIn("502", text)

    def test_down_without_an_answer_says_so(self):
        broken = result(False)
        broken["status"] = None
        broken["error"] = "URLError: refused"
        self.assertIn("no answer", uptime.alert_text("down", broken, {"ok": True}, NOW))

    def test_recovery_message_counts_the_minutes(self):
        text = uptime.alert_text("up", result(True), {"ok": False, "since": NOW}, LATER)
        self.assertIn("BACK UP site", text)
        self.assertIn("12 minutes", text)

    def test_a_short_outage_is_counted_in_seconds(self):
        text = uptime.alert_text("up", result(True), {"ok": False, "since": NOW}, "2026-12-31T12:00:09+00:00")
        self.assertIn("9 seconds", text)

    def test_recovery_without_a_start_time_still_reads(self):
        self.assertIn("it is back", uptime.alert_text("up", result(True), {}, LATER))


class StateFileTest(unittest.TestCase):
    def setUp(self):
        handle = tempfile.NamedTemporaryFile(suffix=".json", delete=False)
        handle.close()
        self.path = handle.name
        self.addCleanup(os.unlink, self.path)

    def test_missing_file_is_a_first_run(self):
        missing = os.path.join(tempfile.mkdtemp(), "nothing-here.json")
        self.assertEqual(uptime.load_state(missing), {})

    def test_round_trip(self):
        state = {"site": {"ok": True, "since": NOW, "status": 200}}
        uptime.save_state(self.path, state)
        self.assertEqual(uptime.load_state(self.path), state)

    def test_saved_file_is_readable_json_with_a_version(self):
        uptime.save_state(self.path, {})
        with open(self.path, encoding="utf-8") as handle:
            document = json.load(handle)
        self.assertEqual(document["version"], uptime.STATE_VERSION)

    def test_no_temporary_file_is_left_behind(self):
        uptime.save_state(self.path, {})
        self.assertFalse(os.path.exists(self.path + ".tmp"))

    def test_broken_file_is_an_error_not_an_empty_state(self):
        with open(self.path, "w", encoding="utf-8") as handle:
            handle.write("not json")
        with self.assertRaises(ValueError):
            uptime.load_state(self.path)

    def test_a_state_from_another_version_is_an_error(self):
        with open(self.path, "w", encoding="utf-8") as handle:
            json.dump({"version": 99, "targets": {}}, handle)
        with self.assertRaises(ValueError):
            uptime.load_state(self.path)


if __name__ == "__main__":
    unittest.main()
