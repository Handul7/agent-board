"""Install the Mac console, configure Tailscale, or pair an ESP32 board."""

import argparse
from getpass import getpass
import json
import os
from pathlib import Path
import plistlib
import re
import secrets
import shutil
import subprocess
import tempfile
import time

import install
import remote
import screen_layout
import wifi_setup


LABEL = "com.local.codex-agent-console"
CONFIG = install.STATE_DIR / "remote.json"
HERE = Path(__file__).resolve().parent
CONSOLE_FILES = ("bridge.py", "screen_layout.py", "button_mapping.py", "display_power.py", "connection_log.py",
                 "remote.py", "remote_setup.py", "wifi_setup.py", "custom_art.py", "install.py",
                 "agent_hub.py", "touch_mapping.py", "render_title.swift")
PREVIOUS = install.INSTALL_DIR / "previous-console"


def config():
    return remote.State(install.STATE_DIR, Path.home() / ".codex", False).config()


def backup_console():
    if PREVIOUS.exists() or not (install.INSTALL_DIR / "remote.py").is_file():
        return
    with tempfile.TemporaryDirectory(dir=install.INSTALL_DIR) as work:
        snapshot = Path(work) / "console"
        snapshot.mkdir()
        for name in CONSOLE_FILES:
            source = install.INSTALL_DIR / name
            if source.is_file():
                shutil.copy2(source, snapshot / name)
        shutil.copytree(install.INSTALL_DIR / "dashboard", snapshot / "dashboard")
        snapshot.rename(PREVIOUS)


def restart_if_loaded(label):
    target = f"gui/{os.getuid()}/{label}"
    if subprocess.run([install.LAUNCHCTL, "print", target], stdout=subprocess.DEVNULL,
                      stderr=subprocess.DEVNULL).returncode == 0:
        subprocess.run([install.LAUNCHCTL, "kickstart", "-k", target], check=True)


def rollback():
    if not (PREVIOUS / "remote.py").is_file():
        raise RuntimeError("이 Mac에 보관된 이전 콘솔이 없습니다. 이전 설치 패키지를 사용하세요.")
    screen_layout.write_json(install.STATE_DIR / "hub-mode.json", {"enabled": False})
    for name in CONSOLE_FILES:
        source = PREVIOUS / name
        if source.is_file():
            install.write_atomic(install.INSTALL_DIR / name, source.read_bytes())
    shutil.copytree(PREVIOUS / "dashboard", install.INSTALL_DIR / "dashboard", dirs_exist_ok=True)
    restart_if_loaded(install.LABEL)
    restart_if_loaded(LABEL)
    print("이전 에이전트 보드 버전으로 복원했습니다. http://127.0.0.1:8787/")


