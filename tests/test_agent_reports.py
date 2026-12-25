import io
import json
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing, redirect_stdout
from pathlib import Path
from unittest import mock

import agent_reports
import agent_sources
import install
import remote_setup

ROOT = Path(__file__).resolve().parent.parent


class ClaudeReportTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.state_dir = Path(directory.name)
        self.now = 1_800_000_000

    def send(self, event, session="one", **fields):
        self.now += 1
        with closing(agent_reports.connect(self.state_dir)) as db:
            agent_reports.record_claude(db, {"hook_event_name": event, "session_id": session,
                                             "cwd": "/Users/me/mini-planet", **fields}, now=self.now)

    def tasks(self, later=0):
        return agent_reports.snapshot(self.state_dir, "Claude", self.now + later)["tasks"]

    def state(self, later=0):
        tasks = self.tasks(later)
        return tasks[0]["state"] if tasks else None

    def alerts(self):
        with closing(agent_reports.connect(self.state_dir)) as db:
            return [row[0] for row in db.execute("SELECT kind FROM hub_alerts ORDER BY time")]

    def test_a_turn_from_prompt_to_completion(self):
        self.send("UserPromptSubmit", prompt="secret words")
        self.assertEqual(self.state(), "working")
        self.send("PermissionRequest", tool_name="Bash", tool_input={"command": "secret words"})
        self.assertEqual(self.state(), "attention")
        self.send("PostToolBatch")
        self.assertEqual(self.state(), "working")
        self.send("Stop", background_tasks=[{"type": "shell", "status": "running"}])
        self.assertEqual(self.state(), "complete")
        self.assertEqual(self.state(later=30), "ready")
        self.assertIsNone(self.state(later=agent_reports.READY_SECONDS + 1))
        self.assertEqual(self.alerts(), ["attention", "complete"])
        self.assertNotIn(b"secret words", (self.state_dir / "states.sqlite3").read_bytes())

    def test_a_question_is_reported_once_and_other_tools_are_ignored(self):
        self.send("PreToolUse", tool_name="Bash")
        self.assertIsNone(self.state())
        self.send("PreToolUse", tool_name="AskUserQuestion")
        self.send("PermissionRequest", tool_name="AskUserQuestion")
        self.assertEqual((self.state(), self.alerts()), ("attention", ["attention"]))

    def test_another_agent_does_not_clear_a_waiting_approval(self):
        self.send("PermissionRequest", tool_name="Bash", agent_id="helper")
        self.send("PostToolBatch")
        self.send("Stop", background_tasks=[{"type": "subagent", "status": "running"}])
        self.assertEqual(self.state(), "attention")
        self.send("PostToolBatch", agent_id="helper")
        self.assertEqual(self.state(), "working")

    def test_background_agents_keep_the_session_working(self):
        self.send("Stop", background_tasks=[{"type": "subagent", "status": "running"}])
        self.assertEqual((self.state(), self.alerts()), ("working", []))

    def test_interrupt_failure_and_exit(self):
        self.send("UserPromptSubmit")
        self.send("Interrupt")
        self.assertEqual(self.state(), "ready")
        self.send("StopFailure", error="rate_limit")
        self.assertEqual(self.state(), "failed")
        self.send("SessionEnd")
        self.assertEqual(self.state(), "failed")
        self.send("UserPromptSubmit")
        self.send("SessionEnd")
        self.assertEqual(self.tasks(), [])

    def test_an_approval_outlasts_a_quiet_session(self):
        self.send("PermissionRequest", tool_name="Bash")
        self.assertEqual(self.state(later=6 * 3600), "attention")
        self.assertIsNone(self.state(later=13 * 3600))

    def test_titles(self):
        self.send("UserPromptSubmit")
        self.assertEqual(self.tasks()[0]["title"], "mini-planet")
        transcript = self.state_dir / "transcript.jsonl"
        transcript.write_text('{"type":"ai-title","aiTitle":"Old"}\n{"type":"ai-title","aiTitle":"행성 고치기"}\n'
                              '{"type":"user","message":"\\"ai-title\\""}\n')
        self.send("Stop", transcript_path=str(transcript))
        self.assertEqual(self.tasks()[0]["title"], "행성 고치기")
        with transcript.open("a") as stream:
            stream.write('{"type":"custom-title","customTitle":"내 이름"}\n{"type":"ai-title","aiTitle":"New"}\n')
        self.send("Stop", transcript_path=str(transcript))
        self.assertEqual(self.tasks()[0]["title"], "내 이름")
        self.send("Stop", transcript_path="/missing")
        self.assertEqual(self.tasks()[0]["title"], "내 이름")

    def test_sessions_in_one_folder_get_separate_cards(self):
        for session in ("one", "two"):
            self.send("UserPromptSubmit", session)
        source = agent_sources.ClaudeCode(self.state_dir / "settings.json")
        cards = agent_sources.board_tasks({"Claude": {"tasks": self.tasks()}}, (source,))
        self.assertEqual([(card[2], card[4]) for card in cards], [("working", "Claude")] * 2)

    def test_the_command_is_silent_even_with_bad_input(self):
        for data in (b"not json", b"[]", json.dumps({"hook_event_name": "Stop", "session_id": "x"}).encode()):
            result = subprocess.run([sys.executable, str(ROOT / "agent_reports.py"), "--state-dir", str(self.state_dir),
                                     "claude"], input=data, capture_output=True)
            self.assertEqual((result.returncode, result.stdout, result.stderr), (0, b"", b""))
        self.assertEqual(self.alerts(), ["complete"])
        result = subprocess.run([sys.executable, str(ROOT / "agent_reports.py"), "--state-dir", str(self.state_dir),
                                 "unknown"], input=b"{}", capture_output=True)
        self.assertEqual((result.returncode, result.stdout, result.stderr), (0, b"", b""))


class MuseReportTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.state_dir = Path(directory.name)
        self.now = 1_800_000_000

    def send(self, event, sender="chat", **fields):
        self.now += 1
        with closing(agent_reports.connect(self.state_dir)) as db:
            agent_reports.record_muse(db, {"hook_event_name": event, "session_id": sender, "cwd": "/Users/me/planet",
                                           "transcript_path": None, **fields}, now=self.now, top_session="chat")
        return [(task["title"], task["state"]) for task in
                agent_reports.snapshot(self.state_dir, "Muse", self.now)["tasks"]]

    def test_a_turn(self):
        self.assertEqual(self.send("UserPromptSubmit", prompt="secret words"), [("planet", "working")])
        self.assertEqual(self.send("PermissionRequest", tool_name="bash"), [("planet", "attention")])
        self.assertEqual(self.send("PostToolBatch"), [("planet", "working")])
        self.assertEqual(self.send("PreToolUse", tool_name="request_user_input"), [("planet", "attention")])
        self.assertEqual(self.send("StopFailure", error="billing_error"), [("planet", "failed")])
        self.assertEqual(self.send("SessionEnd"), [("planet", "failed")])
        self.assertNotIn(b"secret words", (self.state_dir / "states.sqlite3").read_bytes())

    def test_helpers_share_the_card_of_their_chat(self):
        self.send("UserPromptSubmit")
        self.assertEqual(self.send("PermissionRequest", "helper", tool_name="bash"), [("planet", "attention")])
        self.assertEqual(self.send("PostToolBatch"), [("planet", "attention")])
        self.assertEqual(self.send("PostToolBatch", "helper"), [("planet", "working")])
        self.assertEqual(self.send("Stop", "helper"), [("planet", "working")])
        self.assertEqual(self.send("Stop"), [("planet", "complete")])
        self.assertEqual(self.send("PostToolBatch", "helper"), [("planet", "complete")])
        self.assertEqual(self.send("PermissionRequest", "helper", tool_name="bash"), [("planet", "complete")])
        self.send("UserPromptSubmit")
        self.send("SessionEnd")
        self.assertEqual(self.send("PostToolBatch", "helper"), [])


class AntigravityReportTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.state_dir = Path(directory.name)
        self.home = self.state_dir / "gemini"
        self.now = 1_800_000_000
        for folder in ("antigravity", "antigravity-cli"):
            (self.home / folder / "conversations").mkdir(parents=True)
            with closing(sqlite3.connect(self.home / folder / "conversation_summaries.db")) as db, db:
                db.execute("CREATE TABLE conversation_summaries (conversation_id TEXT PRIMARY KEY, title TEXT, status TEXT, "
                           "parent_conversation_id TEXT, last_modified_time TEXT, not_fully_idle INTEGER)")

    def conversation(self, name, status, step, parent="", folder="antigravity-cli", title="행성 고치기", background=0):
        with closing(sqlite3.connect(self.home / folder / "conversation_summaries.db")) as db, db:
            db.execute("INSERT OR REPLACE INTO conversation_summaries VALUES (?,?,?,?,'2026',?)",
                       (name, title, "CASCADE_RUN_STATUS_" + status, parent, background))
        if step is not None:
            with closing(sqlite3.connect(self.home / folder / "conversations" / f"{name}.db")) as db, db:
                db.execute("CREATE TABLE IF NOT EXISTS steps (idx INTEGER PRIMARY KEY, status INTEGER)")
                db.execute("INSERT OR REPLACE INTO steps VALUES (1, ?)", (step,))

    def send(self, event, name="chat", **fields):
        self.now += 1
        with closing(agent_reports.connect(self.state_dir)) as db:
            agent_reports.record_antigravity(db, {"hookEventName": event, "conversationId": name, "cwd": "/elsewhere",
                                                  "rootConversationId": "chat", "lastUserInput": "secret words",
                                                  "workspacePaths": ["/Users/me/planet"], **fields}, now=self.now)
        return self.tasks()

    def sync(self, later=1):
        self.now += later
        with closing(agent_reports.connect(self.state_dir)) as db:
            agent_reports.sync_antigravity(db, self.home, now=self.now)
        return self.tasks()

    def tasks(self):
        return [(task["title"], task["state"]) for task in
                agent_reports.snapshot(self.state_dir, "Antigravity", self.now)["tasks"]]

    def alerts(self):
        with closing(agent_reports.connect(self.state_dir)) as db:
            return [row[0] for row in db.execute("SELECT kind FROM hub_alerts ORDER BY time")]

    def test_a_turn_with_an_approval(self):
        self.assertEqual(self.send("PreInvocation"), [("planet", "working")])
        self.conversation("chat", "RUNNING", 9)
        # The app's folder lists the same conversation with an old status.
        self.conversation("chat", "IDLE", None, folder="antigravity", title="old")
        self.assertEqual(self.sync(), [("행성 고치기", "attention")])
        self.sync()
        self.conversation("chat", "RUNNING", 2)
        self.assertEqual(self.sync(), [("행성 고치기", "working")])
        self.assertEqual(self.send("Stop", terminationReason="NO_TOOL_CALL", fullyIdle=True), [("행성 고치기", "complete")])
        self.assertEqual(self.alerts(), ["attention", "complete"])
        self.assertNotIn(b"secret words", (self.state_dir / "states.sqlite3").read_bytes())

    def test_a_cancelled_turn_without_a_stop_event(self):
        self.send("PreInvocation")
        self.conversation("chat", "IDLE", 6)
        self.assertEqual(self.sync(later=1)[0][1], "working")
        self.assertEqual(self.sync(later=10)[0][1], "ready")
        self.assertEqual(self.alerts(), [])

    def test_helpers_belong_to_their_root(self):
        self.send("PreInvocation")
        self.assertEqual(len(self.send("PreInvocation", "helper")), 1)
        self.assertEqual(self.send("Stop", "helper", terminationReason="NO_TOOL_CALL")[0][1], "working")
        self.conversation("chat", "RUNNING", 3)
        self.conversation("helper", "RUNNING", 9, parent="chat")
        self.assertEqual(self.sync()[0][1], "attention")

    def test_a_waiting_helper_is_reported_once(self):
        self.send("PreInvocation")
        self.conversation("chat", "RUNNING", 3)
        self.conversation("helper", "RUNNING", 9, parent="chat")
        for _ in range(3):
            self.assertEqual(self.sync()[0][1], "attention")
            self.assertEqual(self.send("PreInvocation")[0][1], "attention")
        self.assertEqual(self.alerts(), ["attention"])
        self.conversation("helper", "RUNNING", 3, parent="chat")
        self.assertEqual(self.sync()[0][1], "working")

    def test_background_work_completes_later(self):
        self.send("PreInvocation")
        self.conversation("chat", "IDLE", 3, background=1)
        self.send("Stop", terminationReason="NO_TOOL_CALL", fullyIdle=False)
        self.assertEqual(self.sync(later=60)[0][1], "working")
        self.conversation("helper", "RUNNING", 9, parent="chat")
        self.assertEqual(self.sync()[0][1], "attention")
        self.conversation("helper", "IDLE", 3, parent="chat")
        self.assertEqual(self.sync()[0][1], "working")
        self.conversation("chat", "IDLE", 3)
        self.assertEqual(self.sync(later=10)[0][1], "complete")
        self.assertEqual(self.alerts(), ["attention", "complete"])

    def test_a_long_step_stays_visible_until_the_limit(self):
        self.send("PreInvocation")
        self.conversation("chat", "RUNNING", 2)
        for _ in range(11):
            self.assertEqual(self.sync(later=3600)[0][1], "working")
        for _ in range(5):
            shown = self.sync(later=3600)
        self.assertEqual(shown, [])

    def test_endings(self):
        for fields, state in (({"terminationReason": "ERROR"}, "failed"), ({"terminationReason": "USER_CANCELED"}, "ready"),
                              ({"terminationReason": "NO_TOOL_CALL", "fullyIdle": False}, "working")):
            self.assertEqual(self.send("Stop", **fields)[0][1], state)

    def test_an_unknown_database_leaves_the_hook_state(self):
        self.send("PreInvocation")
        (self.home / "antigravity-cli" / "conversation_summaries.db").write_bytes(b"something else")
        self.assertEqual(self.sync(later=60), [("planet", "working")])


class OtherHookSettingsTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.settings = Path(directory.name) / "settings.json"
        self.state_dir, install.STATE_DIR = install.STATE_DIR, Path(directory.name) / "state"
        install.STATE_DIR.mkdir()
        self.addCleanup(setattr, install, "STATE_DIR", self.state_dir)

    def test_connect_and_disconnect(self):
        for source, mine in ((agent_sources.MuseCode(self.settings), {"schema_version": 1, "model": "x"}),
                             (agent_sources.Antigravity(self.settings), {"lint": {"Stop": [{"command": "say done"}]}})):
            self.settings.write_text(json.dumps(mine))
            self.assertFalse(source.registered(None))
            self.assertTrue(install.set_report_hooks(source))
            self.assertFalse(install.set_report_hooks(source))
            self.assertEqual(source.hooks(), list(source.events))
            self.assertTrue(install.set_report_hooks(source, False))
            self.assertEqual(json.loads(self.settings.read_text()), mine)

    def test_muse_keeps_its_own_hook_state(self):
        mine = {"schema_version": 1, "hooks": {"state": {"a": {"trusted": True}}}}
        self.settings.write_text(json.dumps(mine))
        source = agent_sources.MuseCode(self.settings)
        self.assertTrue(install.set_report_hooks(source))
        self.assertEqual(source.hooks(), list(source.events))
        self.assertTrue(install.set_report_hooks(source, False))
        self.assertEqual(json.loads(self.settings.read_text()), mine)

    def test_the_server_finds_a_custom_settings_path(self):
        install.set_report_hooks(agent_sources.MuseCode(self.settings))
        server = agent_sources.MuseCode(self.settings.with_name("default.json"))
        self.assertTrue(server.registered(install.STATE_DIR))
        self.assertTrue(install.set_report_hooks(server, False))
        self.assertFalse(server.registered(install.STATE_DIR))
        self.assertEqual(server.connected_settings(install.STATE_DIR), server.settings)

    def test_rollback_disconnects_agents_the_old_version_cannot_receive(self):
        old = self.settings.with_name("previous")
        old.mkdir()
        (old / "agent_reports.py").write_text('choices=("claude",)')
        sources = (agent_sources.ClaudeCode(self.settings), agent_sources.Antigravity(self.settings.with_name("hooks.json")))
        for source in sources:
            install.set_report_hooks(source)
        with mock.patch.object(remote_setup, "PREVIOUS", old), \
                mock.patch.object(agent_sources, "HOOK_SOURCES", sources), redirect_stdout(io.StringIO()):
            remote_setup.remove_unsupported_hooks()
        self.assertEqual([bool(source.hooks()) for source in sources], [True, False])

    def test_a_missing_or_empty_file(self):
        muse = agent_sources.MuseCode(self.settings)
        install.set_report_hooks(muse)
        self.assertEqual(json.loads(self.settings.read_text())["schema_version"], 1)
        self.settings.write_text("")
        self.assertTrue(install.set_report_hooks(agent_sources.Antigravity(self.settings)))
        self.settings.write_text("[]")
        with self.assertRaises(RuntimeError):
            install.set_report_hooks(muse)

    def test_antigravity_permissions_are_left_alone(self):
        source = agent_sources.Antigravity(self.settings)
        install.set_report_hooks(source)
        self.assertNotIn("PreToolUse", self.settings.read_text())
        config = json.loads(self.settings.read_text())
        config["agent-board"]["enabled"] = False
        self.settings.write_text(json.dumps(config))
        self.assertFalse(source.registered(None))


class ClaudeHookSettingsTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.settings = Path(directory.name) / "settings.json"
        self.state_dir, install.STATE_DIR = install.STATE_DIR, Path(directory.name)
        self.addCleanup(setattr, install, "STATE_DIR", self.state_dir)

    def test_connect_and_disconnect_keep_other_settings(self):
        mine = {"theme": "auto", "hooks": {"Stop": [{"hooks": [{"type": "command", "command": "say done"}]}]}}
        self.settings.write_text(json.dumps(mine))
        source = agent_sources.ClaudeCode(self.settings)
        self.assertFalse(source.registered(None))
        self.assertTrue(install.set_report_hooks(source))
        self.assertFalse(install.set_report_hooks(source))
        self.assertEqual(source.connection(None, {"connection": "waiting"})["state"], "waiting")
        self.assertEqual(len(source.hooks()), len(agent_reports.CLAUDE_EVENTS))
        self.assertEqual(json.loads(self.settings.read_text())["hooks"]["Stop"][0], mine["hooks"]["Stop"][0])
        self.assertTrue(install.set_report_hooks(source, False))
        self.assertEqual(json.loads(self.settings.read_text()), mine)

    def test_a_missing_hook_is_partial(self):
        source = agent_sources.ClaudeCode(self.settings)
        install.set_report_hooks(source)
        config = json.loads(self.settings.read_text())
        del config["hooks"]["Stop"]
        self.settings.write_text(json.dumps(config))
        self.assertEqual(source.connection(None, {"connection": "connected"})["state"], "partial")


if __name__ == "__main__":
    unittest.main()
