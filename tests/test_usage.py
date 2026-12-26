import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import agent_hub
import button_mapping
import touch_mapping
import agent_sources
import remote
import usage
import weather

NOW = 1_798_270_800
PLACE = {"city": "Berlin, Germany", "latitude": 52.5, "longitude": 13.4, "unit": "C"}


def codex_line(used, resets, limit="codex", at="2026-12-26T07:00:00.000Z"):
    return json.dumps({"timestamp": at, "type": "event_msg", "payload": {"type": "token_count", "rate_limits": {
        "limit_id": limit, "primary": {"used_percent": used, "window_minutes": 300, "resets_at": resets},
        "secondary": {"used_percent": 15.0, "window_minutes": 10080, "resets_at": NOW + 86400}}}})


class UsageTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)

    def test_codex_uses_the_last_account_limits(self):
        folder = self.root / "sessions" / "2026" / "12" / "26"
        folder.mkdir(parents=True)
        (folder / "a.jsonl").write_text("\n".join([
            codex_line(5, NOW), codex_line(40, NOW + 60), codex_line(99, NOW, "codex_other"),
            '{"payload":{"rate_limits":null}}', '{"rate_limits" broken']))
        found = usage.read_codex(self.root)
        self.assertEqual([item["left"] for item in found["windows"]], [60, 85])
        self.assertEqual(found["windows"][0]["resets"], NOW + 60)
        self.assertIsNone(usage.read_codex(self.root / "missing"))

    def test_a_passed_reset_is_full_and_old_numbers_disappear(self):
        saved = {"GPT": {"time": NOW, "windows": [usage.window(300, 3, NOW + 60), usage.window(10080, 40, NOW + 9000)]},
                 "Claude": {"time": NOW - usage.KEEP_SECONDS - 1, "windows": [usage.window(300, 3, 0)]},
                 "Gemini": {"time": "broken", "windows": []}}
        self.assertEqual(usage.encode(usage.current(saved, NOW)), f"=Claude,-,0,-;Gemini,-,0,-;GPT,3,{NOW + 60},5h\n".encode())
        self.assertEqual(usage.encode(usage.current(saved, NOW + 60)), f"=Claude,-,0,-;Gemini,-,0,-;GPT,40,{NOW + 9000},Week\n".encode())
        self.assertEqual(usage.encode(usage.current({}, NOW)), b"=\n")

    def test_claude_status_line_limits(self):
        limits = {"five_hour": {"used_percentage": 23.5, "resets_at": NOW}, "seven_day": {"used_percentage": 41}}
        usage.record_claude(self.root, {"rate_limits": limits}, NOW)
        usage.record_claude(self.root, {"model": {}}, NOW + 500)
        saved = agent_hub.read_json(self.root / usage.CLAUDE_FILE)
        self.assertEqual(saved["time"], NOW)
        self.assertEqual([item["left"] for item in saved["windows"]], [76.5, 59])

    def test_antigravity_reports_its_gemini_limits(self):
        bucket = lambda window, left: {"window": window, "remaining_fraction": left, "reset_time": "2026-12-31T15:19:48Z"}
        answer = {"command": {"data": {"groups": [{"name": "Claude and GPT models", "buckets": [bucket("weekly", .1), bucket("5h", 0)]},
                                                  {"name": "Gemini Models", "buckets": [bucket("weekly", .4), bucket("5h", 1)]}]}}}
        windows = usage.antigravity_windows(answer)
        self.assertEqual([(item["minutes"], item["left"]) for item in windows], [(300, 100), (10080, 40)])
        self.assertEqual(windows[1]["resets"], 1798730388)

    def test_antigravity_is_asked_only_after_new_activity(self):
        collector = usage.Collector(self.root, self.root, lambda: True)
        with mock.patch.object(usage, "find_cli", return_value="agy"), \
                mock.patch.object(usage, "read_antigravity", return_value={"time": NOW, "windows": [1]}) as read, \
                mock.patch.object(usage, "antigravity_activity", return_value=NOW - 5):
            self.assertTrue(collector.antigravity(None, NOW))
            self.assertIsNone(collector.antigravity(None, NOW + 60))
            self.assertIsNone(collector.antigravity({"time": NOW}, NOW + 5000))
            self.assertTrue(collector.antigravity({"time": NOW - 10}, NOW + 5000))
            collector.antigravity_connected = lambda: False
            self.assertIsNone(collector.antigravity(None, NOW + 90000))
        self.assertEqual(read.call_count, 2)

    def test_claude_answers_its_limits_without_a_terminal(self):
        text = ("You are using your subscription\n\nCurrent session: 5% used · 2h 46m of 5h · resets Dec 27 at 12:30am (Asia/Seoul)\n"
                "Current week (all models): 7.5% used · day 1 of 7 · resets Jan 2, 2027 at 5pm (Asia/Seoul)\n"
                "Current week (Fable): 40% used · resets Jan 2, 2027 at 5pm (Asia/Seoul)\n\n  88%  Review sessions")
        now = 1798290000  # Dec 26, 2026 22:00 in Seoul.
        self.assertEqual(usage.claude_answer(text, now), [usage.window(300, 95, 1798299000), usage.window(10080, 92.5, 1798876800)])
        self.assertEqual(usage.claude_reset("12:30am", "Asia/Seoul", now), 1798299000)
        self.assertEqual(usage.claude_reset("Jan 2 at 5pm", "Asia/Seoul", now), 1798876800)
        self.assertEqual(usage.claude_reset("soon", "Asia/Seoul", now), 0)
        self.assertEqual(usage.claude_answer("Not signed in", now), [])
        self.assertEqual(usage.claude_answer("Current session: 0% used", now), [usage.window(300, 100, 0)])

    def test_claude_is_asked_only_after_new_activity(self):
        seen = NOW - 5
        collector = usage.Collector(self.root, self.root, lambda: False, lambda: seen)
        with mock.patch.object(usage, "find_cli", return_value="claude"), \
                mock.patch.object(usage, "read_claude", side_effect=lambda cli, now: {"time": now, "windows": [1]}) as read:
            self.assertEqual(collector.claude(None, NOW)["time"], NOW)
            self.assertIsNone(collector.claude({"time": NOW}, NOW + 5000))
            seen = NOW + 5010
            self.assertEqual(collector.claude({"time": NOW}, NOW + 5020)["time"], NOW + 5020)
            seen = NOW + 5030
            self.assertIsNone(collector.claude({"time": NOW + 5020}, NOW + 5040))
            # A terminal has just said it, so there is nothing to ask.
            (self.root / usage.CLAUDE_FILE).write_text(json.dumps({"time": seen + 1, "windows": [2]}))
            self.assertEqual(collector.claude({"time": NOW + 5020}, NOW + 9000)["windows"], [2])
            self.assertEqual(read.call_count, 2)
            read.side_effect = OSError
            seen = NOW + 9000
            self.assertEqual(collector.claude({"time": NOW + 5020}, NOW + 9010)["windows"], [2])

    def test_older_firmware_receives_an_action_it_knows(self):
        touch = dict(touch_mapping.DEFAULT, up="alerts")
        self.assertEqual(touch_mapping.encode(touch, 5), b"$05:871221,4\n")
        self.assertEqual(touch_mapping.encode(touch, 4), b"$055871221,4\n")
        self.assertNotIn(b":", touch_mapping.encode(touch, 1))
        with self.assertRaises(ValueError):
            touch_mapping.validate(dict(touch, up="rotate"))
        buttons = dict(button_mapping.DEFAULT, bootLong="usage")
        self.assertEqual(button_mapping.encode(button_mapping.for_device(buttons, True, 4)), b"%132:9\n")
        self.assertEqual(button_mapping.encode(button_mapping.for_device(buttons, True, 3)), b"%13259\n")

    def test_a_failed_source_keeps_its_last_numbers(self):
        old = {"GPT": {"time": NOW, "windows": [usage.window(300, 50, 0)]}}
        (self.root / usage.FILE).write_text(json.dumps(old))
        with mock.patch.object(usage, "read_codex", side_effect=OSError):
            usage.Collector(self.root, self.root, lambda: False).collect(NOW)
        self.assertEqual(agent_hub.read_json(self.root / usage.FILE), old)

    def test_status_line_is_added_once_and_never_replaces_another(self):
        source = agent_sources.ClaudeCode(self.root / "settings.json")
        config = {}
        source.configure(config, "/usr/bin/python3 /x/agent_reports.py --state-dir /s claude")
        source.configure(config, "/usr/bin/python3 /x/agent_reports.py --state-dir /s claude")
        self.assertTrue(config["statusLine"]["command"].endswith(" claude-usage"))
        self.assertEqual(len(config["hooks"]["Stop"]), 1)
        source.configure(config, None)
        self.assertEqual(config, {})
        own = {"statusLine": {"type": "command", "command": "~/mine.sh"}}
        source.configure(own, "/usr/bin/python3 /x/agent_reports.py --state-dir /s claude")
        source.configure(own, None)
        self.assertEqual(own, {"statusLine": {"type": "command", "command": "~/mine.sh"}})

    def test_demo_shows_sample_tasks_and_only_two_connections(self):
        hub = remote.State(self.root, self.root / "codex", True).status()["hub"]
        self.assertEqual({task["state"] for task in hub["tasks"]}, {"attention", "working", "complete"})
        self.assertEqual({name for name, source in hub["sources"].items() if source["state"] == "connected"},
                         {"Codex", "OpenClaw"})

    def test_only_boards_that_know_the_frame_receive_it(self):
        state = remote.State(self.root, self.root / "codex", False)
        state.cards = mock.Mock(return_value=([], {}, [], 0, {"working": 0, "ready": 0, "attention": 0,
                                                              "complete": 0, "alerts": []}))
        (self.root / usage.FILE).write_text(json.dumps(
            {"GPT": {"time": remote.time.time(), "windows": [usage.window(300, 50, 0)]}}))
        old, packet = state.packet("square", 0, 3, 4, 4, True, 2)
        self.assertNotIn(b"\n=", packet)
        new, packet = state.packet("square", 0, 3, 4, 4, True, 2, 1)
        self.assertTrue(packet.endswith(b"\n=Claude,-,0,-;Gemini,-,0,-;GPT,50,0,5h\n"))
        self.assertNotEqual(old, new)
        (self.root / weather.SETTING).write_text(json.dumps(PLACE))
        (self.root / weather.READING).write_text(json.dumps({"time": remote.time.time(), "text": "-3C"}))
        self.assertTrue(state.packet("square", 0, 4, 4, 5, True, 2, 2)[1].endswith(b";GPT,50,0,5h\n_-3C\n"))

    def test_weather_is_off_until_a_city_is_chosen(self):
        reader = weather.Reader(self.root)
        with mock.patch.object(weather, "fetch") as fetch:
            reader.update(NOW)
            fetch.assert_not_called()
            fetch.return_value = {"results": [
                {"name": "Berlin", "feature_code": "PPL", "country_code": "US", "population": 9367, "latitude": 1, "longitude": 1},
                {"name": "Berlin", "feature_code": "MT", "population": 10 ** 8, "latitude": 2, "longitude": 2},
                {"name": "Berlin", "feature_code": "PPLC", "country_code": "DE", "country": "Germany",
                 "population": 3426354, "latitude": 52.52437, "longitude": 13.41053}]}
            place = weather.find("Berlin")
            self.assertEqual(place, PLACE)
            weather.save(self.root, place)
            fetch.return_value = {"current": {"temperature_2m": -2.6}}
            reader.update(NOW)
            self.assertEqual(weather.current(self.root, NOW + 60), "-3C")
            calls = fetch.call_count
            reader.update(NOW + 60)
            self.assertEqual(fetch.call_count, calls)
            self.assertEqual(weather.current(self.root, NOW + weather.KEEP_SECONDS + 1), "")
            fetch.side_effect = OSError
            with self.assertRaises(OSError):
                reader.update(NOW + weather.READ_SECONDS)
            reader.update(NOW + weather.READ_SECONDS + 60)  # Waits before it asks again.
            weather.save(self.root, None)
            self.assertEqual(weather.current(self.root, NOW + 60), "")


if __name__ == "__main__":
    unittest.main()
