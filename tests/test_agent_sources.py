import tempfile
import threading
import unittest
from pathlib import Path

import agent_hub
import agent_sources
import bridge


def task(agent, state, at, title="Task"):
    return {"id": f"{agent}-{at}", "agent": agent, "title": title, "state": state, "time": at}


class FakeSource(agent_sources.Source):
    name = "Hermes"
    key = "hermes"
    board_slots = 1

    def __init__(self, tasks=(), fail=False):
        self.tasks = list(tasks)
        self.fail = fail
        self.calls = 0

    def registered(self, state_dir):
        return True

    def sync(self, state_dir, open_db):
        self.calls += 1
        if self.fail:
            raise agent_hub.GatewayUnavailable

    def snapshot(self, state_dir):
        return {"connection": "connected", "tasks": self.tasks, "seen": 1}


class AgentSourceTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.state_dir = Path(self.directory.name)

    def tearDown(self):
        self.directory.cleanup()

    def test_board_ids_stay_stable_for_openclaw(self):
        snaps = {"OpenClaw": {"tasks": [task("main", "working", 5)]}}
        (session, title, state, _, source), = agent_sources.board_tasks(snaps)
        self.assertEqual(session, agent_hub.key("openclaw-board", "main"))
        self.assertEqual((title, state, source), ("OpenClaw · Task", "working", "OpenClaw"))

    def test_each_source_gets_its_own_slots_and_most_urgent_task(self):
        hermes = FakeSource()
        snaps = {
            "OpenClaw": {"tasks": [task("a", "ready", 1), task("b", "working", 2), task("c", "attention", 3),
                                   task("a", "attention", 4)]},
            "Hermes": {"tasks": [task("x", "working", 1), task("y", "attention", 2)]},
        }
        cards = agent_sources.board_tasks(snaps, (agent_sources.OpenClaw(), hermes))
        self.assertEqual([(c[4], c[2]) for c in cards],
                         [("OpenClaw", "attention"), ("OpenClaw", "attention"), ("Hermes", "attention")])
        self.assertEqual(cards[2][0], agent_hub.key("hermes-board", "y"))

    def test_board_sources_names_the_adapter(self):
        db = bridge.database(self.state_dir)
        try:
            external = [(agent_hub.key("hermes-board", "x"), "Hermes · Task", "working", 1, "Hermes")]
            cards, _ = bridge.roster_cards(db, [], 0, external)
            self.assertEqual(list(bridge.board_sources(db, cards, external).values()), ["Hermes"])
        finally:
            db.close()

    def test_snapshots_are_empty_while_the_hub_is_off(self):
        agent_hub.screen_layout.write_json(self.state_dir / "hub-mode.json", {"enabled": False})
        self.assertEqual(agent_sources.snapshots(self.state_dir, (FakeSource(),)), {})

    def test_connections_include_every_source(self):
        snaps = agent_sources.snapshots(self.state_dir, (FakeSource(),))
        self.assertEqual(agent_sources.connections(self.state_dir, snaps, (FakeSource(),))["Hermes"]["state"],
                         "connected")

    def run_monitor(self, source, ticks):
        clock = [0.0]
        stop = threading.Event()

        class Stopper:
            def wait(self, seconds):
                clock[0] += seconds
                if clock[0] >= ticks:
                    stop.set()

            def is_set(self):
                return stop.is_set()

        agent_sources.monitor(self.state_dir, bridge.database, Stopper(), (source,), clock=lambda: clock[0])
        return source.calls

    def test_polls_slowly_while_idle(self):
        self.assertEqual(self.run_monitor(FakeSource([task("x", "ready", 1)]), 60), 3)

    def test_polls_quickly_while_busy(self):
        self.assertEqual(self.run_monitor(FakeSource([task("x", "working", 1)]), 60), 12)

    def test_backs_off_after_failures(self):
        self.assertEqual(self.run_monitor(FakeSource(fail=True), 60), 3)


if __name__ == "__main__":
    unittest.main()
