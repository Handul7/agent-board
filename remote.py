"""Local admin dashboard and separate authenticated display endpoint."""

import argparse
import base64
from contextlib import closing
import hashlib
import hmac
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import threading
import time
from urllib.parse import urlsplit

import access_jwt
import agent_hub
import agent_sources
import bridge
import button_mapping
import connection_log
import custom_art
import display_power
import firmware_update
import screen_layout
import touch_mapping
import usage
import weather
import wifi_setup


WEB = Path(__file__).with_name("dashboard")
ASSETS = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/portraits.js": ("portraits.js", "text/javascript; charset=utf-8"),
    "/ble-live.js": ("ble-live.js", "text/javascript; charset=utf-8"),
    "/i18n.js": ("i18n.js", "text/javascript; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/motion.js": ("motion.js", "text/javascript; charset=utf-8"),
    "/usage.js": ("usage.js", "text/javascript; charset=utf-8"),
    "/hub.js": ("hub.js", "text/javascript; charset=utf-8"),
    "/desk.js": ("desk.js", "text/javascript; charset=utf-8"),
    "/desk.css": ("desk.css", "text/css; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
    "/manifest.webmanifest": ("manifest.webmanifest", "application/manifest+json; charset=utf-8"),
    **{f"/{name}.png": (f"{name}.png", "image/png")
       for name in ("icon-192", "icon-512", "apple-touch-icon")},
    **{f"/{name.lower()}.png": (f"{name.lower()}.png", "image/png") for name in bridge.AVATAR_NAMES},
}
TOKEN = re.compile(r"[a-f0-9]{64}\Z")
BOARD_ONLINE_SECONDS = 22
PREVIEW_CARDS = [
    {"badge": 1, "name": "RODI", "state": "WORKING", "title": "ESP32 보드 연결 점검"},
    {"badge": 2, "name": "JARVIS", "state": "NEEDS YOU", "title": "확인이 필요한 작업"},
    {"badge": 3, "name": "DOTS", "state": "READY", "title": "외부 Wi-Fi 연결 준비"},
]


def demo_hub(now):
    """Sample tasks and connections. The dashboard translates the titles."""
    samples = (("OpenClaw", "ANNE", "보고서 발송", "attention", 240), ("Codex", "RODI", "영상 이미지 정리", "working", 60),
               ("Codex", "JARVIS", "문서 정리", "complete", 1500))
    tasks = [{"id": title, "source": source, "agent": agent, "title": title, "state": state, "time": now - age, "url": None}
             for source, agent, title, state, age in samples]
    alerts = [{"id": f"demo-{index}", "kind": task["state"], "source": task["source"], "session": task["id"],
               "title": task["title"], "time": task["time"], "seen": True}
              for index, task in enumerate(tasks) if task["state"] != "working"]
    hook = {"registered": 0, "total": 1, "lastSignal": None, "event": ""}
    sources = {name: dict(hook, state="setup") for name in ("Codex", *(source.name for source in agent_sources.SOURCES))}
    for task in tasks:
        sources[task["source"]].update(state="connected", registered=1, lastSignal=int(task["time"]), chatsAvailable=True)
    return {"enabled": True, "tasks": tasks, "counts": {"attention": 1, "working": 1, "complete": 1},
            "alerts": alerts, "unread": 0, "sources": sources}


class State:
    def __init__(self, state_dir, codex_root, demo):
        self.state_dir = state_dir
        self.codex_root = state_dir / "demo-codex" if demo else codex_root
        self.demo = demo
        self.started = time.time()
        state_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self.heartbeats = {}
        self.ble_heartbeats = {}
        self.previous_wifi = {} if demo else connection_log.last_responses(state_dir / "connection.log")
        self.cards_cache = {}
        self.packet_cache = {}
        self.portraits = {}

    def config(self):
        try:
            data = json.loads((self.state_dir / "remote.json").read_text())
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    def cards(self, board, selected):
        with self.lock:
            cached = self.cards_cache.get(board)
            if cached and cached[0] == selected and time.monotonic() - cached[1] < 1:
                return cached[2:]
            chats = bridge.local_chats(self.codex_root, include_titles=True)
            hub_enabled = agent_hub.enabled(self.state_dir)
            snaps = agent_sources.snapshots(self.state_dir)
            external = agent_sources.board_tasks(snaps)
            names = [*(chats or ()), *((session, title) for session, title, *_ in external)]
            with closing(bridge.database(self.state_dir)) as db:
                rows = bridge.live_state_rows(db)
                cards, focus = bridge.roster_cards(db, chats, selected, external, hub_enabled, rows)
                titles = bridge.card_titles(db, cards, names)
                sources = bridge.board_sources(db, cards, external)
                overview = bridge.board_overview(db, names, cards, rows, agent_sources.tasks(snaps))
            previous = self.portraits.get(board)
            if previous is None:
                try:
                    values = json.loads((self.state_dir / f"portraits-{board}.json").read_text())
                    previous = {int(key): int(value) for key, value in values.items()}
                except (OSError, ValueError, TypeError, AttributeError):
                    previous = {}
            assigned = bridge.assign_portraits(cards, previous)
            if assigned != previous:
                screen_layout.write_json(self.state_dir / f"portraits-{board}.json", assigned)
            self.portraits[board] = assigned
            data = [{
                "badge": badge, "name": bridge.AVATAR_NAMES[assigned[badge] - 1],
                "state": bridge.LABELS[status], "title": titles[badge], "source": sources[badge],
            } for badge, status in cards]
            self.cards_cache[board] = selected, time.monotonic(), cards, assigned, data, focus, overview
            return cards, assigned, data, focus, overview

    def packet(self, board, selected, buttons_version, display_version=0, touch_version=0,
               supports_priority=False, view_version=0, usage_version=0):
        with self.lock:
            supports_display = display_version > 0
            cards, portraits, data, focus, overview = self.cards(board, selected)
            focus_packet = focus if supports_priority else 0
            layout = screen_layout.load(self.state_dir, board)
            buttons = (button_mapping.for_device(button_mapping.load(self.state_dir, board), supports_display, buttons_version)
                       if buttons_version else None)
            touch = touch_mapping.load(self.state_dir, board) if touch_version else None
            power = display_power.load(self.state_dir, board) if supports_display else None
            manual = display_power.override(self.state_dir, board) if supports_display else None
            rotation = display_power.rotation_setting(self.state_dir, board) if display_version >= 3 else (0, 0)
            offset, _ = display_power.timezone()
            pair = display_power.pairing(self.state_dir, board).get("id") if supports_display else None
            art = custom_art.load(self.state_dir, board) if display_version >= 4 else None
            usage_frame = usage.encode(self.usage()) if usage_version else b""
            if usage_version >= 2:
                usage_frame += weather.encode(self.weather())
            identity = json.dumps([layout, buttons, touch, power, art, manual, offset if supports_display else None, pair, data,
                                   display_version, rotation, touch_version, focus_packet, overview if view_version else None,
                                   usage_frame.decode("ascii")],
                                  ensure_ascii=False).encode()
            key = '"' + hashlib.sha256(identity).hexdigest()[:32] + '"'
            cache_slot = board, buttons_version, display_version, touch_version, supports_priority, view_version, usage_version
            cached = self.packet_cache.get(cache_slot)
            if cached and cached[0] == key:
                return cached
            frames = [screen_layout.encode(layout)]
            if buttons is not None:
                frames.append(button_mapping.encode(buttons))
            if touch is not None:
                frames.append(touch_mapping.encode(touch, touch_version))
            if power is not None:
                frames.append(display_power.encode(power, offset, manual, version=display_version, rotation=rotation))
            if art is not None:
                frames.extend(custom_art.frame(slot, art.get(slot)) for slot in custom_art.SLOTS)
            if pair:
                frames.append(f"*{pair}\n".encode("ascii"))
            frames.append(bridge.encode_roster(cards, portraits, focus_packet))
            for card in data:
                bitmap = bridge.render_title(bridge.TITLE_RENDERER, card["title"])
                frames.append(f'^{card["badge"]}:'.encode("ascii") + bitmap + b"\n")
            if view_version:
                sources = {card["badge"]: card["source"] for card in data}
                frames.extend(frame for frame, _ in bridge.overview_frames(overview, sources))
            if usage_frame:
                frames.append(usage_frame)
            result = key, b"".join(frames)
            self.packet_cache[cache_slot] = result
            return result

    def usage(self):
        return usage.current(usage.demo(time.time())) if self.demo else usage.load(self.state_dir)

    def weather(self):
        return "3C" if self.demo else weather.current(self.state_dir)

    def status(self):
        with self.lock:
            config = self.config()
            tokens = config.get("tokens") or {}
            urls = config.get("origin", "")
            boards = {}
            for board in screen_layout.BOARDS:
                wifi = self.heartbeats.get(board, {})
                ble = self.ble_heartbeats.get(board, {})
                seen = ble if ble.get("time", 0) > wifi.get("time", 0) else wifi
                transport = "ble" if seen is ble and ble else "wifi"
                usb = self.usb_status(board)
                recent = bool(seen and time.time() - seen["time"] < (90 if transport == "ble" else BOARD_ONLINE_SECONDS))
                usb_recent = bool(usb and time.time() - usb["time"] < 8)
                active = usb if usb_recent else seen
                wifi_time = seen.get("time", self.previous_wifi.get(board, 0))
                usb_time = usb.get("time", 0)
                last_seen = max(wifi_time, usb_time)
                last_method = (transport if wifi_time >= usb_time else "usb") if last_seen else None
                cards = active.get("cards")
                overview = active.get("overview")
                if cards is None or overview is None:
                    _, _, current_cards, _, current_overview = self.cards(board, active.get("selected", 0))
                    if cards is None:
                        cards = current_cards
                    if overview is None:
                        overview = current_overview
                cache_slot = (board, seen.get("buttonsVersion", 0), seen.get("displayVersion", 0),
                              seen.get("touchVersion", 0), seen.get("supportsPriority", False),
                              seen.get("viewVersion", 0), seen.get("usageVersion", 0))
                revision = self.packet_cache.get(cache_slot, (None,))[0]
                layout = screen_layout.load(self.state_dir, board)
                buttons = button_mapping.load(self.state_dir, board)
                touch = touch_mapping.load(self.state_dir, board)
                power = display_power.load(self.state_dir, board)
                wifi_applied = recent and not usb_recent and revision is not None and seen.get("applied") == revision
                usb_active = usb_recent
                art = custom_art.load(self.state_dir, board)
                device_names = config.get("deviceNames") or {}
                device_name = device_names.get(board) if isinstance(device_names, dict) else None
                if not isinstance(device_name, str) or not re.fullmatch(r"[ -~]{1,28}", device_name):
                    device_name = None
                boards[board] = {
                    "name": device_name,
                    "method": "usb" if usb_recent else transport if recent else None,
                    "usbConnected": usb_recent,
                    "lastMethod": last_method, "lastSeen": last_seen or None,
                    "selected": active.get("selected"),
                    "rssi": seen.get("rssi") if recent else None,
                    "applied": bool((wifi_applied and seen.get("layout") == layout) or
                                    (usb_active and usb.get("layout") == layout)),
                    "buttonsApplied": bool((wifi_applied or usb_active) and active.get("buttons") == buttons),
                    "buttonsVersion": active.get("buttonsVersion", 0) if recent or usb_recent else 0,
                    "buttonsSaved": (self.state_dir / f"buttons-{board}.json").exists(),
                    "buttons": buttons,
                    "touch": touch,
                    "touchSaved": (self.state_dir / f"touch-{board}.json").exists(),
                    "touchApplied": bool(active.get("touchVersion", 0) >= 3 and
                                         (wifi_applied or usb_active) and active.get("touch") == touch),
                    "supportsTouch": bool(active.get("touchVersion") and (recent or usb_recent)),
                    "touchVersion": active.get("touchVersion", 0) if recent or usb_recent else 0,
                    "power": power,
                    "powerApplied": bool((wifi_applied and seen.get("power") == power) or
                                         (usb_active and usb.get("power") == power)),
                    "rotation": display_power.sync_rotation(self.state_dir, board, active.get("screen", {}) if recent or usb_recent else {}),
                    "powerSaved": (self.state_dir / f"power-{board}.json").exists(),
                    "screenOverride": display_power.override(self.state_dir, board),
                    "screen": active.get("screen", {}) if recent or usb_recent else {},
                    "supportsDisplay": bool(active.get("supportsDisplay") and (recent or usb_recent)),
                    "displayVersion": active.get("displayVersion", 0) if recent or usb_recent else 0,
                    "paired": bool(TOKEN.fullmatch(tokens.get(board, ""))),
                    "layout": layout,
                    "saved": (self.state_dir / f"layout-{board}.json").exists(),
                    "view": active.get("view", "agent") if recent or usb_recent else None,
                    "viewVersion": active.get("viewVersion", 0) if recent or usb_recent else 0,
                    "usageVersion": active.get("usageVersion", 0) if recent or usb_recent else 0,
                    "overview": overview if recent or usb_recent else None,
                    "art": art,
                    "firmware": firmware_update.status(self.state_dir, board, wifi),
                    "artUndo": sorted(custom_art.history(self.state_dir, board)),
                    "artApplied": bool(active.get("displayVersion", 0) >= 4 and
                                       (wifi_applied or usb_active) and active.get("art") == art),
                    "hasTasks": bool(cards),
                    "cards": cards or ([{
                        "badge": 0, "name": "DOTS", "state": "READY", "title": "표시할 채팅 없음",
                    }] if recent or usb_recent else PREVIEW_CARDS),
                    "example": not (recent or usb_recent),
                }
            return {
                "host": "연결됨", "hostName": config.get("hostLabel") or os.uname().nodename,
                "demo": self.demo,
                "origin": urls, "adminOrigin": config.get("cloudflareOrigin") or config.get("adminOrigin", ""),
                "adminAuth": cloudflare_mode(config),
                "boards": boards, "now": time.time(), "timezone": display_power.timezone()[1],
                "usage": self.usage(), "weather": self.weather(),
                "hub": self.hub(boards["square"]["cards"]),
            }

    def hub(self, board_cards):
        if self.demo:
            return demo_hub(self.started)
        if not agent_hub.enabled(self.state_dir):
            return {"enabled": False}
        links = {}
        chats = bridge.local_chats(self.codex_root, include_titles=True, links=links)
        titles = dict(chats or ())
        with closing(bridge.database(self.state_dir)) as db:
            rows = bridge.live_state_rows(db)
            active = {session: state for session, state, _ in rows}
            updated = {session: at for session, _, at in rows}
            badges = dict(db.execute("SELECT session,badge FROM avatars"))
            alerts, unread, completed = agent_hub.inbox(db, titles)
            codex_connection = bridge.codex_connection(db, self.codex_root, chats is not None)
        for alert in alerts:
            if alert["source"] == "Codex" and alert["session"] in links:
                alert["url"] = links[alert["session"]]
        portraits = {card["badge"]: card["name"] for card in board_cards}
        states = {bridge.WORKING: "working", bridge.ATTENTION: "attention", bridge.COMPLETE: "complete"}
        sessions = dict.fromkeys([*active, *(titles.keys())])
        codex = [{"id": session, "source": "Codex", "agent": portraits.get(badges.get(session), "Codex"),
                  "title": agent_hub.label(titles.get(session), "Codex 작업"),
                  "state": states.get(active.get(session), "ready"), "time": updated.get(session, 0),
                  "url": links.get(session)}
                 for session in sessions]
        snaps = agent_sources.snapshots(self.state_dir)
        tasks = [*codex, *agent_sources.tasks(snaps)]
        tasks.sort(key=agent_hub.task_order)
        counts = {kind: sum(task["state"] == kind for task in tasks) for kind in ("attention", "working")}
        counts["complete"] = completed
        active_tasks = [task for task in tasks if task["state"] != "ready"]
        idle_codex = [task for task in codex if task["state"] == "ready"][:5]
        idle_external = {}
        active_agents = {(task["source"], task["agent"]) for task in active_tasks if task["source"] != "Codex"}
        for task in tasks:
            agent = task["source"], task["agent"]
            if task["source"] != "Codex" and task["state"] == "ready" and agent not in active_agents:
                idle_external.setdefault(agent, task)
        visible = [*active_tasks[:40], *idle_codex, *list(idle_external.values())[:5]]
        return {"enabled": True, "tasks": visible, "counts": counts, "alerts": alerts, "unread": unread,
                "sources": {"Codex": codex_connection, **agent_sources.connections(self.state_dir, snaps)}}

    def usb_status(self, board):
        try:
            path = "usb-board.json" if board == "square" else f"usb-board-{board}.json"
            raw = json.loads((self.state_dir / path).read_text())
            return {"time": float(raw["time"]), "selected": int(raw["selected"]),
                    "layout": raw.get("layout"), "buttons": raw.get("buttons"), "cards": raw.get("cards"),
                    "touch": raw.get("touch"), "touchVersion": raw.get("touchVersion", int(bool(raw.get("supportsTouch")))),
                    "power": raw.get("power"), "art": raw.get("art", {}), "screen": raw.get("screen", {}),
                    "supportsDisplay": raw.get("supportsDisplay", False), "displayVersion": raw.get("displayVersion", 0),
                    "buttonsVersion": raw.get("buttonsVersion", 0), "viewVersion": raw.get("viewVersion", 0),
                    "usageVersion": raw.get("usageVersion", 0),
                    "view": raw.get("view", "agent"), "overview": raw.get("overview")}
        except (OSError, ValueError, TypeError, KeyError):
            return {}


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, port, handler, state, idle_seconds=6):
        super().__init__(("127.0.0.1", port), handler)
        self.state = state
        self.idle_seconds = idle_seconds

    def get_request(self):
        connection, address = super().get_request()
        connection.settimeout(self.idle_seconds)
        return connection, address


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        return

    def send(self, status, body=b"", content_type="text/plain; charset=utf-8", headers=()):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        if status != 304:
            self.send_header("Content-Length", str(len(body)))
        for name, value in headers:
            self.send_header(name, value)
        self.end_headers()
        if body:
            self.wfile.write(body)

    def send_json(self, status, value):
        self.send(status, json.dumps(value, ensure_ascii=False).encode(), "application/json; charset=utf-8")


