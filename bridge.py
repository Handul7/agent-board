"""Send Codex lifecycle states to the paired ESP32 over USB."""

import argparse
import base64
from contextlib import closing
from functools import lru_cache
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import sqlite3
import subprocess
import sys
import time

import agent_hub
import agent_sources
import usage
import weather


# Matches install.STATE_DIR (install.py imports this module, so the path is repeated here).
DEFAULT_STATE_DIR = Path.home() / "Library" / "Application Support" / "CodexAgentScreen" / "state"
COMPLETE_SECONDS = 25
ACTIVE_SECONDS = 2 * 60 * 60
KEEPALIVE_SECONDS = 1.8
ROSTER_SIZE = 7
TITLE_BYTES = 416 // 8 * 72
TITLE_RENDERER = Path(__file__).with_name("render-title")
AVATAR_NAMES = ("RODI", "JARVIS", "YUL", "LUDWIG", "ANNE", "ARGOS", "DOTS")
READY, WORKING, ATTENTION, COMPLETE = range(1, 5)
LABELS = {READY: "READY", WORKING: "WORKING", ATTENTION: "NEEDS YOU", COMPLETE: "COMPLETE"}
EVENTS = (
    "UserPromptSubmit", "PreToolUse", "PermissionRequest", "PostToolUse",
    "Stop", "Interrupt", "SessionEnd",
)
ACK = re.compile(rb"ROSTER count=(\d+) chat=(\d+) state=([1-4]) taps=(\d+)(?: titles=(\d+))?(?: art=(\d+))?")
TITLE_ACK = re.compile(rb"TITLE chat=(\d+) bytes=(\d+)")
BOARD_VIEWS = frozenset(("home", "focus", "agent", "alerts", "connection", "wifi", "pairing"))
CHAT_ID = re.compile(r"[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}", re.IGNORECASE)


def database(state_dir):
    state_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    db = sqlite3.connect(state_dir / "states.sqlite3", timeout=0.6)
    db.execute("""CREATE TABLE IF NOT EXISTS states (
        session TEXT PRIMARY KEY, turn TEXT, state INTEGER NOT NULL,
        pending_tool TEXT, updated REAL NOT NULL
    )""")
    db.execute("""CREATE TABLE IF NOT EXISTS avatars (
        badge INTEGER PRIMARY KEY, session TEXT NOT NULL UNIQUE
    )""")
    db.execute("""CREATE TABLE IF NOT EXISTS codex_signal (
        id INTEGER PRIMARY KEY CHECK (id = 1), event TEXT NOT NULL, received REAL NOT NULL
    )""")
    agent_hub.init_alerts(db)
    return db


def identifier(value):
    if isinstance(value, str) and value:
        return hashlib.sha256(value.encode()).hexdigest()
    return None


def record(db, payload, log_alert=True):
    event = payload.get("hook_event_name")
    session = identifier(payload.get("session_id"))
    turn = identifier(payload.get("turn_id"))
    tool = identifier(payload.get("tool_name"))
    if event not in EVENTS or not session:
        return

    now = time.time()
    with db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("""INSERT INTO codex_signal VALUES (1, ?, ?)
            ON CONFLICT(id) DO UPDATE SET event=excluded.event, received=excluded.received""", (event, now))
        previous = db.execute(
            "SELECT turn, state, pending_tool, updated FROM states WHERE session = ?", (session,)
        ).fetchone()
        if event == "SessionEnd" and previous and previous[1] == COMPLETE:
            return  # Keep the completion animation visible after a short-lived CLI exits.
        if event == "SessionEnd" or event == "Interrupt":
            if not previous or not turn or not previous[0] or turn == previous[0]:
                db.execute("DELETE FROM states WHERE session = ?", (session,))
            return
        if event == "UserPromptSubmit":
            next_state, pending = WORKING, None
        elif previous and turn and previous[0] and turn != previous[0]:
            return  # Ignore a late tool or completion event from an older turn.
        elif event == "PermissionRequest":
            next_state, pending = ATTENTION, tool
        elif event == "Stop":
            next_state, pending = COMPLETE, None
        elif previous and previous[1] == ATTENTION and (
            event != "PostToolUse" or (previous[2] is not None and tool != previous[2])
        ):
            return
        elif previous and previous[1] == COMPLETE:
            return
        else:
            next_state, pending = WORKING, None

        turn = turn or (previous[0] if previous else None)
        updated = previous[3] if previous and previous[1] == next_state == ATTENTION else now
        db.execute("""INSERT INTO states VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(session) DO UPDATE SET turn=excluded.turn, state=excluded.state,
            pending_tool=excluded.pending_tool, updated=excluded.updated""",
            (session, turn, next_state, pending, updated),
        )
        if log_alert and event in ("PermissionRequest", "Stop"):
            request = identifier(payload.get("tool_use_id")) if event == "PermissionRequest" else None
            repeated = previous and previous[1] == next_state and (next_state != ATTENTION or previous[2] == pending)
            if request or not repeated:
                kind = "attention" if event == "PermissionRequest" else "complete"
                event_id = agent_hub.key("codex", session, kind, request or (turn if kind == "complete" else None) or now)
                agent_hub.add_alert(db, event_id, "Codex", session, kind, "", now)


