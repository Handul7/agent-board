"""Receive task states that agent tools report through their own hooks.

A tool runs this file as a hook command with its event on stdin. Only the state, a
title, the folder name and the time are stored; prompts and tool input are not. The
tool stays signed in where it runs, so this Mac needs no account or token for it.
"""

import argparse
from contextlib import closing, redirect_stderr
import io
import json
import os
from pathlib import Path
import sqlite3
import sys
import time

import agent_hub
import usage


CLAUDE = "Claude"
# Tools that wait for an answer without asking for permission.
CLAUDE_QUESTIONS = "AskUserQuestion|ExitPlanMode"
# Hook event -> matcher. PostToolBatch also follows a denied call, so it ends every approval wait.
CLAUDE_EVENTS = {
    "UserPromptSubmit": None, "PreToolUse": CLAUDE_QUESTIONS, "PermissionRequest": None,
    "Elicitation": None, "ElicitationResult": None, "PostToolBatch": None,
    "Stop": None, "StopFailure": None, "Interrupt": None, "SessionEnd": None,
}
MUSE = "Muse"
MUSE_QUESTIONS = "request_user_input"
MUSE_EVENTS = {
    "UserPromptSubmit": None, "PreToolUse": MUSE_QUESTIONS, "PermissionRequest": None,
    "PostToolBatch": None, "Stop": None, "StopFailure": None, "SessionEnd": None,
}
ANTIGRAVITY = "Antigravity"
# Its PreToolUse hook decides about permissions, so this app must not register one.
ANTIGRAVITY_EVENTS = {"PreInvocation": None, "Stop": None}
ANTIGRAVITY_IDLE = "CASCADE_RUN_STATUS_IDLE"
ANTIGRAVITY_WAITING = 9  # CORTEX_STEP_STATUS_WAITING: an approval or a question.
SETTLE_SECONDS = 5
REFRESH_SECONDS = 10 * 60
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


def store(db, source, key, session, payload, step, title="", log_alert=True, now=None):
    """Apply one event to a session. step(state, pending) returns the next pair."""
    now = time.time() if now is None else now
    session = agent_hub.key(key, session)
    folder = payload.get("cwd")
    folder = agent_hub.label(Path(folder).name, source, 45) if isinstance(folder, str) else source
    event = payload.get("hook_event_name") or payload.get("hookEventName")
    with db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("""INSERT INTO agent_signals VALUES (?, ?, ?)
            ON CONFLICT(source) DO UPDATE SET event=excluded.event, received=excluded.received""", (source, event, now))
        db.execute("DELETE FROM agent_reports WHERE updated < ?", (now - KEEP_SECONDS,))
        previous = db.execute("SELECT agent, title, state, pending, since FROM agent_reports WHERE source=? AND session=?",
                              (source, session)).fetchone()
        agent, old_title, old_state, old_pending, since = previous or (folder, "", None, None, now)
        state, pending = step(old_state, old_pending)
        if state is None:
            db.execute("DELETE FROM agent_reports WHERE source=? AND session=?", (source, session))
            return
        title = title or old_title or agent
        changed = state != old_state or pending != old_pending
        if state != old_state:
            since = now
        db.execute("""INSERT INTO agent_reports VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(source, session) DO UPDATE SET title=excluded.title, state=excluded.state,
            pending=excluded.pending, since=excluded.since, updated=excluded.updated""",
            (source, session, agent, title, state, pending, since, now))
        if log_alert and changed and state in ("attention", "complete", "failed"):
            agent_hub.add_alert(db, agent_hub.key(key, session, state, now), source, session, state, title, now)


def record_claude(db, payload, log_alert=True, now=None):
    event, session = payload.get("hook_event_name"), payload.get("session_id")
    if event not in CLAUDE_EVENTS or not isinstance(session, str) or not session:
        return
    if event == "PreToolUse" and payload.get("tool_name") not in CLAUDE_QUESTIONS.split("|"):
        return
    title = agent_hub.label(payload.get("session_title"), "") or claude_title(payload.get("transcript_path"))
    store(db, CLAUDE, "claude", session, payload, lambda state, pending: claude_state(payload, state, pending),
          title, log_alert, now)


def record_muse(db, payload, log_alert=True, now=None, top_session=None):
    """Muse Code sends Claude-shaped events. Its helpers have session IDs of their own.

    Muse keeps the first prompt as the title of a session, so the folder name is shown instead.
    """
    event, sender = payload.get("hook_event_name"), payload.get("session_id")
    if event not in MUSE_EVENTS or not isinstance(sender, str) or not sender:
        return
    if event == "PreToolUse" and payload.get("tool_name") != MUSE_QUESTIONS:
        return
    session = top_session or sender
    if session != sender:
        if event not in ("PreToolUse", "PermissionRequest", "PostToolBatch"):
            return  # A helper that starts or ends does not start or end the user's turn.
        payload = {**payload, "agent_id": sender}

    def step(state, pending):
        if session != sender and state not in ("working", "attention"):
            return state, pending  # A helper that outlives the turn must not reopen it.
        return claude_state(payload, state, pending)

    store(db, MUSE, "muse", session, payload, step, log_alert=log_alert, now=now)