class Admin(Handler):
    allow_local_setup = True

    def request_origin(self):
        port = self.server.server_port
        host = self.headers.get("Host")
        if host in {f"127.0.0.1:{port}", f"localhost:{port}"}:
            return f"http://{host}"

    def do_GET(self):
        if not self.request_origin():
            self.send(403)
        elif self.path == "/api/status":
            try:
                self.send_json(200, self.server.state.status())
            except (OSError, sqlite3.Error):
                self.send_json(503, {"error": "Codex 상태를 읽을 수 없습니다."})
        elif self.path in ASSETS:
            filename, content_type = ASSETS[self.path]
            data = (WEB / filename).read_bytes()
            headers = (("Content-Security-Policy", "default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'"),)
            self.send(200, data, content_type, headers)
        else:
            self.send(404)

    def upload_firmware(self, board):
        state = self.server.state
        if state.demo:
            self.send_json(403, {"error": "예시 화면에서는 펌웨어를 보낼 수 없어요."})
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            length = 0
        limit = firmware_update.SLOT_BYTES[board]
        if self.headers.get_content_type() != "application/octet-stream" or not 0 < length <= limit:
            self.send_json(400, {"error": "보드용 펌웨어 파일(.bin)을 선택해 주세요."})
            return
        image = self.rfile.read(length)
        try:
            info = firmware_update.stage_bytes(state.state_dir, board, image)
        except ValueError as error:
            self.send_json(400, {"error": str(error)})
            return
        except OSError:
            self.send_json(503, {"error": "펌웨어를 저장하지 못했어요."})
            return
        self.send_json(200, {"firmware": {"staged": info["md5"][:8], "size": info["size"]}})

    def do_POST(self):
        match = re.fullmatch(r"/api/(layout|buttons|touch|power|portrait|rotation|screen|pairing|wifi|wifi-bluetooth|wifi-scan|ble-live|firmware-clear)/(square|round)", self.path)
        origin = self.request_origin()
        if not origin or self.headers.get("Origin") != origin:
            self.send(403)
            return
        upload = re.fullmatch(r"/api/firmware/(square|round)", self.path)
        if upload:
            self.upload_firmware(upload[1])
            return
        if not match and self.path not in ("/api/alerts/read", "/api/hub-mode"):
            self.send(404)
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not (0 < length <= (8192 if match and match[1] == "portrait" else 4096)) or self.headers.get_content_type() != "application/json":
                raise ValueError("JSON 설정이 필요합니다.")
            setting = json.loads(self.rfile.read(length))
            state = self.server.state
            if self.path == "/api/alerts/read":
                with closing(bridge.database(state.state_dir)) as db:
                    agent_hub.mark_read(db, setting)
                self.send_json(200, {"ok": True})
                return
            if self.path == "/api/hub-mode":
                if not isinstance(setting, dict) or set(setting) != {"enabled"} or type(setting["enabled"]) is not bool:
                    raise ValueError("표시할 화면을 선택해 주세요.")
                with state.lock:
                    screen_layout.write_json(state.state_dir / "hub-mode.json", dict(setting, changedAt=time.time()))
                    state.cards_cache.clear()
                self.send_json(200, setting)
                return
            kind, board = match.groups()
            if kind == "firmware-clear":
                if setting != {}:
                    raise ValueError("보드만 선택해 주세요.")
                firmware_update.clear(state.state_dir, board)
                self.send_json(200, {"firmware": None})
                return
            if kind == "ble-live":
                if not self.allow_local_setup or state.demo:
                    self.send_json(403, {"error": "이 Mac의 Chrome에서 BLE 작업 전송을 사용하세요."})
                    return
                if not isinstance(setting, dict) or set(setting) != {"report"}:
                    raise ValueError("BLE 보드 응답을 확인하세요.")
                report = setting["report"]
                if (not isinstance(report, dict) or type(report.get("version")) is not int or
                        report["version"] != 1 or report.get("model") != board or
                        type(report.get("selected")) is not int or not 0 <= report["selected"] <= 0xFFFFFFFF or
                        type(report.get("view")) is not int or not 0 <= report["view"] <= 5 or
                        type(report.get("usb")) is not bool or not isinstance(report.get("screen"), str) or
                        not isinstance(report.get("revision"), str) or
                        not re.fullmatch(r"[a-f0-9]{32}|", report["revision"])):
                    raise ValueError("BLE 보드 응답을 확인하세요.")
                screen = display_power.device_report(report.get("screen", ""))
                if not screen:
                    raise ValueError("BLE 화면 응답을 확인하세요.")
                current = report.get("idle") is True  # Firmware with the idle clock.
                usage_version = 2 if current else int(report.get("usage") is True)
                buttons_version, touch_version = (4, 5) if current else (3, 4)
                with state.lock:
                    display_power.sync_rotation(state.state_dir, board, screen)
                    revision, packet = state.packet(board, report["selected"], buttons_version, 4, touch_version,
                                                    True, 2, usage_version)
                    applied = report["revision"] == revision.strip('"')
                    if report["revision"] and not report.get("usb"):
                        state.ble_heartbeats[board] = {
                            "time": time.time(), "selected": report["selected"], "rssi": None,
                            "applied": revision if applied else "",
                            "layout": screen_layout.load(state.state_dir, board),
                            "buttons": button_mapping.load(state.state_dir, board), "buttonsVersion": buttons_version,
                            "supportsPriority": True, "touch": touch_mapping.load(state.state_dir, board),
                            "touchVersion": touch_version, "supportsDisplay": True, "displayVersion": 4,
                            "power": display_power.load(state.state_dir, board),
                            "art": custom_art.load(state.state_dir, board), "screen": screen,
                            "view": "focus" if report["view"] == 0 and report.get("focus") is True else
                                    ("home", "agent", "alerts", "connection", "wifi", "pairing")[report["view"]],
                            "viewVersion": 2, "usageVersion": usage_version,
                        }
                    if not applied:
                        line = packet.index(b"\n") + 1
                        packet = packet[:line] + f"[{int(time.time())}\n".encode("ascii") + packet[line:]
                    self.send_json(200, {
                        "revision": revision.strip('"'), "applied": applied,
                        "packet": None if applied or report.get("usb") else base64.b64encode(packet).decode("ascii"),
                        "usb": bool(report.get("usb")),
                    })
                return
            if kind in ("wifi", "wifi-bluetooth", "wifi-scan"):
                if not self.allow_local_setup or state.demo:
                    self.send_json(403, {"error": "이 Mac의 로컬 대시보드에서 Wi-Fi를 등록해 주세요."})
                    return
                try:
                    if kind == "wifi-scan":
                        if setting != {}:
                            raise ValueError("보드만 선택해 주세요.")
                        self.send_json(200, {"networks": wifi_setup.scan(board)})
                        return
                    if kind == "wifi-bluetooth":
                        packet = wifi_setup.make_packet(state.config(), board, setting)
                        self.send_json(200, {"packet": base64.b64encode(packet).decode("ascii")})
                        return
                    wifi_setup.provision(state.config(), board, setting)
                except wifi_setup.BoardUnavailable as error:
                    self.send_json(409, {"error": str(error)})
                    return
                except (OSError, subprocess.SubprocessError, ImportError):
                    self.send_json(503, {"error": "USB 보드와 통신하지 못했어요. 케이블을 확인해 주세요."})
                    return
                self.send_json(200, {"ok": True})
                return
            with state.lock:
                if kind == "pairing":
                    if setting != {} or not state.status()["boards"][board]["supportsDisplay"]:
                        raise ValueError("연결된 에이전트 보드에서 페어링 모드를 열 수 있어요.")
                    setting = display_power.request_pairing(state.state_dir, board)
                elif kind == "portrait":
                    setting = custom_art.save(state.state_dir, board, setting)
                elif kind == "rotation":
                    setting = display_power.save_rotation(state.state_dir, board, setting)
                elif kind == "screen":
                    if (not isinstance(setting, dict) or set(setting) != {"on"} or
                            type(setting["on"]) is not bool):
                        raise ValueError("화면 켜기 또는 끄기를 선택하세요.")
                    setting = display_power.toggle(state.state_dir, board, setting["on"])
                elif kind == "touch":
                    setting = touch_mapping.save(state.state_dir, board, setting)
                else:
                    options = {"layout": screen_layout, "buttons": button_mapping, "power": display_power}
                    options[kind].save(state.state_dir, board, setting)
        except (ValueError, TypeError) as error:
            self.send_json(400, {"error": str(error)})
            return
        except (OSError, sqlite3.Error):
            self.send_json(503, {"error": "보드 설정을 저장할 수 없습니다."})
            return
        self.send_json(200, {kind: setting})


