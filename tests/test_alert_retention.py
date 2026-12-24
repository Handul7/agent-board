import tempfile
import time
import unittest
from pathlib import Path

import agent_hub
import bridge


class AlertRetentionTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.db = bridge.database(Path(self.directory.name))
        self.now = time.time()

    def tearDown(self):
        self.db.close()
        self.directory.cleanup()

    def seed(self, count, seen=0):
        self.db.executemany("INSERT INTO hub_alerts VALUES (?,?,?,?,?,?,?)", [
            (f"fixture-{i}", "Codex", "fixture", "complete", "Example", self.now - i, seen)
            for i in range(count)
        ])
        self.db.commit()

    def test_codex_hook_enforces_limit_without_openclaw_or_mark_read(self):
        self.seed(500)
        bridge.record(self.db, {"hook_event_name": "Stop", "session_id": "new-session",
                                "turn_id": "new-turn"})
        self.assertEqual(self.db.execute("SELECT count(*) FROM hub_alerts").fetchone()[0], 500)
        self.assertIsNotNone(self.db.execute("SELECT id FROM hub_alerts WHERE session=?",
                                             (bridge.identifier("new-session"),)).fetchone())

    def test_expiry_removes_old_read_alerts(self):
        for name, age, seen in [("old-read", 31, 1), ("old-unread", 31, 0),
                                ("recent-read", 1, 1), ("boundary", 30, 1)]:
            self.db.execute("INSERT INTO hub_alerts VALUES (?,?,?,?,?,?,?)",
                            (name, "Codex", "fixture", "complete", "Example",
                             self.now - age * 86400, seen))
        agent_hub.prune_alerts(self.db, self.now)
        self.assertEqual({row[0] for row in self.db.execute("SELECT id FROM hub_alerts")},
                         {"old-unread", "recent-read", "boundary"})

    def test_unread_alert_has_priority_over_newer_read_alerts(self):
        self.seed(500, seen=1)
        self.db.execute("INSERT INTO hub_alerts VALUES (?,?,?,?,?,?,?)",
                        ("unread", "Codex", "fixture", "attention", "Example",
                         self.now - 40 * 86400, 0))
        agent_hub.prune_alerts(self.db, self.now)
        self.assertEqual(self.db.execute("SELECT count(*) FROM hub_alerts").fetchone()[0], 500)
        self.assertEqual(self.db.execute("SELECT seen FROM hub_alerts WHERE id='unread'").fetchone(), (0,))

    def test_duplicate_event_does_not_replace_the_original(self):
        agent_hub.add_alert(self.db, "duplicate", "OpenClaw", "fixture", "complete", "First", self.now)
        agent_hub.add_alert(self.db, "duplicate", "OpenClaw", "fixture", "complete", "Second", self.now + 1)
        self.assertEqual(self.db.execute("SELECT title,time FROM hub_alerts").fetchall(),
                         [("First", self.now)])


if __name__ == "__main__":
    unittest.main()
