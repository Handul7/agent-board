"""Add the AgentScreen hooks and register the macOS USB bridge."""

import argparse
import json
import os
from pathlib import Path
import plistlib
import shlex
import shutil
import subprocess
import sys
import tempfile

import agent_hub
import agent_sources
import terminal
from bridge import EVENTS, is_round_board


LABEL = "com.local.codex-agent-screen"
ROUND_LABEL = f"{LABEL}-round"
LAUNCHCTL = "/bin/launchctl"
SCRIPT = Path(__file__).with_name("bridge.py").resolve()
TITLE_SOURCE = SCRIPT.with_name("render_title.swift")
INSTALL_DIR = Path.home() / "Library" / "Application Support" / "CodexAgentScreen"
STATE_DIR = INSTALL_DIR / "state"
RUNTIME = shutil.which("python3") or sys._base_executable
ARGUMENTS = [RUNTIME, str(INSTALL_DIR / SCRIPT.name), "--state-dir", str(STATE_DIR)]
COMMAND = shlex.join([*ARGUMENTS, "hook"])


def config_path():
    codex_config = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")
    return codex_config / "hooks.json"


def write_atomic(path, data, mode=0o600):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        temp = Path(stream.name)
        try:
            os.fchmod(stream.fileno(), mode)
            stream.write(data)
            stream.flush()
            os.replace(temp, path)
        finally:
            temp.unlink(missing_ok=True)


def install_hooks(destination):
    original = destination.read_bytes() if destination.exists() else b'{"hooks":{}}'
    config = json.loads(original)
    groups_by_event = config.setdefault("hooks", {})
    hook = {"type": "command", "command": COMMAND, "timeout": 2}
    added = []
    for event in EVENTS:
        groups = groups_by_event.setdefault(event, [])
        if any(
            candidate.get("command") == COMMAND
            for group in groups for candidate in group.get("hooks", [])
        ):
            continue
        groups.append({"hooks": [hook]})
        added.append(event)
    if not added:
        return []

    backup = STATE_DIR / "hooks.previous.json"
    if not backup.exists():
        write_atomic(backup, original)
    if destination.exists() and destination.read_bytes() != original:
        raise RuntimeError(terminal.pick("설정하는 동안 Codex 훅이 바뀌었어요. 다시 실행해 주세요.",
                                         "Codex hooks changed during setup. Run this again."))
    write_atomic(destination, (json.dumps(config, indent=2, ensure_ascii=False) + "\n").encode())
    return added


def is_codex_hook(hook):
    try:
        parts = shlex.split(hook["command"])
    except (KeyError, TypeError, ValueError, AttributeError):
        return False
    return len(parts) > 2 and parts[-1] == "hook" and parts[1] == str(INSTALL_DIR / SCRIPT.name)


def remove_hooks(destination):
    """Take only this app's hooks out of the Codex settings. Returns True if the file changed."""
    if not destination.is_file():
        return False
    config = json.loads(destination.read_bytes())
    events = config.get("hooks", {})
    changed = False
    for event in list(events):
        groups = []
        for group in events[event]:
            kept = [hook for hook in group.get("hooks", []) if not is_codex_hook(hook)]
            if len(kept) == len(group.get("hooks", [])):
                groups.append(group)
                continue
            changed = True
            if kept:
                groups.append({**group, "hooks": kept})
        if groups or not events[event]:
            events[event] = groups
        else:
            del events[event]
    if changed:
        write_atomic(destination, (json.dumps(config, indent=2, ensure_ascii=False) + "\n").encode())
    return changed


def report_command(source):
    return shlex.join([RUNTIME, str(INSTALL_DIR / "agent_reports.py"), "--state-dir", str(STATE_DIR), source])


def set_report_hooks(source, enabled=True):
    """Add or remove only this app's hooks in an agent tool's settings. Returns True if the file changed."""
    destination = source.settings if enabled else source.connected_settings(STATE_DIR)
    original = destination.read_bytes() if destination.exists() else b"{}"
    try:
        config = json.loads(original.strip() or b"{}")
        before = json.dumps(config, sort_keys=True)
        source.configure(config, report_command(source.key) if enabled else None)
    except (ValueError, TypeError, AttributeError) as error:
        raise RuntimeError(terminal.pick(f"{source.product} 설정 파일의 형식을 확인해 주세요: {destination}",
                                         f"Could not read the {source.product} settings: {destination}")) from error
    if json.dumps(config, sort_keys=True) == before:
        remember_settings(source.key, destination if enabled else None)
        return False
    backup = STATE_DIR / f"{source.key}-settings.previous.json"
    if not backup.exists():
        write_atomic(backup, original)
    if destination.exists() and destination.read_bytes() != original:
        raise RuntimeError(terminal.pick(f"설정하는 동안 {source.product} 설정이 바뀌었어요. 다시 실행해 주세요.",
                                         f"The {source.product} settings changed during setup. Run this again."))
    mode = destination.stat().st_mode & 0o777 if destination.exists() else 0o600
    write_atomic(destination, (json.dumps(config, indent=2, ensure_ascii=False) + "\n").encode(), mode)
    remember_settings(source.key, destination if enabled else None)
    return True


