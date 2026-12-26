"""Remaining quota of the agent tools, from what the tools on this Mac already know.

Codex notes its limits in its session records. Claude Code hands them to its status line
(agent_reports.py) and answers `claude -p /usage`, and Antigravity answers `agy usage`.
No account or token is read here.
"""

from datetime import datetime, timedelta
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import time
from zoneinfo import ZoneInfo

import agent_hub
import screen_layout


FILE = "usage.json"
CLAUDE_FILE = "usage-claude.json"
GEMINI, CLAUDE, GPT = "Gemini", "Claude", "GPT"  # Through Antigravity, Claude Code and Codex.
TOOLS = CLAUDE, GEMINI, GPT  # Display order. The board shows three.
READ_SECONDS = 60
ANTIGRAVITY_SECONDS = 15 * 60  # `agy usage` takes seconds and asks Google, so only after new activity.
CLAUDE_SECONDS = 5 * 60  # `claude -p /usage` uses no tokens. Also only after new activity.
KEEP_SECONDS = 14 * 86400
CODEX_RECORDS = 12
TAIL_BYTES = 256 * 1024
DEMO = {GEMINI: ((300, 100, 0), (10080, 91, 120)), CLAUDE: ((300, 16, 1.2), (10080, 64, 98)),
        GPT: ((300, 72, 2.5), (10080, 58, 74))}


def number(value):
    return value if type(value) in (int, float) and math.isfinite(value) else None


def epoch(value):
    """Seconds since 1970 from a number or an ISO time. 0 when there is none."""
    if isinstance(value, str):
        try:
            return int(datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp())
        except ValueError:
            return 0
    return int(number(value) or 0)


def window(minutes, left, resets):
    return {"minutes": int(minutes), "left": min(100.0, max(0.0, float(left))), "resets": epoch(resets)}


def codex_windows(line):
    """(time, windows) of a Codex session record line, or None when it has no account limits."""
    record = json.loads(line)
    payload = record.get("payload") if isinstance(record, dict) else None
    limits = payload.get("rate_limits") if isinstance(payload, dict) else None
    if not isinstance(limits, dict) or limits.get("limit_id") not in (None, "codex"):
        return None  # Another limit_id is one model's own allowance.
    windows = []
    for slot, minutes in (("primary", 300), ("secondary", 10080)):
        entry = limits.get(slot)
        used = number(entry.get("used_percent")) if isinstance(entry, dict) else None
        if used is not None:
            windows.append(window(number(entry.get("window_minutes")) or minutes, 100 - used, entry.get("resets_at")))
    return (epoch(record.get("timestamp")), windows) if windows else None


def read_codex(root):
    records = []
    for path in (root / "sessions").rglob("*.jsonl"):
        try:
            records.append((path.stat().st_mtime, path))
        except OSError:
            pass
    for changed, path in sorted(records, reverse=True)[:CODEX_RECORDS]:
        try:
            with path.open("rb") as stream:
                stream.seek(0, 2)
                stream.seek(max(0, stream.tell() - TAIL_BYTES))
                lines = stream.read().split(b"\n")
        except OSError:
            continue
        for line in reversed(lines):
            if b'"rate_limits"' not in line:
                continue
            try:
                found = codex_windows(line)
            except (ValueError, OverflowError):
                continue
            if found:
                return {"time": found[0] or changed, "windows": found[1]}
    return None


def claude_windows(payload):
    """Limits in the JSON that Claude Code gives its status line. Only subscriptions have them."""
    limits = payload.get("rate_limits")
    windows = []
    for name, minutes in (("five_hour", 300), ("seven_day", 10080)):
        entry = limits.get(name) if isinstance(limits, dict) else None
        used = number(entry.get("used_percentage")) if isinstance(entry, dict) else None
        if used is not None:
            windows.append(window(minutes, 100 - used, entry.get("resets_at")))
    return windows