ACCESS_KEYS = access_jwt.KeySet()


def cloudflare_mode(config):
    """"verified" checks the Access JWT here; "legacy" trusts cloudflared's check only."""
    if not (config.get("cloudflareOrigin") and config.get("cloudflareUser")):
        return None
    try:
        access_jwt.team_domain(config.get("cloudflareTeam"))
        if access_jwt.valid_aud(config.get("cloudflareAud")):
            return "verified"
    except ValueError:
        pass
    return "legacy"


class ExternalAdmin(Admin):
    allow_local_setup = False

    def cloudflare_origin(self, config):
        origin, user = config.get("cloudflareOrigin"), config.get("cloudflareUser")
        mode = cloudflare_mode(config)
        token = self.headers.get("Cf-Access-Jwt-Assertion")
        if not mode or not token or self.headers.get("Host") != urlsplit(origin).netloc:
            return None
        if mode == "verified":
            try:
                access_jwt.verify(token, config["cloudflareTeam"], config["cloudflareAud"], user, ACCESS_KEYS)
            except access_jwt.InvalidToken:
                return None
            return origin
        # Legacy setups without team/aud rely on cloudflared (access.required) to validate
        # the JWT. Tailscale Serve shares this listener and adds an identity header for
        # user-owned devices, so those requests cannot reuse this path. Register the team
        # and AUD (remote_setup.py cloudflare) to verify the signature here as well.
        if self.headers.get("Tailscale-User-Login") is not None:
            return None
        if self.headers.get("Cf-Access-Authenticated-User-Email", "").casefold() == user.casefold():
            return origin
        return None

    def request_origin(self):
        config = self.server.state.config()
        if self.headers.get("Cf-Access-Jwt-Assertion") is not None:
            return self.cloudflare_origin(config)
        user = config.get("adminUser")
        origin = config.get("adminOrigin")
        if user and origin and self.headers.get("Tailscale-User-Login", "").casefold() == user.casefold():
            return origin