def live_state_rows(db):
    now = time.time()
    with db:
        db.execute(
            "DELETE FROM states WHERE updated < ? OR (state = ? AND updated < ?)",
            (now - ACTIVE_SECONDS, COMPLETE, now - COMPLETE_SECONDS),
        )
        return db.execute("SELECT session, state, updated FROM states ORDER BY updated DESC").fetchall()


def live_states(db):
    return {session: state for session, state, _ in live_state_rows(db)}


def codex_connection(db, codex_root, chats_available):
    def board_hook(hook):
        if not isinstance(hook, dict) or not isinstance(hook.get("command"), str):
            return False
        try:
            parts = shlex.split(hook["command"])
            return len(parts) >= 3 and parts[-1] == "hook" and Path(parts[1]).resolve() == Path(__file__).resolve()
        except (OSError, RuntimeError, ValueError):
            return False

    config = agent_hub.read_json(codex_root / "hooks.json").get("hooks")
    groups_by_event = config if isinstance(config, dict) else {}
    registered = 0
    for event in EVENTS:
        groups = groups_by_event.get(event)
        if isinstance(groups, list) and any(
            isinstance(group, dict) and isinstance(group.get("hooks"), list) and any(map(board_hook, group["hooks"]))
            for group in groups
        ):
            registered += 1
    latest = db.execute("SELECT event, received FROM codex_signal WHERE id=1").fetchone()
    if latest:
        event, seen = latest
    else:
        event = None
        seen = db.execute("""SELECT max(
            coalesce((SELECT max(updated) FROM states), 0),
            coalesce((SELECT max(time) FROM hub_alerts WHERE source='Codex'), 0)
        )""").fetchone()[0]
    connection = ("setup" if not registered else "partial" if registered < len(EVENTS)
                  else "connected" if seen else "waiting")
    return {"state": connection, "registered": registered, "total": len(EVENTS),
            "lastSignal": seen, "event": event, "chatsAvailable": chats_available}


def current_state(db):
    states = live_states(db).values()
    return next((state for state in (ATTENTION, WORKING, COMPLETE) if state in states), READY)


def local_chats(codex_root, include_titles=False, links=None):
    # Read only the IDs and titles needed for the display.
    candidates = sorted(codex_root.glob("state_*.sqlite"), reverse=True)
    candidates += sorted((codex_root / "sqlite").glob("state_*.sqlite"), reverse=True)
    for path in candidates:
        try:
            with closing(agent_hub.read_only(path)) as db:
                cols = {col[1] for col in db.execute("PRAGMA table_info(threads)")}
                if not {"id", "archived", "source", "updated_at"}.issubset(cols):
                    continue
                names = [f"NULLIF({column}, '')" for column in ("name", "title") if column in cols]
                title = ", COALESCE(" + ", ".join(names + ["''"]) + ")" if include_titles and names else ", ''"
                started = next((column for column in ("created_at_ms", "created_at", "updated_at") if column in cols), "0")
                visible = ["archived = 0", "COALESCE(source, '') NOT LIKE '%\"subagent\"%'"]
                if "attached_thread_parent_id" in cols:
                    visible.append("attached_thread_parent_id IS NULL")
                if "thread_source" in cols:
                    visible.append("COALESCE(thread_source, '') NOT IN ('subagent', 'guardian_review')")
                recency = [key for key in ("recency_at_ms", "updated_at_ms") if key in cols]
                order = ", ".join(recency + ["updated_at * 1000", "0"])
                result = db.execute(
                    f"SELECT id{title}, {started} FROM threads WHERE {' AND '.join(visible)} "
                    f"ORDER BY COALESCE({order}) DESC, id"
                ).fetchall()
                if links is not None:
                    links.update((identifier(session), f"codex://threads/{session}")
                                 for session, *_ in result if isinstance(session, str) and CHAT_ID.fullmatch(session))
                return [(identifier(session), name or (untitled(at) if include_titles else name))
                        for session, name, at in result if session]
        except (OSError, sqlite3.Error):
            continue
    return None