def record_claude(state_dir, payload, now=None):
    now = time.time() if now is None else now
    windows = claude_windows(payload)
    old = agent_hub.read_json(state_dir / CLAUDE_FILE)
    # The status line runs after every message.
    if windows and (old.get("windows") != windows or now - old.get("time", 0) >= READ_SECONDS):
        screen_layout.write_json(state_dir / CLAUDE_FILE, {"time": now, "windows": windows})


CLAUDE_LIMIT = re.compile(r"^Current (session|week \(all models\)): ([\d.]+)% used(?:.*\bresets (.+?) \(([\w/+-]+)\))?", re.M)


def claude_reset(text, zone, now):
    """Seconds since 1970 for "Jan 2, 2027 at 5pm", "Dec 27 at 12:30am" or "5pm". 0 when it reads otherwise."""
    try:
        here = datetime.fromtimestamp(now, ZoneInfo(zone))
        day, _, clock = text.rpartition(" at ")
        clock = datetime.strptime(clock.upper(), "%I:%M%p" if ":" in clock else "%I%p")
        if not day:
            found = here.replace(hour=clock.hour, minute=clock.minute, second=0, microsecond=0)
            return int((found if found > here else found + timedelta(days=1)).timestamp())
        dated = datetime.strptime(day if "," in day else f"{day}, {here.year}", "%b %d, %Y")
        found = datetime(dated.year, dated.month, dated.day, clock.hour, clock.minute, tzinfo=here.tzinfo)
        if "," not in day and found < here - timedelta(days=180):
            found = found.replace(year=found.year + 1)
        return int(found.timestamp())
    except (ValueError, KeyError, OSError):
        return 0


def claude_answer(text, now):
    return [window(300 if name == "session" else 10080, 100 - float(used), claude_reset(resets, zone, now) if resets else 0)
            for name, used, resets, zone in CLAUDE_LIMIT.findall(text)]


def find_cli(name):
    return shutil.which(name, path=os.pathsep.join(
        (str(Path.home() / ".local" / "bin"), "/opt/homebrew/bin", "/usr/local/bin")))


def read_claude(cli, now):
    # Without hooks, the question does not appear as a Claude Code task of its own.
    result = subprocess.run([cli, "-p", "/usage", "--output-format", "json", "--no-session-persistence",
                             "--settings", '{"disableAllHooks":true}'], stdin=subprocess.DEVNULL,
                            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=40, check=True, cwd=Path.home(),
                            env={**os.environ, "DISABLE_AUTOUPDATER": "1"})
    windows = claude_answer(json.loads(result.stdout)["result"], now)
    return {"time": now, "windows": windows} if windows else None


def antigravity_windows(answer):
    """The five-hour and weekly limit of the Gemini models. The other group is Antigravity's Claude and GPT."""
    tightest = {}
    for group in answer["command"]["data"]["groups"]:
        if "gemini" not in group["name"].lower():
            continue
        for bucket in group["buckets"]:
            minutes = {"5h": 300, "weekly": 10080}.get(bucket.get("window"))
            left = number(bucket.get("remaining_fraction"))
            if minutes and left is not None:
                entry = window(minutes, left * 100, bucket.get("reset_time"))
                if minutes not in tightest or entry["left"] < tightest[minutes]["left"]:
                    tightest[minutes] = entry
    return [tightest[minutes] for minutes in sorted(tightest)]


def read_antigravity(cli):
    result = subprocess.run([cli, "usage", "--json"], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                            stderr=subprocess.DEVNULL, timeout=40, check=True, cwd=Path.home())
    windows = antigravity_windows(json.loads(result.stdout))
    return {"time": time.time(), "windows": windows} if windows else None


def antigravity_activity(root):
    """When an Antigravity conversation last changed."""
    latest = 0
    for path in root.glob("antigravity*/conversations/*"):
        try:
            latest = max(latest, path.stat().st_mtime)
        except OSError:
            pass
    return latest


