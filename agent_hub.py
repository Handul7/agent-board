"""Read-only agent integrations and the Agent Board's durable alert inbox."""

from contextlib import closing
import hashlib
import json
import math
from pathlib import Path
import re
import sqlite3
import subprocess
import time

import screen_layout


GATEWAY = "ws://127.0.0.1:18789"
POLL_SECONDS = 5
FRESH_SECONDS = 25
RECENT_RESULT_SECONDS = 35
ALERT_RETENTION_SECONDS = 30 * 86400
ALERT_MAX_ROWS = 500
RESULT_STATES = {"done": "complete", "failed": "failed", "error": "failed", "timeout": "failed"}
PRIORITY = {"attention": 0, "working": 1, "failed": 2, "complete": 3, "ready": 4}
APPROVAL_METHODS = {"exec": "exec.approval.list", "plugin": "plugin.approval.list", "system": "openclaw.approval.list"}


def read_json(path):
    try:
        value = json.loads(path.read_text())
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}


def enabled(state_dir):
    return read_json(state_dir / "hub-mode.json").get("enabled", True) is True


def registration(state_dir):
    return read_json(state_dir / "openclaw-integration.json")


def key(*parts):
    return hashlib.sha256(json.dumps(parts, separators=(",", ":")).encode()).hexdigest()


def label(value, default, length=120):
    if isinstance(value, str):
        return " ".join("".join(" " if ord(c) < 32 or ord(c) == 127 else c for c in value).split())[:length] or default
    return default


def seconds(value):
    return value / 1000 if type(value) in (int, float) and math.isfinite(value) and value > 0 else 0


def task_order(task):
    state = task["state"]
    return PRIORITY[state], task["time"] if state == "attention" else -task["time"]


def init_alerts(db):
    db.execute("""CREATE TABLE IF NOT EXISTS hub_alerts (
        id TEXT PRIMARY KEY, source TEXT NOT NULL, session TEXT NOT NULL,
        kind TEXT NOT NULL, title TEXT NOT NULL, time REAL NOT NULL, seen INTEGER NOT NULL DEFAULT 0
    )""")


def add_alert(db, event_id, source, session, kind, title, at):
    inserted = db.execute("INSERT OR IGNORE INTO hub_alerts (id,source,session,kind,title,time) VALUES (?,?,?,?,?,?)",
                          (event_id, source, session, kind, title, at))
    if inserted.rowcount:
        prune_alerts(db)


def prune_alerts(db, now=None):
    cutoff = (time.time() if now is None else now) - ALERT_RETENTION_SECONDS
    db.execute("DELETE FROM hub_alerts WHERE seen=1 AND time<?", (cutoff,))
    db.execute(
        """DELETE FROM hub_alerts WHERE id NOT IN (
            SELECT id FROM hub_alerts ORDER BY seen ASC, time DESC, id DESC LIMIT ?
        )""",
        (ALERT_MAX_ROWS,),
    )


def inbox(db, titles):
    events = [
        {"id": event, "session": session, "source": source, "kind": kind, "title": title or titles.get(session) or "Codex 작업",
         "time": at, "seen": bool(seen)}
        for event, source, session, kind, title, at, seen in db.execute(
            "SELECT id,source,session,kind,title,time,seen FROM hub_alerts ORDER BY time DESC,id LIMIT 80"
        )
    ]
    midnight = time.mktime(time.strptime(time.strftime("%Y-%m-%d"), "%Y-%m-%d"))
    completed = db.execute("SELECT COUNT(*) FROM hub_alerts WHERE kind='complete' AND time>=?", (midnight,)).fetchone()[0]
    return events, sum(not event["seen"] for event in events), completed


def mark_read(db, value):
    if not isinstance(value, dict) or set(value) != {"ids"} or not isinstance(value["ids"], list):
        raise ValueError("알림을 선택해 주세요.")
    ids = value["ids"]
    if not 0 < len(ids) <= 80 or any(not isinstance(item, str) or not re.fullmatch(r"[a-f0-9]{64}", item) for item in ids):
        raise ValueError("알림을 확인할 수 없습니다.")
    with db:
        db.executemany("UPDATE hub_alerts SET seen=1 WHERE id=?", ((item,) for item in ids))
        prune_alerts(db)


class GatewayUnavailable(Exception):
    pass


def gateway_call(cli, method, params=None):
    try:
        result = subprocess.run(
            [cli, "gateway", "call", method, "--expect-url", GATEWAY, "--timeout", "3300",
             "--params", json.dumps(params or {}), "--json"],
            capture_output=True, timeout=5, check=False,
        )
        value = json.loads(result.stdout)
    except (OSError, ValueError, subprocess.TimeoutExpired) as error:
        raise GatewayUnavailable from error
    if result.returncode or (isinstance(value, dict) and value.get("ok") is False):
        raise GatewayUnavailable
    return value


def session_rows(value):
    if not isinstance(value, dict) or not isinstance(value.get("sessions"), list):
        raise GatewayUnavailable
    return [row for row in value["sessions"] if isinstance(row, dict) and not row.get("archived")]


def approval_rows(value):
    if not isinstance(value, list):
        raise GatewayUnavailable
    return [row for row in value if isinstance(row, dict) and isinstance(row.get("id"), str)]


