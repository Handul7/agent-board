"""Install Agent Board step by step: the dashboard, the agents and one board."""

import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request

import agent_sources
import firmware_update
import install
from terminal import ask, explain, pick, say


RELEASE = "https://github.com/Handul7/agent-board/releases/latest/download/"
TOOLS = install.INSTALL_DIR / "tools"
PACKAGES = "esptool==4.8.1", "pyserial==3.5"  # The last esptool series that runs on Apple's Python 3.9.
FLASH_BOARD = {"16MB": "square", "32MB": "round"}
NAMES = {"square": "ESP32-S3-Touch-AMOLED-2.16 (square, 사각형)", "round": "ESP32-S3-Touch-AMOLED-1.75C (round, 원형)"}
# Both partition schemes keep saved Wi-Fi in 0x9000–0xDFFF, so an update must not write there.
SAVED_SETTINGS = 0x9000, 0xE000
STATUS = "http://127.0.0.1:8787/api/status"
LIST_PORTS = ("from serial.tools import list_ports\n"
              "for p in list_ports.comports():\n"
              " if (p.vid, p.pid) == (0x303A, 0x1001) and p.serial_number: print(p.device)")


def tools_python():
    python = TOOLS / "bin" / "python3"
    ready = TOOLS / "packages.txt"
    wanted = "\n".join(PACKAGES)
    if not (python.exists() and ready.exists() and ready.read_text() == wanted):
        say("보드에 펌웨어를 올릴 도구를 받고 있어요.", "Downloading the tools that write the firmware.")
        subprocess.run([sys.executable, "-m", "venv", "--clear", str(TOOLS)], check=True)
        subprocess.run([str(python), "-m", "pip", "install", "--quiet", "--disable-pip-version-check", *PACKAGES], check=True)
        ready.write_text(wanted)
    return str(python)


def find_port(python):
    ports = subprocess.check_output([python, "-c", LIST_PORTS], text=True).split()
    if len(ports) > 1:
        raise RuntimeError(pick("보드를 하나만 연결해 주세요.", "Connect only one board."))
    return ports[0] if ports else None


def detect_board(output):
    """The two models have different flash sizes."""
    found = re.search(r"Detected flash size: (\w+)", output)
    return FLASH_BOARD.get(found.group(1)) if found and "ESP32-S3" in output else None


def download(name):
    try:
        with urllib.request.urlopen(RELEASE + name, timeout=60) as response:
            return response.read()
    except urllib.error.URLError as error:
        raise RuntimeError(pick("펌웨어를 내려받지 못했어요", "Could not download the firmware") + f": {error}") from None


def firmware(board):
    name = f"agent-board-{board}.bin"
    image = download(name)
    sums = dict(reversed(line.split()) for line in download("SHA256SUMS").decode("ascii").splitlines() if line.strip())
    if sums.get(name) != hashlib.sha256(image).hexdigest():
        raise RuntimeError(pick("펌웨어 파일이 손상됐어요. 다시 실행해 주세요.", "The firmware download is damaged. Run this again."))
    firmware_update.check(board, firmware_update.application(image))
    return image


def parts(image):
    """The image without the area that holds saved settings, as (offset, data)."""
    start, end = SAVED_SETTINGS
    return (0, image[:start]), (end, image[end:])


def flash(python, port, board, image):
    arguments = []
    for offset, data in parts(image):
        path = TOOLS / f"{board}-{offset:x}.bin"
        path.write_bytes(data)
        arguments += [hex(offset), str(path)]
    subprocess.run([python, "-m", "esptool", "--chip", "esp32s3", "--port", port, "--baud", "921600",
                    "write_flash", *arguments], check=True)


def release_port():
    """Our own USB bridges hold the port. The board installer starts the right one again."""
    stopped = []
    for label in (install.LABEL, install.ROUND_LABEL):
        target = f"gui/{os.getuid()}/{label}"
        if subprocess.run([install.LAUNCHCTL, "bootout", target], stdout=subprocess.DEVNULL,
                          stderr=subprocess.DEVNULL).returncode == 0:
            stopped.append(label)
    return stopped


