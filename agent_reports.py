"""Receive task states that agent tools report through their own hooks.

A tool runs this file as a hook command with its event on stdin. Only the state, a
title, the folder name and the time are stored; prompts and tool input are not. The
tool stays signed in where it runs, so this Mac needs no account or token for it.
"""

import argparse
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import sys
import time

import agent_hub


CLAUDE = "Claude"
# Tools that wait for an answer without asking for permission.
CLAUDE_QUESTIONS = "AskUserQuestion|ExitPlanMode"
# Hook event -> matcher. PostToolBatch also follows a denied call, so it ends every approval wait.
CLAUDE_EVENTS = {
    "UserPromptSubmit": None, "PreToolUse": CLAUDE_QUESTIONS, "PermissionRequest": None,
    "Elicitation": None, "ElicitationResult": None, "PostToolBatch": None,
    "Stop": None, "StopFailure": None, "Interrupt": None, "SessionEnd": None,
}
RESULT_SECONDS = 25
WORKING_SECONDS = 2 * 60 * 60
ATTENTION_SECONDS = 12 * 60 * 60
READY_SECONDS = 2 * 60 * 60
KEEP_SECONDS = 86400
TITLE_TAIL_BYTES = 256 * 1024


def init(db):
    db.execute("""CREATE TABLE IF NOT EXISTS agent_reports (
        source TEXT NOT NULL, session TEXT NOT NULL, agent TEXT NOT NULL, title TEXT NOT NULL,
        state TEXT NOT NULL, pending TEXT, since REAL NOT NULL, updated REAL NOT NULL,
        PRIMARY KEY (source, session)
    )""")
    db.execute("""CREATE TABLE IF NOT EXISTS agent_signals (
        source TEXT PRIMARY KEY, event TEXT NOT NULL, received REAL NOT NULL
    )""")


def connect(state_dir):
    state_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    db = sqlite3.connect(state_dir / "states.sqlite3", timeout=0.6)
    init(db)
    agent_hub.init_alerts(db)
    return db


def claude_title(path):
    """The newest title of the session, from the end of its transcript."""
    try:
        with open(path, "rb") as stream:
            stream.seek(0, 2)
            stream.seek(max(0, stream.tell() - TITLE_TAIL_BYTES))
            lines = stream.read().splitlines()
    except (OSError, TypeError, ValueError):
        return ""
    # A name the user gave wins over a generated one.
    for kind, field in ((b"custom-title", "customTitle"), (b"ai-title", "aiTitle")):
        for line in reversed(lines):
            if kind not in line:
                continue
            try:
                entry = json.loads(line)
            except ValueError:
                continue
            if isinstance(entry, dict) and entry.get("type") == kind.decode():
                title = agent_hub.label(entry.get(field), "")
                if title:
                    return title
    return ""


def background_agents(payload):
    """True while agents started by the session still run, so its turn is only paused."""
    tasks = payload.get("background_tasks")
    return any(isinstance(task, dict) and task.get("status") in ("running", "pending")
               and any(kind in str(task.get("type")) for kind in ("agent", "workflow"))
               for task in (tasks if isinstance(tasks, list) else ()))


def claude_state(payload, state, pending):
    """(state, pending) after one Claude Code event. A state of None ends the session."""
    event = payload["hook_event_name"]
    owner = str(payload.get("agent_id") or "")
    waiting = f'{owner}:{payload.get("tool_name") or "input"}'
    if event == "UserPromptSubmit":
        return "working", None
    if event in ("PreToolUse", "PermissionRequest", "Elicitation"):
        return "attention", waiting
    if event in ("PostToolBatch", "ElicitationResult"):
        if state == "attention" and (pending or "").split(":")[0] != owner:
            return state, pending  # Another agent of this session is still waiting.
        if owner and state in ("complete", "failed"):
            return state, None
        return "working", None
    if event == "Stop":
        if background_agents(payload):
            return (state, pending) if state == "attention" and not (pending or ":").startswith(":") else ("working", None)
        return "complete", None
    if event == "StopFailure":
        return "failed", None
    if event == "SessionEnd":
        # Keep a result visible after a short command-line run exits.
        return (state, None) if state in ("complete", "failed") else (None, None)
    return "ready", None  # Interrupt


