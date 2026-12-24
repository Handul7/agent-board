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

import agent_reports
import agent_sources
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
        raise RuntimeError("Codex hooks changed during setup. Run the installer again.")
    write_atomic(destination, (json.dumps(config, indent=2, ensure_ascii=False) + "\n").encode())
    return added


def report_command(source):
    return shlex.join([RUNTIME, str(INSTALL_DIR / "agent_reports.py"), "--state-dir", str(STATE_DIR), source])


def set_claude_hooks(destination, enabled=True):
    """Add or remove only this app's hooks in Claude Code's settings. Returns True if the file changed."""
    original = destination.read_bytes() if destination.exists() else b"{}"
    config = json.loads(original)
    if not isinstance(config, dict) or not isinstance(config.setdefault("hooks", {}), dict):
        raise RuntimeError("Claude Code 설정 파일의 형식을 확인해 주세요.")
    hooks = config["hooks"]
    before = json.dumps(config, sort_keys=True)
    for event in list(hooks):
        groups = []
        for group in hooks[event]:
            kept = [hook for hook in group.get("hooks", []) if not agent_sources.is_report_hook(hook, "claude")]
            if len(kept) == len(group.get("hooks", [])):
                groups.append(group)
            elif kept:
                groups.append({**group, "hooks": kept})
        if groups or not hooks[event]:
            hooks[event] = groups
        else:
            del hooks[event]
    if enabled:
        for event, matcher in agent_reports.CLAUDE_EVENTS.items():
            group = {"hooks": [{"type": "command", "command": report_command("claude"), "timeout": 5}]}
            hooks.setdefault(event, []).append({"matcher": matcher, **group} if matcher else group)
    if json.dumps(config, sort_keys=True) == before:
        return False
    if not hooks:
        del config["hooks"]
    backup = STATE_DIR / "claude-settings.previous.json"
    if not backup.exists():
        write_atomic(backup, original)
    if destination.exists() and destination.read_bytes() != original:
        raise RuntimeError("설정하는 동안 Claude Code 설정이 바뀌었어요. 다시 실행해 주세요.")
    mode = destination.stat().st_mode & 0o777 if destination.exists() else 0o600
    write_atomic(destination, (json.dumps(config, indent=2, ensure_ascii=False) + "\n").encode(), mode)
    return True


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
        raise RuntimeError("Connect one ESP32 or specify its path with --board-port.")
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
                raise RuntimeError("The firmware did not identify itself as the selected board model.")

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
    for name in ("screen_layout.py", "button_mapping.py", "touch_mapping.py", "display_power.py", "agent_hub.py", "agent_reports.py", "agent_sources.py", "custom_art.py"):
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
    events = install_hooks(config_path())
    print("USB bridge started and paired.")
    print("Added Codex hooks: " + (", ".join(events) or "already installed"))


if __name__ == "__main__":
    main()