def untitled(started):
    """Label for a chat that has no title yet, from when it started."""
    try:
        seconds = float(started)
    except (TypeError, ValueError):
        return "새 채팅"
    if seconds > 1e11:  # Milliseconds.
        seconds /= 1000
    if seconds < 1e9:
        return "새 채팅"
    return time.strftime("새 채팅 · %m/%d %H:%M", time.localtime(seconds))


def avatar_name(badge, portrait):
    return f"{AVATAR_NAMES[portrait - 1]} {badge:02d}"


def read_portraits(state_dir, board="square"):
    try:
        filename = "portraits.json" if board == "square" else f"portraits-usb-{board}.json"
        data = json.loads((state_dir / filename).read_text())
        return {int(badge): int(portrait) for badge, portrait in data.items()}
    except (OSError, ValueError, AttributeError, TypeError):
        return {}


def assign_portraits(cards, previous):
    assigned = {}
    free = set(range(1, len(AVATAR_NAMES) + 1))
    badges = sorted(badge for badge, _ in cards)
    for badge in badges:
        if previous.get(badge) in free:
            assigned[badge] = previous[badge]
            free.remove(assigned[badge])
    for badge in badges:
        if badge not in assigned:
            preferred = (badge - 1) % len(AVATAR_NAMES) + 1
            assigned[badge] = preferred if preferred in free else min(free)
            free.remove(assigned[badge])
    return assigned


def roster_cards(db, chats, selected_badge=0, external=(), auto_priority=False, rows=None):
    if rows is None:
        rows = live_state_rows(db)
    states = {session: state for session, state, _ in rows}
    native = list(dict.fromkeys(session for session, _ in chats)) if chats is not None else list(states)
    external_states = {"attention": ATTENTION, "working": WORKING, "failed": ATTENTION,
                       "complete": COMPLETE, "ready": READY}
    states.update((session, external_states[state]) for session, _, state, *_ in external)
    ranked = [session for session, *_ in external] + native
    priority = {ATTENTION: 0, WORKING: 1, COMPLETE: 2, READY: 3}
    pending = {}
    if auto_priority:
        pending.update((session, at) for session, state, at in rows if state == ATTENTION)
        pending.update((session, at) for session, _, state, at, *_ in external if state == "attention")
    ranked.sort(key=lambda session: (0, pending[session]) if session in pending
                else (1, priority[states.get(session, READY)]))
    known = dict(db.execute("SELECT session, badge FROM avatars"))
    roster = ranked[:ROSTER_SIZE]
    selected = next((session for session, badge in known.items() if badge == selected_badge), None)
    if selected in ranked and selected not in roster and roster[-1] not in pending:
        roster[-1] = selected
    with db:
        for session in roster:
            if session not in known:
                db.execute("INSERT OR IGNORE INTO avatars (session) VALUES (?)", (session,))
                known[session] = db.execute("SELECT badge FROM avatars WHERE session = ?", (session,)).fetchone()[0]
    focus = known[roster[0]] if roster and roster[0] in pending else 0
    return tuple((known[session], states.get(session, READY)) for session in roster), focus


def read_selection(state_dir, board="square"):
    try:
        filename = "selected.txt" if board == "square" else f"selected-{board}.txt"
        return int((state_dir / filename).read_text())
    except (OSError, ValueError):
        return 0


def list_cards(db, codex_root, state_dir):
    chats = local_chats(codex_root, include_titles=True)
    names = dict(chats or ())
    cards, _ = roster_cards(db, chats, read_selection(state_dir))
    portraits = assign_portraits(cards, read_portraits(state_dir))
    sessions = dict(db.execute("SELECT badge, session FROM avatars"))
    for badge, state in cards:
        title = names.get(sessions[badge], "")
        safe_title = "".join(" " if ord(c) < 32 or ord(c) == 127 else c for c in title)
        print(f"{avatar_name(badge, portraits[badge])}  {LABELS[state]:9}  {safe_title}")