def record_claude(db, payload, log_alert=True, now=None):
    event, session = payload.get("hook_event_name"), payload.get("session_id")
    if event not in CLAUDE_EVENTS or not isinstance(session, str) or not session:
        return
    if event == "PreToolUse" and payload.get("tool_name") not in CLAUDE_QUESTIONS.split("|"):
        return
    now = time.time() if now is None else now
    session = agent_hub.key("claude", session)
    folder = payload.get("cwd")
    folder = agent_hub.label(Path(folder).name, CLAUDE, 45) if isinstance(folder, str) else CLAUDE
    title = agent_hub.label(payload.get("session_title"), "") or claude_title(payload.get("transcript_path"))
    with db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("""INSERT INTO agent_signals VALUES (?, ?, ?)
            ON CONFLICT(source) DO UPDATE SET event=excluded.event, received=excluded.received""", (CLAUDE, event, now))
        db.execute("DELETE FROM agent_reports WHERE updated < ?", (now - KEEP_SECONDS,))
        previous = db.execute("SELECT agent, title, state, pending, since FROM agent_reports WHERE source=? AND session=?",
                              (CLAUDE, session)).fetchone()
        agent, old_title, old_state, old_pending, since = previous or (folder, "", None, None, now)
        state, pending = claude_state(payload, old_state, old_pending)
        if state is None:
            db.execute("DELETE FROM agent_reports WHERE source=? AND session=?", (CLAUDE, session))
            return
        title = title or old_title or agent
        changed = state != old_state or pending != old_pending
        if state != old_state:
            since = now
        db.execute("""INSERT INTO agent_reports VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(source, session) DO UPDATE SET title=excluded.title, state=excluded.state,
            pending=excluded.pending, since=excluded.since, updated=excluded.updated""",
            (CLAUDE, session, agent, title, state, pending, since, now))
        if log_alert and changed and state in ("attention", "complete", "failed"):
            agent_hub.add_alert(db, agent_hub.key("claude", session, state, now), CLAUDE, session, state, title, now)


def shown_state(state, since, updated, now):
    """The state to display, or None once the session has been quiet for too long."""
    limit = {"working": WORKING_SECONDS, "attention": ATTENTION_SECONDS}.get(state)
    if limit and now - updated < limit:
        return state
    if state in ("complete", "failed") and now - since < RESULT_SECONDS:
        return state
    return "ready" if now - updated < READY_SECONDS else None


def snapshot(state_dir, source, now=None):
    now = time.time() if now is None else now
    try:
        with closing(connect(state_dir)) as db:
            rows = db.execute("SELECT session, agent, title, state, since, updated FROM agent_reports "
                              "WHERE source=? ORDER BY updated DESC", (source,)).fetchall()
            signal = db.execute("SELECT event, received FROM agent_signals WHERE source=?", (source,)).fetchone()
    except sqlite3.Error:
        return {"connection": "offline", "tasks": [], "seen": 0}
    tasks = []
    for session, agent, title, state, since, updated in rows:
        state = shown_state(state, since, updated, now)
        if state:
            tasks.append({"id": session, "slot": session, "agent": agent, "title": title, "state": state, "time": since})
    event, seen = signal or (None, 0)
    return {"connection": "connected" if seen else "waiting", "tasks": tasks, "seen": seen, "event": event}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--state-dir", type=Path, required=True)
    parser.add_argument("source", choices=("claude",))
    try:
        options = parser.parse_args()
        payload = json.load(sys.stdin)
        if isinstance(payload, dict):
            with closing(connect(options.state_dir)) as db:
                record_claude(db, payload, log_alert=agent_hub.enabled(options.state_dir))
    except Exception:
        pass  # A display problem must never affect the agent's turn. Print nothing: Claude reads stdout.


if __name__ == "__main__":
    main()