class Device(Handler):
    # Keep-alive lets a board reuse one TLS session instead of a handshake per poll.
    protocol_version = "HTTP/1.1"

    def do_GET(self):
        match = re.fullmatch(r"/v1/board/(square|round)(/firmware)?", self.path)
        if not match:
            self.send(404)
            return
        state = self.server.state
        board = match[1]
        key = (state.config().get("tokens") or {}).get(board, "")
        supplied = self.headers.get("Authorization", "")
        if not isinstance(key, str) or not TOKEN.fullmatch(key) or not hmac.compare_digest(
            supplied.encode(), ("Bearer " + key).encode()
        ):
            self.send(401)
            return
        if match[2]:
            try:
                image = firmware_update.path(state.state_dir, board).read_bytes()
            except OSError:
                self.send(404)
                return
            self.send(200, image, "application/octet-stream")
            return
        try:
            selected = int(self.headers.get("X-Board-Selected", "0"))
            rssi = int(self.headers.get("X-Board-Rssi", "0"))
        except ValueError:
            self.send(400)
            return
        if not (0 <= selected <= 0xFFFFFFFF and -127 <= rssi <= 0):
            self.send(400)
            return
        applied = self.headers.get("If-None-Match", "")
        buttons_version = {"1": 1, "2": 2, "3": 3, "4": 4}.get(self.headers.get("X-Board-Buttons"), 0)
        supports_priority = self.headers.get("X-Board-Priority") == "1"
        touch_version = {"1": 1, "2": 2, "3": 3, "4": 4, "5": 5}.get(self.headers.get("X-Board-Touch"), 0)
        view_version = int(self.headers.get("X-Board-Views") == "1")
        if view_version and self.headers.get("X-Board-View-Hints") == "1":
            view_version = 2
        usage_version = {"1": 1, "2": 2}.get(self.headers.get("X-Board-Usage"), 0)
        reported_view = self.headers.get("X-Board-View", "agent")
        view = reported_view if view_version and reported_view in bridge.BOARD_VIEWS else "agent"
        if view == "home" and self.headers.get("X-Board-Focus") == "1":
            view = "focus"
        screen = display_power.device_report(self.headers.get("X-Board-Display", ""))
        supports_display = bool(screen)
        display_version = {"2": 2, "3": 3, "4": 4}.get(self.headers.get("X-Board-Display-Version"), 1) if supports_display else 0
        reported_firmware = self.headers.get("X-Board-Firmware")
        if reported_firmware is not None and not firmware_update.REPORT.fullmatch(reported_firmware):
            reported_firmware = None
        try:
            with state.lock:
                display_power.sync_rotation(state.state_dir, board, screen)
                revision, packet = state.packet(board, selected, buttons_version, display_version, touch_version,
                                                supports_priority, view_version, usage_version)
                state.heartbeats[board] = {
                    "time": time.time(), "selected": selected, "rssi": rssi,
                    "applied": applied if applied == revision else "",
                    "layout": screen_layout.load(state.state_dir, board),
                    "buttons": (button_mapping.for_device(button_mapping.load(state.state_dir, board),
                                                          supports_display, buttons_version)
                                if buttons_version else None),
                    "buttonsVersion": buttons_version,
                    "supportsPriority": supports_priority,
                    "touch": touch_mapping.load(state.state_dir, board) if touch_version else None,
                    "touchVersion": touch_version,
                    "supportsDisplay": supports_display,
                    "displayVersion": display_version,
                    "power": display_power.load(state.state_dir, board) if supports_display else None,
                    "art": custom_art.load(state.state_dir, board) if display_version >= 4 else None,
                    "screen": screen,
                    "link": connection_log.decode_link(self.headers.get("X-Board-Link")),
                    "firmware": reported_firmware,
                    "build": firmware_update.decode_build(self.headers.get("X-Board-Build")),
                    "net": firmware_update.decode_net(self.headers.get("X-Board-Net")),
                    "view": view,
                    "viewVersion": view_version,
                    "usageVersion": usage_version,
                }
        except (OSError, ValueError, sqlite3.Error, subprocess.SubprocessError):
            self.send(503)
            return
        headers = [("ETag", revision)]
        update = firmware_update.offer(state.state_dir, board, reported_firmware)
        if update:
            headers.append(("X-Firmware", update))
        self.send(304 if applied == revision else 200, b"" if applied == revision else packet, headers=headers)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--state-dir", type=Path, required=True)
    parser.add_argument("--codex-root", type=Path, default=Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex"))
    parser.add_argument("--admin-port", type=int, default=8787)
    parser.add_argument("--device-port", type=int, default=8788)
    parser.add_argument("--serve-port", type=int, default=8789)
    parser.add_argument("--demo", action="store_true")
    options = parser.parse_args()
    state = State(options.state_dir, options.codex_root, options.demo)
    stop = threading.Event()
    integration = threading.Thread(target=agent_sources.monitor, args=(state.state_dir, bridge.database, stop), daemon=True)
    with (Server(options.admin_port, Admin, state) as admin,
          # Boards poll every 3.5 s over a kept-alive connection through Tailscale Funnel.
          # Closing idle connections only well after that avoids racing the proxy's reuse.
          Server(options.device_port, Device, state, idle_seconds=65) as device,
          Server(options.serve_port, ExternalAdmin, state) as external):
        workers = [threading.Thread(target=service.serve_forever, daemon=True) for service in (device, external)]
        for thread in workers:
            thread.start()
        if not options.demo:
            integration.start()
            claude, antigravity = (next(source for source in agent_sources.HOOK_SOURCES if source.key == key)
                                   for key in ("claude", "antigravity"))
            collector = usage.Collector(
                state.state_dir, state.codex_root, lambda: antigravity.registered(state.state_dir),
                lambda: claude.registered(state.state_dir) and claude.snapshot(state.state_dir)["seen"])
            threading.Thread(target=collector.run, args=(stop,), daemon=True).start()
            threading.Thread(target=weather.Reader(state.state_dir).run, args=(stop,), daemon=True).start()
            diagnostics = connection_log.ConnectionLog(state.state_dir / "connection.log", BOARD_ONLINE_SECONDS)
            threading.Thread(target=diagnostics.run, args=(state, stop), daemon=True).start()
        print(f"Dashboard: http://127.0.0.1:{admin.server_port}", flush=True)
        try:
            admin.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            stop.set()
            for service in (device, external):
                service.shutdown()
            for thread in workers:
                thread.join()


if __name__ == "__main__":
    main()