def accept_hook(state_dir):
    try:
        payload = json.load(sys.stdin)
        if isinstance(payload, dict):
            with database(state_dir) as db:
                record(db, payload, log_alert=agent_hub.enabled(state_dir))
    except (OSError, ValueError, sqlite3.Error):
        pass  # Display updates must never affect the Codex turn.
    print("{}")


def paired_port(list_ports, device_serial):
    for port in list_ports.comports():
        if (port.vid, port.pid, port.serial_number) == (0x303A, 0x1001, device_serial):
            if port.device.startswith("/dev/cu."):
                return port.device
    return None


def encode_roster(cards, portraits=None, focus=0):
    entries = []
    for badge, state in cards:
        wire_state = "P" if badge == focus and state == ATTENTION else state
        portrait = f":{portraits[badge]}" if portraits is not None else ""
        entries.append(f"{badge}:{wire_state}{portrait}")
    return ("!" + ",".join(entries) + "\n").encode("ascii")


def board_sources(db, cards, external):
    outside = {item[0]: item[4] if len(item) > 4 else "OpenClaw" for item in external}
    sessions = dict(db.execute("SELECT badge, session FROM avatars"))
    return {badge: outside.get(sessions.get(badge), "Codex") for badge, _ in cards}


def board_overview(db, names, cards, rows, external_tasks):
    live = {session: (status, at) for session, status, at in rows}
    counts = {
        label: sum(status == value for status, _ in live.values())
        + sum(task["state"] == label for task in external_tasks)
        for label, value in (("working", WORKING), ("attention", ATTENTION), ("complete", COMPLETE))
    }
    # Count idle cards from the monitored roster. Archived or inactive chat history
    # may have hundreds of entries and should not look like running agents.
    counts["ready"] = sum(status == READY for _, status in cards)
    titles = dict(names)
    pending = [
        {"kind": "attention", "title": titles.get(session) or "Codex 승인 요청", "time": at}
        for session, (status, at) in live.items() if status == ATTENTION
    ]
    pending.extend({"kind": "attention", "title": task["title"], "time": task["time"]}
                   for task in external_tasks if task["state"] == "attention")
    pending.sort(key=lambda alert: alert["time"])
    recent = [
        {"kind": kind, "title": title or titles.get(session) or "Codex 작업", "time": at}
        for session, kind, title, at in db.execute(
            "SELECT session,kind,title,time FROM hub_alerts "
            "WHERE kind IN ('complete','failed') ORDER BY time DESC,id LIMIT 2"
        )
    ]
    return {**counts, "alerts": (pending + recent)[:2]}


def overview_frames(overview, sources):
    counts = ",".join(str(min(65535, overview[key])) for key in ("working", "ready", "attention", "complete"))
    providers = ",".join(f"{badge}:{source}" for badge, source in sources.items())
    yield f">{counts}{';' + providers if providers else ''}\n".encode("ascii"), b"VIEWS OK"
    kinds = {"attention": 3, "complete": 4, "failed": 5}
    for slot in (1, 2):
        frame = f"-{slot}\n".encode("ascii")
        if slot <= len(overview["alerts"]):
            alert = overview["alerts"][slot - 1]
            title = agent_hub.label(alert["title"], "알림", 62)
            bitmap = render_title(TITLE_RENDERER, title)
            frame = f"-{slot}:{kinds[alert['kind']]}:{int(alert['time'])}:".encode("ascii") + bitmap + b"\n"
        yield frame, b"ALERT OK"


def sync(connection, cards, portraits=None, focus=0):
    connection.reset_input_buffer()
    connection.write(encode_roster(cards, portraits, focus))
    states = dict(cards)
    deadline = time.monotonic() + 1.25
    while time.monotonic() < deadline:
        response = ACK.fullmatch(connection.readline().strip())
        if response:
            count, badge, state, taps = map(int, response.groups()[:4])
            titles = int(response[5]) if response[5] is not None else None
            art = int(response[6]) if response[6] is not None else None
            if (count == len(cards)
                and (states.get(badge) == state or (not cards and badge == 0 and state == READY))
                and (portraits is None or art == portraits.get(badge, 0))):
                return badge, state, taps, titles
    raise OSError("board did not acknowledge the chat roster")


