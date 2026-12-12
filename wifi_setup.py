"""Scan and provision a registered ESP32 over USB without storing Wi-Fi credentials."""
import base64
from contextlib import contextmanager
import os
from pathlib import Path
import plistlib
import re
import subprocess
import threading
import time
from urllib.parse import urlsplit

import bridge
import install

_lock = threading.Lock()
_board_token = re.compile(r"[a-f0-9]{64}\Z")


class BoardUnavailable(RuntimeError):
    pass


class BoardRejected(BoardUnavailable):
    pass


def make_packet(config, board, values):
    if board not in ("round", "square"):
        raise ValueError("보드 모델을 확인해 주세요.")
    if not isinstance(values, dict) or set(values) != {"ssid", "password"}:
        raise ValueError("Wi-Fi 이름과 비밀번호를 확인해 주세요.")
    if not all(isinstance(value, str) and "\0" not in value for value in values.values()):
        raise ValueError("Wi-Fi 이름과 비밀번호를 확인해 주세요.")
    ssid, password = (values[key].encode("utf-8") for key in ("ssid","password"))
    if not 1 <= len(ssid) <= 32 or len(password) > 64:
        raise ValueError("Wi-Fi 이름은 32바이트, 비밀번호는 64바이트까지 입력할 수 있어요.")

    url, token = _endpoint(config, board)
    fields = (base64.b64encode(ssid), base64.b64encode(password), base64.b64encode(url), token.encode("ascii"))
    return b"~" + b",".join(fields) + b"\n"


def _endpoint(config, board):
    if board not in ("round", "square"):
        raise ValueError("보드 모델을 확인해 주세요.")
    token = (config.get("tokens") or {}).get(board, "")
    origin = urlsplit(config.get("origin", ""))
    if (origin.scheme != "https" or not re.fullmatch(r"[a-z0-9.-]+\.ts\.net", origin.netloc)
            or origin.path not in ("", "/") or origin.query or origin.fragment or not _board_token.fullmatch(token)):
        raise BoardUnavailable("보드용 Tailscale HTTPS 주소를 먼저 설정해 주세요.")
    url = f"https://{origin.netloc}/v1/board/{board}".encode("ascii")
    if len(url) > 224:
        raise BoardUnavailable("보드용 Tailscale 주소가 너무 길어요.")
    return url, token


def update_endpoint(config, board, port=None):
    """Retain the board's SSID, password and token while moving its HTTPS host."""
    url, _ = _endpoint(config, board)
    with registered_connection(board, port) as connection:
        send_packet(connection, b"~URL," + base64.b64encode(url) + b"\n")


def update_token(board, token, port=None):
    """Store a rotated host token on the board, retaining its Wi-Fi network and URL."""
    if not _board_token.fullmatch(token or ""):
        raise ValueError("새 보드 토큰 형식을 확인해 주세요.")
    with registered_connection(board, port) as connection:
        try:
            send_packet(connection, b"~TOKEN," + token.encode("ascii") + b"\n")
        except BoardRejected:
            raise BoardRejected("보드가 새 토큰을 받지 못했어요. 펌웨어를 최신 버전으로 올리고, "
                                "Wi-Fi가 등록된 보드인지 확인해 주세요.") from None


def send_packet(connection, packet):
    connection.reset_input_buffer()
    connection.write(packet)
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        reply = connection.readline().strip()
        if reply == b"WIFI SAVED":
            return
        if reply == b"WIFI INVALID":
            raise BoardRejected("보드가 Wi-Fi 설정을 저장하지 못했어요.")
    raise BoardUnavailable("보드가 응답하지 않았어요. USB 연결을 확인해 주세요.")


@contextmanager
def registered_connection(board, port=None):
    import serial
    from serial.tools import list_ports

    if not _lock.acquire(blocking=False):
        raise BoardUnavailable("다른 보드의 Wi-Fi를 설정 중이에요. 잠시 뒤 다시 시도해 주세요.")
    try:
        label = install.ROUND_LABEL if board == "round" else install.LABEL
        plist = Path.home() / "Library/LaunchAgents" / f"{label}.plist"
        domain = f"gui/{os.getuid()}"
        target = f"{domain}/{label}"
        try:
            arguments = plistlib.loads(plist.read_bytes())["ProgramArguments"]
            serial_number = arguments[arguments.index("--device-serial")+1]
        except (OSError, KeyError, ValueError, IndexError, plistlib.InvalidFileException):
            raise BoardUnavailable("이 Mac에 USB로 등록된 보드를 먼저 연결해 주세요.") from None
        detected = bridge.paired_port(list_ports, serial_number)
        if not detected or (port is not None and port != detected):
            raise BoardUnavailable("선택한 보드를 이 Mac에 USB로 연결해 주세요.")

        ctl = install.LAUNCHCTL
        running = subprocess.run([ctl, "print", target], stdout=subprocess.DEVNULL,
                                 stderr=subprocess.DEVNULL, timeout=4).returncode == 0
        if running:
            subprocess.run([ctl, "bootout", target], capture_output=True, check=True, timeout=4)
        try:
            connection = serial.Serial(baudrate=115200, timeout=0.15, write_timeout=1, exclusive=True)
            connection.port = detected
            connection.dtr = connection.rts = False
            # LaunchAgent shutdown can return before the bridge releases its serial lock.
            deadline = time.monotonic() + 2
            while True:
                try:
                    connection.open()
                    break
                except serial.SerialException:
                    if time.monotonic() >= deadline:
                        raise
                    time.sleep(0.1)
            with connection:
                expected = b"BOARD " + board.upper().encode("ascii")
                if not any(bridge.apply_setting(connection, b"+", expected) for _ in range(3)):
                    raise BoardUnavailable("USB에 연결한 보드 모델을 확인해 주세요.")
                yield connection
        finally:
            if running:
                subprocess.run([ctl, "bootstrap", domain, str(plist)], capture_output=True, check=True, timeout=4)
    finally:
        _lock.release()


def provision(config, board, values, port=None):
    packet = make_packet(config, board, values)
    with registered_connection(board, port) as connection:
        send_packet(connection, packet)


def scan(board):
    with registered_connection(board) as connection:
        if not bridge.apply_setting(connection, b"W", b"WIFI SCAN STARTED"):
            raise BoardUnavailable("이 보드에서 USB 검색을 쓰려면 펌웨어 업데이트가 필요해요.")
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            connection.write(b"V")
            status = connection.readline().strip()
            if status == b"WIFI SCAN FAILED":
                raise BoardUnavailable("보드에서 주변 Wi-Fi 검색을 완료하지 못했어요. 다시 시도해 주세요.")
            complete = re.fullmatch(rb"WIFI SCAN OK (\d{1,2})", status)
            if complete:
                count = int(complete[1])
                if count > 16:
                    break
                networks = []
                for _ in range(count):
                    item = re.fullmatch(rb"WIFI AP ([01]) ((?:[0-9a-f]{2}){1,32})", connection.readline().strip())
                    if not item:
                        raise BoardUnavailable("보드의 검색 목록을 끝까지 받지 못했어요. 다시 시도해 주세요.")
                    try:
                        ssid = bytes.fromhex(item[2].decode("ascii")).decode("utf-8")
                    except UnicodeDecodeError:
                        continue
                    networks.append({"ssid": ssid, "secured": item[1] == b"1"})
                return networks
            time.sleep(0.23)
        raise BoardUnavailable("보드가 검색에 응답하지 않았어요. 다시 시도해 주세요.")