class Collector:
    def __init__(self, state_dir, codex_root, antigravity_connected, claude_seen=lambda: 0):
        self.state_dir = state_dir
        self.codex_root = codex_root
        self.antigravity_connected = antigravity_connected
        self.antigravity_asked = 0
        self.claude_seen = claude_seen  # When Claude Code last reported something, or 0.
        self.claude_asked = 0

    def antigravity(self, known, now):
        if now - self.antigravity_asked < ANTIGRAVITY_SECONDS or not self.antigravity_connected():
            return None
        if known and antigravity_activity(Path.home() / ".gemini") <= known.get("time", 0):
            return None
        cli = find_cli("agy")
        if not cli:
            return None
        self.antigravity_asked = now
        return read_antigravity(cli)

    def claude(self, known, now):
        """The status line exists only in a terminal, so ask when the desktop app was used."""
        latest = agent_hub.read_json(self.state_dir / CLAUDE_FILE)
        if latest.get("time", 0) <= (known or {}).get("time", 0):
            latest = None
        if now - self.claude_asked < CLAUDE_SECONDS or self.claude_seen() <= (latest or known or {}).get("time", 0):
            return latest
        cli = find_cli("claude")
        if not cli:
            return latest
        self.claude_asked = now
        try:
            return read_claude(cli, now) or latest
        except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
            return latest

    def collect(self, now=None):
        now = time.time() if now is None else now
        saved = agent_hub.read_json(self.state_dir / FILE)
        tools = dict(saved)
        for name, read in ((GPT, lambda: read_codex(self.codex_root)),
                           (CLAUDE, lambda: self.claude(saved.get(CLAUDE), now)),
                           (GEMINI, lambda: self.antigravity(saved.get(GEMINI), now))):
            try:
                found = read()
            except (OSError, ValueError, KeyError, TypeError, AttributeError, subprocess.SubprocessError):
                found = None  # Keep the last numbers; they carry their own time.
            if found:
                tools[name] = found
        if tools != saved:
            screen_layout.write_json(self.state_dir / FILE, tools)

    def run(self, stop):
        while not stop.is_set():
            try:
                self.collect()
            except Exception:
                pass  # Usage is a convenience and must not stop the console.
            stop.wait(READ_SECONDS)


def window_label(minutes):
    if 6 * 1440 <= minutes <= 8 * 1440:
        return "Week"
    if minutes >= 28 * 1440:
        return "Month"
    return f"{round(minutes / 1440)}d" if minutes >= 2880 else f"{max(1, round(minutes / 60))}h"


def demo(now):
    return {name: {"time": now, "windows": [window(minutes, left, now + hours * 3600 if hours else 0)
                                            for minutes, left, hours in windows]}
            for name, windows in DEMO.items()}


def current(saved, now=None):
    """Every tool in display order, without windows when nothing is known. Empty when no tool has numbers.

    A window whose reset has passed is full again.
    """
    now = time.time() if now is None else now
    tools = []
    for name in TOOLS:
        windows, read = [], 0
        entry = saved.get(name)
        try:
            if entry and now - entry["time"] <= KEEP_SECONDS:
                read = entry["time"]
                for item in entry["windows"]:
                    passed = 0 < item["resets"] <= now
                    windows.append({"label": window_label(item["minutes"]),
                                    "left": 100 if passed else round(item["left"]),
                                    "resets": 0 if passed else item["resets"]})
        except (KeyError, TypeError, ValueError):
            windows = []
        tools.append({"name": name, "windows": windows, "time": read})
    return tools if any(tool["windows"] for tool in tools) else []


def load(state_dir, now=None):
    return current(agent_hub.read_json(state_dir / FILE), now)


def tightest(tool):
    """The window that runs out first. The longer one decides a tie."""
    return min(reversed(tool["windows"]), key=lambda item: item["left"])


def encode(tools):
    """Board frame: name,percent left,reset time,window for each tool. A percent of - is not known."""
    parts = []
    for tool in tools:
        item = tightest(tool) if tool["windows"] else {"left": "-", "resets": 0, "label": "-"}
        parts.append(f'{tool["name"]},{item["left"]},{item["resets"]},{item["label"]}')
    return f"={';'.join(parts)}\n".encode("ascii")