def remember_settings(key, path):
    """Tell the servers which settings file is connected. A path of None forgets it."""
    file = STATE_DIR / agent_sources.SETTINGS_FILE
    saved = agent_hub.read_json(file)
    known = {name: value for name, value in saved.items() if name != key}
    if path:
        known[key] = str(path.absolute())
    if known != saved:
        write_atomic(file, (json.dumps(known) + "\n").encode())


def service(domain, plist_file, label):
    target = f"{domain}/{label}"
    loaded = subprocess.run(
        [LAUNCHCTL, "print", target], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
    ).returncode == 0
    command = ["kickstart", "-k", target] if loaded else ["bootstrap", domain, str(plist_file)]
    subprocess.run([LAUNCHCTL, *command], check=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--board-port", help="USB device path. Optional when exactly one ESP32 is attached.")
    parser.add_argument("--board", choices=("square", "round"), default="square")
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    label = ROUND_LABEL if args.board == "round" else LABEL
    log_suffix = "-round" if args.board == "round" else ""
    if not args.apply:
        print(f"Add {', '.join(EVENTS)} to {config_path()}")
        print(f"Hook command: {COMMAND}")
        print(f"LaunchAgent: {label}; USB port to pair: {args.board_port or 'auto'}")
        return

    import serial
    from importlib.metadata import distribution
    from serial.tools import list_ports

    ports = [
        port for port in list_ports.comports()
        if (not args.board_port or port.device == args.board_port) and (port.vid, port.pid) == (0x303A, 0x1001)
        and port.serial_number
    ]
    if len(ports) != 1:
        raise RuntimeError(terminal.pick("보드를 하나만 연결하거나 --board-port로 포트를 지정하세요.",
                                         "Connect one ESP32 or specify its path with --board-port."))
    args.board_port = ports[0].device

    launch_dir = Path.home() / "Library" / "LaunchAgents"
    plist_file = launch_dir / f"{label}.plist"
    device_serial = ports[0].serial_number
    already_paired = (plist_file.is_file() and
                      device_serial in plistlib.loads(plist_file.read_bytes()).get("ProgramArguments", ()))
    if not already_paired:
        from bridge import apply_setting

        connection = serial.Serial(baudrate=115200, timeout=0.16, write_timeout=0.5, exclusive=True)
        connection.port = args.board_port
        connection.dtr = connection.rts = False
        connection.open()
        identity = b"BOARD " + args.board.upper().encode("ascii")
        with connection:
            if not any(apply_setting(connection, b"+", identity) for _ in range(3)):
                raise RuntimeError(terminal.pick("보드의 펌웨어가 선택한 모델이라고 응답하지 않았어요.",
                                                 "The firmware did not identify itself as the selected board model."))

    os.umask(0o077)
    STATE_DIR.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=INSTALL_DIR) as build:
        binary = Path(build) / "render-title"
        subprocess.run(
            ["/usr/bin/swiftc", "-module-cache-path", str(Path(build) / "cache"), "-O",
             str(TITLE_SOURCE), "-o", str(binary)],
            check=True,
        )
        os.replace(binary, INSTALL_DIR / binary.name)
    for name in ("screen_layout.py", "button_mapping.py", "touch_mapping.py", "display_power.py", "usage.py", "weather.py", "agent_hub.py", "agent_reports.py", "agent_sources.py", "custom_art.py"):
        write_atomic(INSTALL_DIR / name, SCRIPT.with_name(name).read_bytes())
    write_atomic(INSTALL_DIR / SCRIPT.name, SCRIPT.read_bytes())
    serial_package = Path(serial.__file__).resolve().parent
    shutil.copytree(serial_package, INSTALL_DIR / "serial", dirs_exist_ok=True,
                    ignore=shutil.ignore_patterns("__pycache__"))
    pyserial = distribution("pyserial")
    for item in pyserial.files or ():
        if item.name.lower().startswith("license"):
            write_atomic(INSTALL_DIR / "pyserial-LICENSE.txt",
                         pyserial.locate_file(item).read_bytes())
            break
    launch_dir.mkdir(parents=True, exist_ok=True)
    plist = {
        "Label": label,
        "ProgramArguments": [*ARGUMENTS, "run", "--device-serial", ports[0].serial_number, "--board", args.board],
        "RunAtLoad": True,
        "KeepAlive": True,
        "ThrottleInterval": 4,
        "StandardOutPath": str(STATE_DIR / f"bridge{log_suffix}.log"),
        "StandardErrorPath": str(STATE_DIR / f"bridge{log_suffix}-error.log"),
    }
    write_atomic(plist_file, plistlib.dumps(plist))
    service(f"gui/{os.getuid()}", plist_file, label)
    if config_path().parent.is_dir():
        install_hooks(config_path())
    terminal.say("USB 연결을 등록했습니다.", "USB bridge started and paired.")


if __name__ == "__main__":
    terminal.run(main)