def antigravity_state(payload, state, pending):
    """pending joins "own" or "helper", a wait found by sync_antigravity, and "background", a paused turn."""
    if payload["hookEventName"] == "PreInvocation":
        # The main agent goes on while its helper waits. sync_antigravity ends that wait.
        return ("attention", "helper") if (pending or "").startswith("helper") else ("working", None)
    reason = str(payload.get("terminationReason") or "")
    if reason == "USER_CANCELED":
        return "ready", None
    if reason == "ERROR" or reason.startswith("MAX_"):
        return "failed", None
    return ("working", "background") if payload.get("fullyIdle") is False else ("complete", None)


def record_antigravity(db, payload, log_alert=True, now=None):
    event, session = payload.get("hookEventName"), payload.get("conversationId")
    if event not in ANTIGRAVITY_EVENTS or not isinstance(session, str) or not session:
        return
    if payload.get("rootConversationId") not in (None, "", session):
        return  # A helper conversation belongs to its root's turn.
    folders = payload.get("workspacePaths")
    if isinstance(folders, list) and folders:
        payload = {**payload, "cwd": folders[0]}
    store(db, ANTIGRAVITY, "antigravity", session, payload,
          lambda state, pending: antigravity_state(payload, state, pending), log_alert=log_alert, now=now)


def antigravity_conversations(home):
    """Session key -> (title, idle, wait) from Antigravity's own databases, opened read-only.

    Its hooks do not cover approvals, questions or a cancelled turn. Only the title, the run status
    and the step status are read. The app and the CLI each keep a folder. wait is None, "own" or "helper".
    """
    found = {}
    for index in sorted(home.glob("antigravity*/conversation_summaries.db")):
        try:
            with closing(agent_hub.read_only(index)) as db:
                rows = db.execute("SELECT conversation_id, title, status, parent_conversation_id, not_fully_idle "
                                  "FROM conversation_summaries ORDER BY last_modified_time DESC LIMIT 60").fetchall()
        except (OSError, sqlite3.Error):
            continue
        busy = [(name, parent) for name, _, status, parent, _ in rows if status != ANTIGRAVITY_IDLE]
        for name, title, status, parent, background in rows:
            # The index also lists conversations of the other folder, whose status may be old.
            if parent or not (index.parent / "conversations" / f"{name}.db").is_file():
                continue
            waiting = {"own" if other == name else "helper" for other, owner in busy if name in (other, owner)
                       and antigravity_waiting(index.parent / "conversations" / f"{other}.db")}
            found[agent_hub.key("antigravity", name)] = (
                agent_hub.label(title, ""), status == ANTIGRAVITY_IDLE and not background and not waiting,
                max(waiting, default=None))
    return found


def antigravity_waiting(path):
    try:
        with closing(agent_hub.read_only(path)) as db:
            steps = db.execute("SELECT status FROM steps ORDER BY idx DESC LIMIT 8").fetchall()
    except (OSError, sqlite3.Error):
        return False
    return (ANTIGRAVITY_WAITING,) in steps


def sync_antigravity(db, home, log_alert=True, now=None):
    """Add what the hooks cannot tell to the turns that are still open."""
    now = time.time() if now is None else now
    rows = db.execute("SELECT session, title, state, pending, since, updated FROM agent_reports WHERE source=? "
                      "AND state IN ('working', 'attention')", (ANTIGRAVITY,)).fetchall()
    if not rows:
        return
    conversations = antigravity_conversations(home)
    for session, old_title, old_state, old_pending, since, updated in rows:
        if session not in conversations:
            continue
        title, idle, wait = conversations[session]
        title = title or old_title
        background = "background" if (old_pending or "").endswith("background") else None
        state, pending = "attention" if wait else "working", " ".join(filter(None, (wait, background))) or None
        if idle:
            # The status is written shortly after the hook runs, so give a new turn time to show up.
            state, pending = old_state, old_pending
            if now - updated > SETTLE_SECONDS:
                # Without a paused turn before it, only a cancelled turn ends without a Stop event.
                state, pending = "complete" if background else "ready", None
        # One long step sends no events. Stop trusting the status if it never ends, as after a crash.
        quiet = state == "working" and not idle and now - updated > REFRESH_SECONDS and now - since < ATTENTION_SECONDS
        if (title, state, pending) == (old_title, old_state, old_pending) and not quiet:
            continue
        with db:
            # A hook that arrived meanwhile is newer than what was read.
            changed = db.execute("""UPDATE agent_reports SET title=?, state=?, pending=?, since=?, updated=?
                WHERE source=? AND session=? AND updated=?""",
                (title, state, pending, since if state == old_state else now,
                 updated if state == old_state and not quiet else now, ANTIGRAVITY, session, updated)).rowcount
            if changed and log_alert and state != old_state and state in ("attention", "complete"):
                agent_hub.add_alert(db, agent_hub.key("antigravity", session, state, now), ANTIGRAVITY, session, state, title, now)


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
    parser.add_argument("source", choices=("claude", "claude-usage", "muse", "antigravity"))
    try:
        with redirect_stderr(io.StringIO()):
            options = parser.parse_args()
        payload = json.load(sys.stdin)
        if options.source == "claude-usage":
            usage.record_claude(options.state_dir, payload)
        elif isinstance(payload, dict):
            with closing(connect(options.state_dir)) as db:
                log_alert = agent_hub.enabled(options.state_dir)
                if options.source == "muse":
                    record_muse(db, payload, log_alert, top_session=os.environ.get("MUSE_SESSION_ID"))
                else:
                    {"claude": record_claude, "antigravity": record_antigravity}[options.source](db, payload, log_alert)
    except (Exception, SystemExit):
        pass  # A display problem must never affect the agent's turn. Print nothing: the tools read stdout.


if __name__ == "__main__":
    main()