def session_title(row, agent):
    explicit = label(row.get("label"), "")
    if explicit:
        return explicit
    if row.get("isMain"):
        return f"{agent} 기본 세션"
    name = label(row.get("displayName"), "")
    if name and not re.search(r"(?:^|\s)@|\bid\s*:|\bagent:", name, re.IGNORECASE):
        return name
    channel = label(row.get("channel"), "", 24).lower()
    channel_names = {"discord": "Discord", "telegram": "Telegram", "slack": "Slack", "whatsapp": "WhatsApp"}
    return f"{channel_names[channel]} 작업" if channel in channel_names else f"{agent} 작업"


def openclaw_tasks(sessions, approvals, now):
    tasks = {}
    results = []
    notices = []
    by_key = {}
    for row in sessions:
        session = row.get("key")
        if not isinstance(session, str) or not session:
            continue
        agent = label(row.get("agentId"), "main", 45)
        title = session_title(row, agent)
        ended = seconds(row.get("endedAt"))
        result = RESULT_STATES.get(row.get("status")) if isinstance(row.get("status"), str) else None
        active = row.get("hasActiveRun") is True or (row.get("hasActiveRun") is None and row.get("status") == "running")
        state = "working" if active else result if result and ended and now - ended < RECENT_RESULT_SECONDS else "ready"
        task_id = key("openclaw", agent, session)
        task = {"id": task_id, "agent": agent, "title": title, "state": state,
                "time": (seconds(row.get("startedAt")) if active else ended) or seconds(row.get("updatedAt"))}
        tasks[task_id] = task
        by_key[agent, session] = task_id
        if result and ended and not active:
            event_id = key("openclaw", result, task_id, row.get("lastRunId") or ended)
            results.append((event_id, "OpenClaw", task_id, result, title, ended))
    for kind, rows in approvals.items():
        for row in rows:
            request = row.get("request")
            if not isinstance(request, dict):
                request = {}
            expires = seconds(row.get("expiresAtMs"))
            if expires and expires <= now:
                continue
            session = request.get("sessionKey") or row.get("sessionKey")
            agent = label(request.get("agentId") or row.get("agentId"), "main", 45)
            task_id = by_key.get((agent, session)) if isinstance(session, str) else None
            if not task_id and isinstance(session, str):
                matches = [item for (_, session_key), item in by_key.items() if session_key == session]
                task_id = matches[0] if len(matches) == 1 else None
            event_id = key("openclaw", kind, row["id"])
            opened = seconds(row.get("createdAtMs")) or now
            title = tasks[task_id]["title"] if task_id else f"{agent} · 작업 승인 요청"
            if task_id:
                pending_since = min(tasks[task_id]["time"], opened) if tasks[task_id]["state"] == "attention" else opened
                tasks[task_id].update(state="attention", time=pending_since)
            else:
                task_id = event_id
                tasks[task_id] = {"id": task_id, "agent": agent, "title": title, "state": "attention", "time": opened}
            notices.append((event_id, "OpenClaw", task_id, "attention", title, opened))
    return list(tasks.values()), results, notices


def openclaw_snapshot(state_dir):
    stored = read_json(state_dir / "openclaw-board.json")
    fresh = time.time() - (stored.get("seen") or 0) < FRESH_SECONDS
    state = stored.get("connection") if fresh else "offline"
    return stored if state in ("connected", "partial") else {
        "connection": "offline", "tasks": [], "seen": stored.get("seen", 0),
    }


def sync_openclaw(state_dir, cli, open_db):
    previous = read_json(state_dir / "openclaw-board.json")
    start = time.time()
    sessions = session_rows(gateway_call(cli, "sessions.list", {
        "limit": 70, "ownerFirst": True, "includeLastMessage": False, "includeDerivedTitles": False,
    }))
    approvals = {}
    for kind, method in APPROVAL_METHODS.items():
        try:
            approvals[kind] = approval_rows(gateway_call(cli, method))
        except GatewayUnavailable:
            pass
    now = time.time()
    tasks, results, notices = openclaw_tasks(sessions, approvals, now)
    mode = read_json(state_dir / "hub-mode.json")
    if mode.get("enabled") is False:
        return
    cutoff = max(previous.get("activation") or start, mode.get("changedAt", 0), now - 86400)
    with closing(open_db(state_dir)) as db, db:
        for item in results + notices:
            if item[3] == "attention" or item[-1] >= cutoff:
                add_alert(db, *item)
        prune_alerts(db, now)
    screen_layout.write_json(state_dir / "openclaw-board.json", {
        "connection": "connected" if len(approvals) == len(APPROVAL_METHODS) else "partial",
        "seen": now, "activation": previous.get("activation") or start, "tasks": tasks,
        "approvalChecks": len(approvals),
    })


def monitor(state_dir, open_db, stop):
    while not stop.is_set():
        cli = registration(state_dir).get("cli")
        if enabled(state_dir) and isinstance(cli, str) and Path(cli).is_absolute():
            try:
                sync_openclaw(state_dir, cli, open_db)
            except (GatewayUnavailable, OSError, sqlite3.Error):
                # A short reconnect gap retains the last confirmed snapshot with its timestamp.
                pass
        stop.wait(POLL_SECONDS)


def board_tasks(state_dir, snapshot=None):
    if not enabled(state_dir):
        return []
    tasks = sorted((openclaw_snapshot(state_dir) if snapshot is None else snapshot)["tasks"], key=task_order)
    by_agent = {}
    for task in tasks:
        by_agent.setdefault(task["agent"], task)
    return [(key("openclaw-board", agent), f'OpenClaw · {task["title"]}', task["state"], task["time"])
            for agent, task in list(by_agent.items())[:2]]
