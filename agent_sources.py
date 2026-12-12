"""Agent integrations behind one adapter interface.

Codex reports through its own hooks (see bridge.py). Every other agent tool is a
Source: it polls its service, stores a snapshot of tasks, and the dashboard and
boards read those snapshots the same way. To add Hermes, Orca or another tool,
subclass Source, implement registered/sync/snapshot, and append it to SOURCES.
See docs/integrations.md.
"""

from pathlib import Path

import agent_hub


class Source:
    name = ""          # Shown in the dashboard and on the board (A-Z, 0-9, space, '-'; 16 chars max).
    key = ""           # Stable lowercase prefix for task and board IDs. Never change it after release.
    board_slots = 2    # Most agents of this source that can hold a board card at once.
    busy_seconds = 5   # Poll interval while a task is working or waiting for approval.
    idle_seconds = 20  # Poll interval while nothing is running.

    def registered(self, state_dir):
        """True when this Mac has the tool's connection configured."""
        raise NotImplementedError

    def sync(self, state_dir, open_db):
        """Poll the tool once, store a snapshot and add alerts. Raise agent_hub.GatewayUnavailable on failure."""
        raise NotImplementedError

    def snapshot(self, state_dir):
        """Return {"connection": ..., "tasks": [...], "seen": epoch}. Tasks use agent_hub's task shape."""
        raise NotImplementedError

    def connection(self, state_dir, snapshot):
        """Dashboard connection details. "state" is one of setup, waiting, partial, connected, offline."""
        return {"state": snapshot["connection"], "registered": self.registered(state_dir),
                "lastSignal": snapshot.get("seen", 0)}

    def next_poll(self, snapshot):
        busy = any(task.get("state") in ("working", "attention") for task in snapshot.get("tasks", ()))
        return self.busy_seconds if busy else self.idle_seconds


class OpenClaw(Source):
    name = "OpenClaw"
    key = "openclaw"

    def cli(self, state_dir):
        cli = agent_hub.registration(state_dir).get("cli")
        return cli if isinstance(cli, str) and Path(cli).is_absolute() else None

    def registered(self, state_dir):
        return self.cli(state_dir) is not None

    def sync(self, state_dir, open_db):
        agent_hub.sync_openclaw(state_dir, self.cli(state_dir), open_db)

    def snapshot(self, state_dir):
        return agent_hub.openclaw_snapshot(state_dir)

    def connection(self, state_dir, snapshot):
        details = super().connection(state_dir, snapshot)
        total = len(agent_hub.APPROVAL_METHODS)
        details.update(approvalTotal=total, approvalChecks=snapshot.get(
            "approvalChecks", total if snapshot["connection"] == "connected" else None))
        return details


SOURCES = (OpenClaw(),)
SETUP = {"connection": "setup", "tasks": []}


def snapshots(state_dir, sources=SOURCES):
    """Latest snapshot per source name. Empty while the integrated view is switched off."""
    if not agent_hub.enabled(state_dir):
        return {}
    return {source.name: source.snapshot(state_dir) if source.registered(state_dir) else dict(SETUP)
            for source in sources}


def tasks(snaps):
    """All external tasks, tagged with their source, for the dashboard."""
    return [dict(task, source=name) for name, snap in snaps.items() for task in snap.get("tasks", ())]


def connections(state_dir, snaps, sources=SOURCES):
    return {source.name: source.connection(state_dir, snaps.get(source.name, SETUP)) for source in sources}


def board_tasks(snaps, sources=SOURCES):
    """Board cards for external agents: (session, title, state, time, source).

    Each source contributes its most urgent task per agent, up to board_slots agents.
    """
    cards = []
    for source in sources:
        by_agent = {}
        for task in sorted(snaps.get(source.name, SETUP)["tasks"], key=agent_hub.task_order):
            by_agent.setdefault(task["agent"], task)
        for agent, task in list(by_agent.items())[:source.board_slots]:
            cards.append((agent_hub.key(f"{source.key}-board", agent), f'{source.name} · {task["title"]}',
                          task["state"], task["time"], source.name))
    return cards


def monitor(state_dir, open_db, stop, sources=SOURCES, clock=None):
    """Poll each registered source on its own schedule until stop is set."""
    import time
    clock = clock or time.monotonic
    due = {source.name: 0.0 for source in sources}
    while not stop.is_set():
        now = clock()
        if agent_hub.enabled(state_dir):
            for source in sources:
                if now < due[source.name]:
                    continue
                if not source.registered(state_dir):
                    due[source.name] = now + source.idle_seconds
                    continue
                try:
                    source.sync(state_dir, open_db)
                except (agent_hub.GatewayUnavailable, OSError, ValueError):
                    # A short reconnect gap keeps the last confirmed snapshot with its timestamp.
                    due[source.name] = clock() + source.idle_seconds
                    continue
                except Exception:  # sqlite3.Error and adapter bugs must not stop other sources.
                    due[source.name] = clock() + source.idle_seconds
                    continue
                due[source.name] = clock() + source.next_poll(source.snapshot(state_dir))
        else:
            due = dict.fromkeys(due, 0.0)  # Poll right away when the integrated view is switched back on.
        waits = [max(0.0, at - clock()) for at in due.values()] or [5.0]
        stop.wait(min(5.0, max(0.5, min(waits))))