def card_titles(db, cards, chats):
    names = dict(chats or ())
    sessions = dict(db.execute("SELECT badge, session FROM avatars"))
    return {
        badge: " ".join(names.get(sessions.get(badge), "").split())[:2048] or "제목 없음"
        for badge, _ in cards
    }


@lru_cache(maxsize=96)
def render_title(renderer, title):
    result = subprocess.run([str(renderer)], input=title.encode(), stdout=subprocess.PIPE,
                            stderr=subprocess.DEVNULL, check=True, timeout=3)
    if len(result.stdout) != TITLE_BYTES or not any(result.stdout):
        raise ValueError("invalid chat title bitmap")
    return base64.b64encode(result.stdout)


def send_title(connection, badge, payload):
    connection.write(f"^{badge}:".encode("ascii") + payload + b"\n")
    deadline = time.monotonic() + 1.5
    while time.monotonic() < deadline:
        response = TITLE_ACK.fullmatch(connection.readline().strip())
        if response and (int(response[1]), int(response[2])) == (badge, TITLE_BYTES):
            return
    raise OSError("board did not acknowledge a title bitmap")


def update_titles(connection, cards, wanted, cached, mask, renderer):
    sent = 0
    for slot, (badge, _) in enumerate(cards):
        if cached.get(badge) == wanted[badge] and mask & (1 << slot):
            continue
        try:
            payload = render_title(renderer, wanted[badge])
        except (OSError, ValueError, subprocess.SubprocessError):
            continue
        send_title(connection, badge, payload)
        cached[badge] = wanted[badge]
        sent += 1
    return sent