def setup(openclaw_cli=None):
    install.STATE_DIR.mkdir(mode=0o700, parents=True, exist_ok=True)
    backup_console()
    for name in CONSOLE_FILES:
        source = HERE / name
        target = install.INSTALL_DIR / name
        if source != target:
            install.write_atomic(target, source.read_bytes())
    if HERE != install.INSTALL_DIR:
        shutil.copytree(HERE / "dashboard", install.INSTALL_DIR / "dashboard", dirs_exist_ok=True)
    openclaw_cli = openclaw_cli or shutil.which("openclaw")
    if openclaw_cli:
        cli = Path(openclaw_cli).expanduser().absolute()
        if cli.is_file() and os.access(cli, os.X_OK):
            screen_layout.write_json(install.STATE_DIR / "openclaw-integration.json", {"cli": str(cli)})
    with tempfile.TemporaryDirectory(dir=install.INSTALL_DIR) as scratch:
        binary = Path(scratch) / "render-title"
        subprocess.run(["/usr/bin/swiftc", "-module-cache-path", str(Path(scratch) / "cache"), "-O",
                        str(HERE / "render_title.swift"), "-o", str(binary)], check=True)
        os.replace(binary, install.INSTALL_DIR / binary.name)
    settings = config()
    tokens = settings.setdefault("tokens", {})
    for board in screen_layout.BOARDS:
        if not remote.TOKEN.fullmatch(tokens.get(board, "")):
            tokens[board] = secrets.token_hex(32)
    screen_layout.write_json(CONFIG, settings)

    launch_dir = Path.home() / "Library" / "LaunchAgents"
    launch_dir.mkdir(parents=True, exist_ok=True)
    job = {
        "Label": LABEL, "ProgramArguments": [install.RUNTIME, str(install.INSTALL_DIR / "remote.py"),
                                              "--state-dir", str(install.STATE_DIR)],
        "RunAtLoad": True, "KeepAlive": True, "ThrottleInterval": 5,
        "StandardOutPath": str(install.STATE_DIR / "console.log"),
        "StandardErrorPath": str(install.STATE_DIR / "console-error.log"),
    }
    plist_file = launch_dir / f"{LABEL}.plist"
    install.write_atomic(plist_file, plistlib.dumps(job))
    domain = f"gui/{os.getuid()}"
    target = f"{domain}/{LABEL}"
    loaded = subprocess.run([install.LAUNCHCTL, "print", target],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0
    launch = ["kickstart", "-k", target] if loaded else ["bootstrap", domain, str(plist_file)]
    subprocess.run([install.LAUNCHCTL, *launch], check=True)
    restart_if_loaded(install.LABEL)
    restart_if_loaded(install.ROUND_LABEL)
    hooks = install.config_path()
    hooks.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    added = install.install_hooks(hooks)
    print("에이전트 보드  http://127.0.0.1:8787/")
    if added:
        print("Codex 설정 → Hooks에서 AgentScreen 항목을 검토하고 신뢰로 표시하세요.")


def status_json(binary, *arguments):
    output = subprocess.check_output([binary, *arguments, "--json"], text=True).strip()
    return json.loads(output) if output else {}


def require_port_available(settings, port, target):
    for bind, site in (settings.get("Web") or {}).items():
        if bind.rsplit(":", 1)[-1] != str(port):
            continue
        handlers = site.get("Handlers") or {}
        if (set(handlers) != {"/"} or handlers["/"].get("Proxy") != target):
            raise RuntimeError(f"Tailscale HTTPS {port}가 이미 다른 서비스에 사용되고 있습니다.")
    for bind, options in (settings.get("TCP") or {}).items():
        if str(bind) == str(port) and not options.get("HTTPS"):
            raise RuntimeError(f"Tailscale 포트 {port}가 이미 다른 서비스에 사용되고 있습니다.")


def enable_tailscale(binary):
    settings = config()
    if not settings.get("tokens"):
        raise RuntimeError("install을 먼저 실행하세요.")
    status = status_json(binary, "status")
    host = status.get("Self") or {}
    name = (host.get("DNSName") or "").rstrip(".").lower()
    user = (status.get("User") or {}).get(str(host.get("UserID", "")), {}).get("LoginName", "")
    if status.get("BackendState") != "Running" or not re.fullmatch(r"[a-z0-9.-]+\.ts\.net", name) or not user:
        raise RuntimeError("맥미니의 Tailscale에 로그인하고 MagicDNS를 켠 뒤 다시 실행하세요.")
    local_device = "http://127.0.0.1:8788"
    local_admin = "http://127.0.0.1:8789"
    for command in ("serve", "funnel"):
        current = status_json(binary, command, "status")
        require_port_available(current, 443, local_device)
        require_port_available(current, 8443, local_admin)
        modes = current.get("AllowFunnel") or {}
        if modes.get(f"{name}:8443"):
            raise RuntimeError("HTTPS 8443의 기존 Funnel 설정을 다른 포트로 옮겨야 합니다.")
        web = current.get("Web") or {}
        if f"{name}:443" in web and not modes.get(f"{name}:443"):
            raise RuntimeError("HTTPS 443에서 기존 비공개 Serve가 실행 중입니다.")
    subprocess.run([binary, "funnel", "--bg", local_device], check=True)
    subprocess.run([binary, "serve", "--bg", "--https=8443", local_admin], check=True)
    settings.update(origin=f"https://{name}", adminOrigin=f"https://{name}:8443", adminUser=user)
    screen_layout.write_json(CONFIG, settings)
    print(f"외부 콘솔  {settings['adminOrigin']}")
    print("콘솔에는 맥미니와 같은 Tailscale 계정으로 접속하세요.")


def pair(port, board):
    ssid = input("보드가 접속할 2.4 GHz Wi-Fi 이름: ")
    password = getpass("Wi-Fi 비밀번호 (입력은 표시되지 않습니다): ")
    wifi_setup.provision(config(), board, {"ssid": ssid, "password": password}, port=port)
    print("Wi-Fi 설정을 저장했습니다. USB 데이터 연결을 끊으면 Wi-Fi로 접속합니다.")


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="command", required=True)
    installer = commands.add_parser("install")
    installer.add_argument("--openclaw-cli", help="OpenClaw CLI 경로. PATH에서 발견되면 생략할 수 있습니다.")
    commands.add_parser("rollback")
    tunnel = commands.add_parser("tailscale")
    tunnel.add_argument("--cli", default=shutil.which("tailscale") or
                        "/Applications/Tailscale.app/Contents/MacOS/Tailscale")
    wifi = commands.add_parser("pair-square")
    wifi.add_argument("port")
    round_wifi = commands.add_parser("pair-round")
    round_wifi.add_argument("port")
    options = parser.parse_args()
    if options.command == "install":
        setup(options.openclaw_cli)
    elif options.command == "rollback":
        rollback()
    elif options.command == "tailscale":
        enable_tailscale(options.cli)
    else:
        pair(options.port, options.command.removeprefix("pair-"))


if __name__ == "__main__":
    main()
