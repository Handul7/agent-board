import json
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

import agent_reports
import agent_sources
import install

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
        self.assertTrue(install.set_claude_hooks(self.settings))
        self.assertFalse(install.set_claude_hooks(self.settings))
        self.assertEqual(source.connection(None, {"connection": "waiting"})["state"], "waiting")
        self.assertEqual(len(source.hooks()), len(agent_reports.CLAUDE_EVENTS))
        self.assertEqual(json.loads(self.settings.read_text())["hooks"]["Stop"][0], mine["hooks"]["Stop"][0])
        self.assertTrue(install.set_claude_hooks(self.settings, False))
        self.assertEqual(json.loads(self.settings.read_text()), mine)

    def test_a_missing_hook_is_partial(self):
        install.set_claude_hooks(self.settings)
        config = json.loads(self.settings.read_text())
        del config["hooks"]["Stop"]
        self.settings.write_text(json.dumps(config))
        source = agent_sources.ClaudeCode(self.settings)
        self.assertEqual(source.connection(None, {"connection": "connected"})["state"], "partial")


if __name__ == "__main__":
    unittest.main()
