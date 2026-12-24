"""Record board connectivity without logging credentials or task content."""

from datetime import datetime
from http.client import HTTPException
import json
import os
import re
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import urlopen


MAX_LOG_BYTES = 256 * 1024
RELAY_INTERVAL = 12
LINK_HEADER = re.compile(
    r"([a-f0-9]{8}),([0-9]{1,2}),([0-9]{1,10}),([0-9]{1,3}),([0-9]{1,10}),(-?[0-9]{1,3}),(-?[0-9]{1,5})"
)


def decode_link(value):
    match = LINK_HEADER.fullmatch(value or "")
    if not match:
        return None
    boot, reset, disconnects, wifi, failures, http, tls = match.groups()
    return {
        "boot": boot, "reset": int(reset), "wifi_disconnects": int(disconnects),
        "wifi_reason": int(wifi), "request_failures": int(failures),
        "http_error": int(http), "tls_error": int(tls),
    }


def timestamp(seconds):
    return datetime.fromtimestamp(seconds).astimezone().isoformat(timespec="seconds")


def last_responses(path):
    """Recover the last observed Wi-Fi response for the offline display after a host restart."""
    latest = {}
    for log in (path.with_suffix(".log.1"), path):
        try:
            with log.open(encoding="utf-8", errors="replace") as stream:
                for line in stream:
                    try:
                        record = json.loads(line)
                        board = record["board"]
                        if board not in ("square", "round"):
                            continue
                        seen = datetime.fromisoformat(record["last_response"]).timestamp()
                        latest[board] = max(latest.get(board, 0), seen)
                    except (ValueError, KeyError, TypeError, OverflowError, OSError):
                        continue
        except OSError:
            continue
    return latest


def check_relay(origin):
    if not origin:
        return "not_configured"
    try:
        url = urlsplit(origin)
    except ValueError:
        return "invalid_config"
    if url.scheme != "https" or not re.fullmatch(r"[a-z0-9.-]+\.ts\.net", url.netloc):
        return "invalid_config"
    try:
        with urlopen(f"https://{url.netloc}/v1/board/square", timeout=3) as result:
            return f"http_{result.status}"
    except HTTPError as error:
        # With no board credentials, a 401 is the expected response from this route.
        return "reachable" if error.code == 401 else f"http_{error.code}"
    except URLError as error:
        return type(error.reason).__name__
    except (HTTPException, OSError) as error:
        return type(error).__name__


class ConnectionLog:
    def __init__(self, path, online_seconds):
        self.path = path
        self.online_seconds = online_seconds
        self.previous = {}
        self.diagnostics = {}
        self.samples = {}
        self.relay = "unchecked"
        self.write_error = False

    def write(self, now, event, **fields):
        record = json.dumps({"time": timestamp(now), "event": event, **fields}, separators=(",", ":"))
        try:
            if self.path.exists() and self.path.stat().st_size >= MAX_LOG_BYTES:
                self.path.replace(self.path.with_suffix(".log.1"))
            fd = os.open(self.path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
            with os.fdopen(fd, "a", encoding="utf-8") as stream:
                stream.write(record + "\n")
            self.write_error = False
        except OSError:
            if not self.write_error:
                print("Agent Board: connection log could not be written", flush=True)
            self.write_error = True

    def sample(self, now, heartbeats):
        for board, heartbeat in heartbeats.items():
            seen = heartbeat["time"]
            screen_on = heartbeat.get("screen", {}).get("screenOn")
            online = now - seen < self.online_seconds
            was_online, was_on = self.previous.get(board, (False, None))
            fields = {
                "board": board, "last_response": timestamp(seen),
                "gap_seconds": round(now - seen, 1), "screen_on": screen_on,
                "rssi": heartbeat.get("rssi"), "relay": self.relay,
            }
            if online != was_online:
                self.write(now, "wifi_online" if online else "wifi_offline", **fields)
                self.samples[board] = now
            elif online and screen_on != was_on:
                self.write(now, "screen_changed", **fields)
                self.samples[board] = now
            elif online and now - self.samples.get(board, 0) >= 60:
                self.write(now, "wifi_sample", **fields)
                self.samples[board] = now
            self.previous[board] = (online, screen_on)
            diag = heartbeat.get("link")
            if diag and diag != self.diagnostics.get(board):
                self.write(now, "board_link", **fields, **diag)
                self.diagnostics[board] = diag

    def run(self, state, stop):
        self.write(time.time(), "host_started")
        next_probe = 0
        while not stop.is_set():
            with state.lock:
                heartbeats = state.heartbeats.copy()
            if time.monotonic() >= next_probe:
                relay = check_relay(state.config().get("origin"))
                if relay != self.relay:
                    self.write(time.time(), "relay_changed", relay=relay)
                    self.relay = relay
                next_probe = time.monotonic() + RELAY_INTERVAL
                with state.lock:
                    heartbeats = state.heartbeats.copy()
            self.sample(time.time(), heartbeats)
            stop.wait(2)
