import sqlite3
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import bridge


class CodexStateTests(unittest.TestCase):
    """bridge.record turns Codex hook events into board states."""

    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.db = bridge.database(Path(self.directory.name))

    def tearDown(self):
        self.db.close()
        self.directory.cleanup()

    def send(self, event, session="chat", turn="turn-1", tool=None, tool_use="use-1"):
        payload = {"hook_event_name": event, "session_id": session, "turn_id": turn}
        if tool:
            payload.update(tool_name=tool, tool_use_id=tool_use)
        bridge.record(self.db, payload)

    def state(self, session="chat"):
        row = self.db.execute("SELECT state FROM states WHERE session=?",
                              (bridge.identifier(session),)).fetchone()
        return row[0] if row else None

    def alerts(self, kind):
        return self.db.execute("SELECT count(*) FROM hub_alerts WHERE kind=?", (kind,)).fetchone()[0]

    def test_turn_lifecycle(self):
        self.send("UserPromptSubmit")
        self.assertEqual(self.state(), bridge.WORKING)
        self.send("PreToolUse", tool="shell")
        self.assertEqual(self.state(), bridge.WORKING)
        self.send("PermissionRequest", tool="shell")
        self.assertEqual(self.state(), bridge.ATTENTION)
        self.send("PostToolUse", tool="shell")
        self.assertEqual(self.state(), bridge.WORKING)
        self.send("Stop")
        self.assertEqual(self.state(), bridge.COMPLETE)
        self.assertEqual((self.alerts("attention"), self.alerts("complete")), (1, 1))

    def test_attention_waits_for_the_approved_tool(self):
        self.send("UserPromptSubmit")
        self.send("PermissionRequest", tool="shell")
        self.send("PreToolUse", tool="browser")
        self.send("PostToolUse", tool="browser")
        self.assertEqual(self.state(), bridge.ATTENTION)
        self.send("PostToolUse", tool="shell")
        self.assertEqual(self.state(), bridge.WORKING)

    def test_attention_keeps_its_original_wait_time(self):
        self.send("UserPromptSubmit")
        self.send("PermissionRequest", tool="shell")
        first = self.db.execute("SELECT updated FROM states").fetchone()[0]
        with mock.patch("time.time", return_value=first + 30):
            self.send("PermissionRequest", tool="shell", tool_use="use-2")
        self.assertEqual(self.db.execute("SELECT updated FROM states").fetchone()[0], first)
        self.assertEqual(self.alerts("attention"), 2)  # A new request ID is a new alert.

    def test_late_events_from_an_older_turn_are_ignored(self):
        self.send("UserPromptSubmit", turn="turn-1")
        self.send("UserPromptSubmit", turn="turn-2")
        self.send("Stop", turn="turn-1")
        self.assertEqual(self.state(), bridge.WORKING)
        self.send("Stop", turn="turn-2")
        self.assertEqual(self.state(), bridge.COMPLETE)

    def test_completion_survives_session_end_but_interrupt_clears(self):
        self.send("UserPromptSubmit")
        self.send("Stop")
        self.send("SessionEnd")
        self.assertEqual(self.state(), bridge.COMPLETE)
        self.send("UserPromptSubmit", session="other")
        self.send("Interrupt", session="other")
        self.assertIsNone(self.state("other"))

    def test_tool_events_after_completion_do_not_reopen_the_turn(self):
        self.send("UserPromptSubmit")
        self.send("Stop")
        self.send("PostToolUse", tool="shell")
        self.assertEqual(self.state(), bridge.COMPLETE)

    def test_repeated_stop_logs_one_completion(self):
        self.send("UserPromptSubmit")
        self.send("Stop")
        self.send("Stop")
        self.assertEqual(self.alerts("complete"), 1)

    def test_ignores_unknown_events_and_missing_sessions(self):
        bridge.record(self.db, {"hook_event_name": "Unknown", "session_id": "chat"})
        bridge.record(self.db, {"hook_event_name": "UserPromptSubmit"})
        self.assertEqual(self.db.execute("SELECT count(*) FROM states").fetchone()[0], 0)

    def test_completed_and_stale_rows_expire(self):
        self.send("UserPromptSubmit", session="old")
        self.send("UserPromptSubmit", session="done")
        self.send("Stop", session="done")
        now = time.time()
        self.db.execute("UPDATE states SET updated=? WHERE session=?",
                        (now - bridge.ACTIVE_SECONDS - 1, bridge.identifier("old")))
        self.db.execute("UPDATE states SET updated=? WHERE session=?",
                        (now - bridge.COMPLETE_SECONDS - 1, bridge.identifier("done")))
        self.db.commit()
        self.assertEqual(bridge.live_state_rows(self.db), [])

    def test_chats_stay_visible_while_codex_is_idle(self):
        root = Path(self.directory.name)
        codex = sqlite3.connect(root / "state_5.sqlite")
        codex.execute("PRAGMA journal_mode=WAL")
        codex.execute("CREATE TABLE threads (id TEXT, title TEXT, archived INTEGER, source TEXT, updated_at INTEGER)")
        codex.execute("INSERT INTO threads VALUES ('one', 'First', 0, 'cli', 1)")
        codex.commit()
        self.assertEqual([title for _, title in bridge.local_chats(root, include_titles=True)], ["First"])
        codex.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        codex.close()
        for suffix in ("-wal", "-shm"):  # Codex removes both on exit. Apple's SQLite keeps them.
            (root / f"state_5.sqlite{suffix}").unlink(missing_ok=True)
        self.assertEqual([title for _, title in bridge.local_chats(root, include_titles=True)], ["First"])


if __name__ == "__main__":
    unittest.main()
