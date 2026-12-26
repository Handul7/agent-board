"""Agent integrations behind one adapter interface.

Codex reports through its own hooks (see bridge.py). Every other agent tool is a
Source: it polls its service, or receives hook reports (agent_reports.py), and the
dashboard and boards read its snapshot of tasks the same way. To add Hermes, Orca or another tool,
subclass Source, implement registered/sync/snapshot, and append it to SOURCES.
See docs/integrations.md.
"""

from contextlib import closing
import os
from pathlib import Path
import shlex

import agent_hub
import agent_reports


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


class HookSource(Source):
    """A tool that runs agent_reports.py from its own hooks, so there is nothing to poll."""
    product = ""       # Name for setup messages.
    events = {}        # Hook event -> matcher.

    def __init__(self, settings=None):
        self.settings = settings or self.settings_path()

    def settings_path(self):
        raise NotImplementedError

    def connected_settings(self, state_dir):
        """The settings file that was connected. The servers do not see the shell's XDG_CONFIG_HOME and the like."""
        saved = agent_hub.read_json(state_dir / SETTINGS_FILE).get(self.key) if state_dir else None
        return Path(saved) if isinstance(saved, str) else self.settings

    def handlers(self, config, event):
        """Hook handlers configured for an event."""
        groups = config.get("hooks")
        groups = groups.get(event) if isinstance(groups, dict) else None
        return [hook for group in groups or () if isinstance(group, dict) for hook in group.get("hooks") or ()]

    def hooks(self, state_dir=None):
        """Events whose hook runs agent_reports.py."""
        config = agent_hub.read_json(self.connected_settings(state_dir))
        return [event for event in self.events
                if any(is_report_hook(hook, self.key) for hook in self.handlers(config, event))]

    def configure(self, config, command):
        """Put this app's hooks into the tool's settings, or take them out when command is None."""
        hooks = config.setdefault("hooks", {})
        if not isinstance(hooks, dict):
            raise ValueError("hooks")
        for event in list(hooks):
            if not isinstance(hooks[event], list):
                continue  # Not an event. Muse keeps its own "state" here.
            groups = []
            for group in hooks[event]:
                kept = [hook for hook in group.get("hooks", []) if not is_report_hook(hook, self.key)]
                if len(kept) == len(group.get("hooks", [])):
                    groups.append(group)
                elif kept:
                    groups.append({**group, "hooks": kept})
            if groups or not hooks[event]:
                hooks[event] = groups
            else:
                del hooks[event]
        for event, matcher in self.events.items() if command else ():
            group = {"hooks": [{"type": "command", "command": command, "timeout": 5}]}
            hooks.setdefault(event, []).append({"matcher": matcher, **group} if matcher else group)
        if not hooks:
            del config["hooks"]

    def registered(self, state_dir):
        return bool(self.hooks(state_dir))

    def sync(self, state_dir, open_db):
        pass

    def snapshot(self, state_dir):
        return agent_reports.snapshot(state_dir, self.name)

    def connection(self, state_dir, snapshot):
        hooks, total = len(self.hooks(state_dir)), len(self.events)
        return {"state": "partial" if 0 < hooks < total else snapshot["connection"], "registered": hooks,
                "total": total, "lastSignal": snapshot.get("seen", 0), "event": snapshot.get("event")}


class ClaudeCode(HookSource):
    name = agent_reports.CLAUDE
    key = "claude"
    product = "Claude Code"
    board_slots = 4
    events = agent_reports.CLAUDE_EVENTS

    def settings_path(self):
        return Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude") / "settings.json"

    def configure(self, config, command):
        """Claude Code tells only its status line how much quota is left. Someone's own status line stays."""
        super().configure(config, command)
        if is_report_hook(config.get("statusLine"), self.key + "-usage"):
            del config["statusLine"]
        if command and "statusLine" not in config:
            config["statusLine"] = {"type": "command", "command": command + "-usage"}


class MuseCode(HookSource):
    """The `muse` command. The Muse desktop app has no hooks."""
    name = agent_reports.MUSE
    key = "muse"
    product = "Muse Code"
    events = agent_reports.MUSE_EVENTS

    def settings_path(self):
        return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "muse" / "settings.json"

    def configure(self, config, command):
        if command:
            config.setdefault("schema_version", 1)  # Muse refuses a settings file without it.
        super().configure(config, command)


class Antigravity(HookSource):
    """The Antigravity app and the `agy` command share one hooks file."""
    name = agent_reports.ANTIGRAVITY
    key = "antigravity"
    product = "Antigravity"
    events = agent_reports.ANTIGRAVITY_EVENTS
    group = "agent-board"
    busy_seconds = 2
    idle_seconds = 5  # Only reads this Mac's database, and only while a turn is open.

    def settings_path(self):
        return Path.home() / ".gemini" / "config" / "hooks.json"

    def handlers(self, config, event):
        group = config.get(self.group)
        handlers = group.get(event) if isinstance(group, dict) and group.get("enabled", True) else None
        return handlers if isinstance(handlers, list) else []

    def configure(self, config, command):
        config.pop(self.group, None)
        if command:
            config[self.group] = {event: [{"type": "command", "command": command, "timeout": 5}] for event in self.events}

    def sync(self, state_dir, open_db):
        with closing(agent_reports.connect(state_dir)) as db:
            agent_reports.sync_antigravity(db, self.settings.parent.parent)


def is_report_hook(hook, key):
    try:
        parts = shlex.split(hook["command"])
    except (KeyError, TypeError, ValueError, AttributeError):
        return False
    return len(parts) > 2 and parts[-1] == key and Path(parts[1]).name == "agent_reports.py"


SETTINGS_FILE = "agent-settings.json"
HOOK_SOURCES = (ClaudeCode(), MuseCode(), Antigravity())
SOURCES = (*HOOK_SOURCES, OpenClaw())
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
    A task with a "slot" gets its own card instead of sharing its agent's.
    """
    cards = []
    for source in sources:
        by_agent = {}
        for task in sorted(snaps.get(source.name, SETUP)["tasks"], key=agent_hub.task_order):
            by_agent.setdefault(task.get("slot", task["agent"]), task)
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