def log(message):
    print(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {message}", flush=True)


def apply_setting(connection, packet, confirmation, timeout=0.65):
    connection.reset_input_buffer()
    connection.write(packet)
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if connection.readline().strip() == confirmation:
            return True
    return False


def is_round_board(connection):
    # A native USB CDC port can drop the first command immediately after open.
    return any(apply_setting(connection, b"+", b"BOARD ROUND") for _ in range(3))


def read_screen(connection, decode):
    connection.reset_input_buffer()
    connection.write(b"}")
    deadline = time.monotonic() + 0.65
    while time.monotonic() < deadline:
        line = connection.readline().strip()
        if line.startswith(b"SCREEN "):
            return decode(line[7:].decode("ascii", "replace"))
    return {}


def read_version(connection, command, feature):
    connection.reset_input_buffer()
    connection.write(command)
    deadline = time.monotonic() + 0.65
    while time.monotonic() < deadline:
        line = connection.readline().strip()
        if line in tuple(feature + f" V{version}".encode("ascii") for version in range(1, 10)):
            return int(line[-1:])
    return 0


def read_board_view(connection):
    connection.reset_input_buffer()
    connection.write(b":?")
    deadline = time.monotonic() + 0.65
    focus = False
    while time.monotonic() < deadline:
        line = connection.readline().strip()
        if line == b"FOCUS 1":
            focus = True
        if line.startswith(b"VIEW "):
            view = line[5:].decode("ascii", "replace")
            if focus and view == "home":
                return "focus"
            return view if view in BOARD_VIEWS else "agent"
    return "agent"


def run(state_dir, device_serial, codex_root, board="square"):
    import serial
    from serial.tools import list_ports
    import button_mapping
    import display_power
    import custom_art
    import screen_layout
    import touch_mapping

    db = database(state_dir)
    connection = serial.Serial(
        baudrate=115200, timeout=0.16, write_timeout=0.5, exclusive=True
    )
    connection.dtr = False
    connection.rts = False
    suffix = "" if board == "square" else f"-{board}"
    selected = read_selection(state_dir, board)
    selection_file = state_dir / f"selected{suffix}.txt"
    portraits = read_portraits(state_dir, board)
    portrait_file = state_dir / ("portraits.json" if board == "square" else f"portraits-usb-{board}.json")
    last_cards = None
    last_focus = 0
    last_report = None
    last_index_read = 0
    chats = None
    last_packet = 0
    last_notice = None
    cached_titles = {}
    applied_layout = None
    applied_buttons = None
    buttons_version = None
    supports_priority = False
    touch_version = 0
    applied_touch = None
    display_version = 0
    view_version = 0
    usage_version = 0
    applied_usage = None
    applied_weather = None
    applied_overview = None
    applied_power = None
    applied_art = {}
    sent_pair = None
    last_clock = 0
    while True:
        try:
            if not connection.is_open:
                connection.port = paired_port(list_ports, device_serial)
                if not connection.port:
                    raise OSError("paired board is disconnected")
                connection.open()
                if board == "round" and not is_round_board(connection):
                    raise OSError("round board firmware did not identify itself")
                last_cards = None
                applied_layout = None
                applied_buttons = None
                buttons_version = None
                touch_version = 0
                applied_touch = None
                display_version = 0
                view_version = 0
                usage_version = 0
                applied_usage = None
                applied_weather = None
                applied_overview = None
                applied_power = None
                applied_art.clear()
                sent_pair = None
                last_clock = 0
                cached_titles.clear()
            now = time.monotonic()
            if now - last_index_read >= 2.0:
                current_chats = local_chats(codex_root, include_titles=True)
                if current_chats is not None:
                    chats = current_chats
                last_index_read = now
            hub_enabled = agent_hub.enabled(state_dir)
            snaps = agent_sources.snapshots(state_dir)
            external = agent_sources.board_tasks(snaps)
            rows = live_state_rows(db)
            cards, focus = roster_cards(db, chats, selected, external, hub_enabled, rows)
            new_portraits = assign_portraits(cards, portraits)
            if new_portraits != portraits:
                portraits = new_portraits
                portrait_file.write_text(json.dumps(portraits))
            if cards != last_cards or focus != last_focus or now - last_packet >= KEEPALIVE_SECONDS:
                wanted_layout = screen_layout.load(state_dir, board)
                if wanted_layout != applied_layout and apply_setting(
                    connection, screen_layout.encode(wanted_layout), b"LAYOUT OK"
                ):
                    applied_layout = wanted_layout
                if buttons_version is None:
                    buttons_version = read_version(connection, b"|", b"BUTTONS")
                    touch_version = read_version(connection, b";", b"TOUCH")
                    display_version = read_version(connection, b"]", b"DISPLAY")
                    view_version = read_version(connection, b":", b"VIEWS")
                    usage_version = read_version(connection, b"u", b"USAGE")
                    supports_priority = apply_setting(connection, b"(", b"PRIORITY V1")
                focus_packet = focus if supports_priority else 0
                badge, state, taps, mask = sync(connection, cards, portraits, focus_packet)
                wanted_buttons = button_mapping.for_device(button_mapping.load(state_dir, board),
                                                          display_version > 0, buttons_version)
                if buttons_version and wanted_buttons != applied_buttons and apply_setting(
                    connection, button_mapping.encode(wanted_buttons), b"BUTTONS OK"
                ):
                    applied_buttons = wanted_buttons
                if touch_version:
                    wanted_touch = touch_mapping.load(state_dir, board)
                    if wanted_touch != applied_touch and apply_setting(
                        connection, touch_mapping.encode(wanted_touch, touch_version), b"TOUCH OK"
                    ):
                        applied_touch = wanted_touch
                wanted_art = custom_art.load(state_dir, board) if display_version >= 4 else {}
                for slot in custom_art.SLOTS:
                    pixels = wanted_art.get(slot)
                    if pixels == applied_art.get(slot):
                        continue
                    if apply_setting(connection, custom_art.frame(slot, pixels), b"PORTRAIT OK", timeout=2.0):
                        if pixels is None:
                            applied_art.pop(slot, None)
                        else:
                            applied_art[slot] = pixels
                screen_report = {}
                if display_version:
                    if now - last_clock >= 30 and apply_setting(connection, f"[{int(time.time())}\n".encode(), b"CLOCK OK"):
                        last_clock = now
                    wanted_power = display_power.load(state_dir, board)
                    power_packet = display_power.encode(
                        wanted_power, display_power.timezone()[0], display_power.override(state_dir, board),
                        version=display_version, rotation=display_power.rotation_setting(state_dir, board),
                    )
                    if (not applied_power or power_packet != applied_power[0]) and apply_setting(
                        connection, power_packet, b"DISPLAY OK"
                    ):
                        applied_power = power_packet, wanted_power
                    request = display_power.pairing(state_dir, board)
                    if request and request["id"] != sent_pair and apply_setting(
                        connection, f"*{request['id']}\n".encode(), b"PAIR OK", timeout=3.0
                    ):
                        sent_pair = request["id"]
                    screen_report = read_screen(connection, display_power.device_report)
                names = [*(chats or ()), *((session, title) for session, title, *_ in external)]
                wanted = card_titles(db, cards, names)
                sources = board_sources(db, cards, external)
                overview = board_overview(db, names, cards, rows, agent_sources.tasks(snaps))
                if mask is not None:
                    cached_titles = {key: value for key, value in cached_titles.items() if key in wanted}
                    if update_titles(connection, cards, wanted, cached_titles, mask, TITLE_RENDERER):
                        badge, state, taps, mask = sync(connection, cards, portraits, focus_packet)
                        log(f"Board cached {mask.bit_count()} of {len(cards)} chat titles")
                if usage_version:
                    usage_frame = usage.encode(usage.load(state_dir))
                    if usage_frame != applied_usage and apply_setting(connection, usage_frame, b"USAGE OK"):
                        applied_usage = usage_frame
                if usage_version >= 2:
                    weather_frame = weather.encode(weather.current(state_dir))
                    if weather_frame != applied_weather and apply_setting(connection, weather_frame, b"WEATHER OK"):
                        applied_weather = weather_frame
                view = "agent"
                if view_version:
                    desired = overview, sources
                    if desired != applied_overview:
                        try:
                            frames = tuple(overview_frames(overview, sources))
                        except (OSError, ValueError, subprocess.SubprocessError):
                            frames = ()
                        if frames and all(apply_setting(connection, frame, ack, timeout=1.5) for frame, ack in frames):
                            applied_overview = desired
                    view = read_board_view(connection)
                screen_layout.write_json(state_dir / f"usb-board{suffix}.json", {
                    "selected": badge, "time": time.time(), "layout": applied_layout,
                    "buttons": applied_buttons, "buttonsVersion": buttons_version,
                    "touch": applied_touch, "supportsTouch": bool(touch_version), "touchVersion": touch_version,
                    "power": applied_power[1] if applied_power else None,
                    "art": applied_art,
                    "screen": screen_report,
                    "supportsDisplay": bool(display_version), "displayVersion": display_version,
                    "view": view, "viewVersion": view_version, "usageVersion": usage_version, "overview": (
                        applied_overview[0] if view_version and applied_overview else overview),
                    "cards": [{
                        "badge": card, "name": AVATAR_NAMES[portraits[card] - 1],
                        "state": LABELS[status], "title": wanted[card], "source": sources[card],
                    } for card, status in cards],
                })
                report = badge, state, taps
                if report != last_report or last_cards is None:
                    if badge:
                        log(f"Board selected {avatar_name(badge, portraits[badge])} · {LABELS[state]} ({len(cards)} chats, {taps} taps)")
                    else:
                        log("Board is connected; no chats to show")
                    last_report = report
                if badge != selected:
                    selected = badge
                    selection_file.write_text(str(badge))
                last_cards, last_focus = cards, focus
                last_packet = time.monotonic()
            last_notice = None
        except (OSError, sqlite3.Error) as error:
            connection.close()
            reason = str(error)
            if reason != last_notice:
                log(reason)
                last_notice = reason
            time.sleep(1.2)
            continue
        time.sleep(0.25)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--state-dir", type=Path, default=DEFAULT_STATE_DIR)
    parser.add_argument("--codex-root", type=Path,
                        default=Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex"))
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("hook")
    commands.add_parser("status")
    commands.add_parser("chats")
    driver = commands.add_parser("run")
    driver.add_argument("--device-serial", required=True)
    driver.add_argument("--board", choices=("square", "round"), default="square")
    options = parser.parse_args()
    if options.command == "hook":
        accept_hook(options.state_dir)
    elif options.command == "status":
        with database(options.state_dir) as db:
            print(LABELS[current_state(db)])
    elif options.command == "chats":
        with database(options.state_dir) as db:
            list_cards(db, options.codex_root, options.state_dir)
    else:
        run(options.state_dir, options.device_serial, options.codex_root, options.board)


if __name__ == "__main__":
    main()