def resume(labels):
    for label in labels:
        plist = Path.home() / "Library" / "LaunchAgents" / f"{label}.plist"
        if plist.is_file():
            subprocess.run([install.LAUNCHCTL, "bootstrap", f"gui/{os.getuid()}", str(plist)],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def setup_board():
    python = tools_python()
    port = find_port(python)
    if not port:
        say("연결된 보드가 없어요. USB 데이터 케이블로 연결하고 `python3 remote_setup.py board`를 실행하세요.",
            "No board found. Connect one with a USB data cable and run `python3 remote_setup.py board`.")
        return False
    stopped = release_port()
    try:
        probe = subprocess.run([python, "-m", "esptool", "--chip", "esp32s3", "--port", port, "flash_id"],
                               stdout=subprocess.PIPE, stderr=subprocess.STDOUT, universal_newlines=True)
        board = detect_board(probe.stdout)
        if not board:
            raise RuntimeError(pick("지원하는 보드인지 확인하지 못했어요. BOOT 버튼을 누른 채 USB를 다시 꽂고 실행해 보세요.",
                                "Could not identify a supported board. Hold BOOT while plugging in USB, then run this again."))
        say(f"찾은 보드: {NAMES[board]}", f"Found: {NAMES[board]}")
        if not ask("뒷면의 모델명과 같나요? 펌웨어를 올리면 지금 들어 있는 프로그램이 지워져요.",
                   "Does this match the name on the back? Writing the firmware replaces the program on the board."):
            return False
        flash(python, port, board, firmware(board))
        time.sleep(4)  # The board restarts and its USB port comes back.
        for attempt in range(10):
            port = find_port(python)
            if port:
                break
            time.sleep(1)
        else:
            raise RuntimeError(pick("보드를 다시 찾지 못했어요. USB를 뺐다 꽂고 실행해 주세요.",
                                "The board did not come back. Reconnect USB and run this again."))
        subprocess.run([python, str(Path(__file__).with_name("install.py")), "--apply", "--board", board,
                        "--board-port", port], check=True)
    finally:
        resume(stopped)
    say("보드 연결이 끝났어요.", "The board is connected.")
    return True


def connect_agents(connect):
    for source in agent_sources.HOOK_SOURCES:
        if source.settings.parent.is_dir() and not source.registered(install.STATE_DIR):
            if ask(f"{source.product} 상태도 보드에 표시할까요? 설정에 훅을 추가해요.",
                   f"Show {source.product} on the board? This adds hooks to its settings."):
                connect(source)


def console_status(attempts=1):
    """What the dashboard reports, or None. It needs a moment after a restart."""
    for attempt in range(attempts):
        try:
            with urllib.request.urlopen(STATUS, timeout=5) as response:
                return json.load(response)
        except (OSError, ValueError):
            if attempt + 1 < attempts:
                time.sleep(1)
    return None


def stage_latest(board):
    """Leave the released firmware for the board to fetch over Wi-Fi."""
    firmware_update.stage_bytes(install.STATE_DIR, board, firmware(board))
    say("보드가 Wi-Fi로 받아 설치하고 재시작해요. 전원을 연결해 두세요.",
        "The board fetches it over Wi-Fi, installs it and restarts. Keep it on power.")


def update_wifi_boards():
    """Offer the released firmware to boards that can fetch it themselves."""
    boards = (console_status(attempts=10) or {}).get("boards", {})
    for board, info in boards.items():
        if info.get("lastMethod") != "wifi" or not (info.get("firmware") or {}).get("supported"):
            continue
        image = firmware_update.application(firmware(board))
        staged = firmware_update.staged(install.STATE_DIR, board)
        if staged and staged["md5"] == hashlib.md5(image).hexdigest():
            say(f"{NAMES[board]}: 최신 펌웨어예요.", f"{NAMES[board]}: the firmware is up to date.")
        elif ask(f"{NAMES[board]}: 최신 펌웨어를 Wi-Fi로 보낼까요?", f"{NAMES[board]}: send the latest firmware over Wi-Fi?"):
            stage_latest(board)


def start(install_console, connect):
    say("1/3 대시보드를 설치해요.", "1/3 Installing the dashboard.")
    install_console()
    say("2/3 에이전트를 연결해요.", "2/3 Connecting your agents.")
    connect_agents(connect)
    say("3/3 보드를 연결해요.", "3/3 Connecting your board.")
    try:
        if not setup_board():
            update_wifi_boards()
    except (RuntimeError, ValueError, OSError, subprocess.CalledProcessError) as error:
        print(explain(error), file=sys.stderr)
        say("대시보드는 설치됐어요. 보드는 나중에 `python3 remote_setup.py board`로 연결하세요.",
            "The dashboard is installed. Connect the board later with `python3 remote_setup.py board`.")
    subprocess.run(["/usr/bin/open", "http://127.0.0.1:8787/"], check=False)
    say("설치가 끝났어요. 대시보드: http://127.0.0.1:8787/", "Done. Dashboard: http://127.0.0.1:8787/")
