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
import sys
import tempfile
import time
from urllib.parse import urlsplit

import access_jwt
import firmware_update
import guided_setup
import install
import agent_sources
import remote
import screen_layout
import wifi_setup


LABEL = "com.local.codex-agent-console"
CONFIG = install.STATE_DIR / "remote.json"
HERE = Path(__file__).resolve().parent
CONSOLE_FILES = ("bridge.py", "screen_layout.py", "button_mapping.py", "display_power.py", "connection_log.py",
                 "remote.py", "remote_setup.py", "wifi_setup.py", "custom_art.py", "install.py",
                 "usage.py", "agent_hub.py", "agent_reports.py", "agent_sources.py", "access_jwt.py", "firmware_update.py", "guided_setup.py", "touch_mapping.py", "render_title.swift")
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
    remove_unsupported_hooks()
    for name in CONSOLE_FILES:
        source = PREVIOUS / name
        if source.is_file():
            install.write_atomic(install.INSTALL_DIR / name, source.read_bytes())
    shutil.copytree(PREVIOUS / "dashboard", install.INSTALL_DIR / "dashboard", dirs_exist_ok=True)
    restart_if_loaded(install.LABEL)
    restart_if_loaded(LABEL)
    print("이전 에이전트 보드 버전으로 복원했습니다. http://127.0.0.1:8787/")


def remove_unsupported_hooks():
    """Disconnect agents that the previous version cannot receive. Its receiver would fail in their hooks."""
    receiver = PREVIOUS / "agent_reports.py"
    if not receiver.is_file():
        return  # The current receiver stays installed.
    text = receiver.read_text()
    for source in agent_sources.HOOK_SOURCES:
        if f'"{source.key}"' in text:
            continue
        try:
            if install.set_report_hooks(source, False):
                print(f"이전 버전이 지원하지 않는 {source.product} 연결을 해제했습니다.")
        except (OSError, RuntimeError) as error:
            print(f"{source.product} 연결을 해제하지 못했습니다: {error}", file=sys.stderr)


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
    guided_setup.say("에이전트 보드  http://127.0.0.1:8787/", "Agent Board  http://127.0.0.1:8787/")
    if added:
        guided_setup.say("Codex 설정 → Hooks에서 AgentScreen 항목을 검토하고 신뢰로 표시하세요.",
                         "In Codex settings → Hooks, review the AgentScreen entries and mark them as trusted.")


def connect_agent(source, remove=False):
    if not remove and not (install.INSTALL_DIR / "agent_reports.py").is_file():
        raise RuntimeError("install을 먼저 실행하세요.")
    folder = (source.connected_settings(install.STATE_DIR) if remove else source.settings).parent
    if not folder.is_dir():
        raise RuntimeError(f"{source.product} 설정 폴더({folder})가 없습니다.")
    changed = install.set_report_hooks(source, not remove)
    if remove:
        print(f"{source.product} 연결을 해제했습니다." if changed else f"연결된 {source.product} 훅이 없습니다.")
    else:
        guided_setup.say(f"{source.product} 연결을 설정했습니다." if changed else f"{source.product} 연결이 이미 설정돼 있습니다.",
                         f"{source.product} is connected." if changed else f"{source.product} was already connected.")
        guided_setup.say("실행 중이던 세션이 보이지 않으면 그 세션을 다시 여세요.", "Reopen a running session if it does not appear.")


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


def enable_cloudflare(team, aud, origin=None, user=None):
    settings = config()
    domain = access_jwt.team_domain(team)
    aud = aud.strip().lower()
    if not access_jwt.valid_aud(aud):
        raise RuntimeError("Access 애플리케이션의 AUD 태그(64자리)를 확인해 주세요.")
    origin = origin or settings.get("cloudflareOrigin")
    user = user or settings.get("cloudflareUser")
    parsed = urlsplit(origin or "")
    if parsed.scheme != "https" or not parsed.netloc or parsed.path not in ("", "/"):
        raise RuntimeError("--origin에 대시보드의 https 주소를 입력해 주세요.")
    if not user or "@" not in user:
        raise RuntimeError("--user에 Access 정책에서 허용한 이메일을 입력해 주세요.")
    try:
        access_jwt.KeySet().key(domain, "")
    except access_jwt.InvalidToken as error:
        if str(error) != "unknown signing key":
            raise RuntimeError(f"{domain}의 서명 키를 받지 못했어요. 팀 이름과 인터넷 연결을 확인해 주세요.") from None
    settings.update(cloudflareTeam=domain.split(".")[0], cloudflareAud=aud,
                    cloudflareOrigin=f"https://{parsed.netloc}", cloudflareUser=user)
    screen_layout.write_json(CONFIG, settings)
    print(f"Cloudflare Access JWT 검증을 켰습니다. {settings['cloudflareOrigin']} · {user}")


def rotate_token(board, port=None, revoke=False):
    settings = config()
    tokens = settings.setdefault("tokens", {})
    if not remote.TOKEN.fullmatch(tokens.get(board, "")):
        raise RuntimeError("install을 먼저 실행하세요.")
    token = secrets.token_hex(32)
    if not revoke:
        try:
            wifi_setup.update_token(board, token, port)
        except wifi_setup.BoardUnavailable as error:
            raise RuntimeError(f"{error}\n보드를 잃어버렸다면 --revoke로 이전 토큰만 폐기할 수 있어요.") from None
    tokens[board] = token
    screen_layout.write_json(CONFIG, settings)
    if revoke:
        print("이전 토큰을 폐기했습니다. 이 보드는 Wi-Fi 등록(pair-*)을 다시 해야 연결됩니다.")
    else:
        print("새 토큰을 보드에 저장했습니다. 보드가 재시작한 뒤 새 토큰으로 접속합니다.")


def stage_firmware(board, image=None, clear=False):
    if clear:
        firmware_update.clear(install.STATE_DIR, board)
        print("대기 중인 펌웨어를 지웠습니다.")
        return
    if not image:
        info = firmware_update.staged(install.STATE_DIR, board)
        print(f"대기 중인 펌웨어: {info['md5'][:8]} · {info['size']:,}바이트" if info else "대기 중인 펌웨어가 없습니다.")
        return
    try:
        info = firmware_update.stage(install.STATE_DIR, board, Path(image).expanduser())
    except (OSError, ValueError) as error:
        raise RuntimeError(str(error)) from None
    print(f"{board} 보드용 펌웨어 {info['md5'][:8]}({info['size']:,}바이트)을 준비했습니다.")
    print("Wi-Fi로 연결된 보드가 다음 응답 때 내려받아 설치하고 재시작합니다. 전원을 연결해 두세요.")


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="command", required=True)
    installer = commands.add_parser("install")
    installer.add_argument("--openclaw-cli", help="OpenClaw CLI 경로. PATH에서 발견되면 생략할 수 있습니다.")
    commands.add_parser("start", help="대시보드, 에이전트, 보드를 차례로 설치합니다. / Install everything step by step.")
    commands.add_parser("board", help="USB로 연결한 보드에 펌웨어를 올리고 등록합니다. / Write the firmware to a USB board and pair it.")
    commands.add_parser("rollback")
    agents = {source.key: source for source in agent_sources.HOOK_SOURCES}
    for key, source in agents.items():
        agent = commands.add_parser(key, help=f"이 Mac의 {source.product} 작업을 보드에 표시합니다.")
        agent.add_argument("--remove", action="store_true", help=f"{source.product} 설정에서 이 앱의 훅만 지웁니다.")
    tunnel = commands.add_parser("tailscale")
    tunnel.add_argument("--cli", default=shutil.which("tailscale") or
                        "/Applications/Tailscale.app/Contents/MacOS/Tailscale")
    wifi = commands.add_parser("pair-square")
    wifi.add_argument("port")
    round_wifi = commands.add_parser("pair-round")
    round_wifi.add_argument("port")
    cloudflare = commands.add_parser("cloudflare", help="Access JWT를 대시보드에서 직접 검증합니다.")
    cloudflare.add_argument("--team", required=True, help="Zero Trust 팀 이름 (예: myteam 또는 myteam.cloudflareaccess.com)")
    cloudflare.add_argument("--aud", required=True, help="Access 애플리케이션의 Application Audience (AUD) 태그")
    cloudflare.add_argument("--origin", help="대시보드 https 주소. 이미 설정돼 있으면 생략")
    cloudflare.add_argument("--user", help="허용한 이메일. 이미 설정돼 있으면 생략")
    rotate = commands.add_parser("rotate-token", help="보드 접속 토큰을 새로 발급합니다.")
    rotate.add_argument("board", choices=screen_layout.BOARDS)
    rotate.add_argument("--port", help="USB 포트. 보드가 하나만 연결돼 있으면 생략")
    rotate.add_argument("--revoke", action="store_true",
                        help="보드 없이 이전 토큰만 폐기합니다 (분실 시). 이후 Wi-Fi 등록을 다시 해야 합니다.")
    ota = commands.add_parser("ota", help="Wi-Fi로 연결된 보드에 펌웨어를 보냅니다.")
    ota.add_argument("board", choices=screen_layout.BOARDS)
    ota.add_argument("image", nargs="?", help="arduino-cli가 만든 AgentScreen.ino.bin 경로. 생략하면 대기 상태를 표시")
    ota.add_argument("--clear", action="store_true", help="대기 중인 펌웨어를 지웁니다.")
    options = parser.parse_args()
    if options.command == "install":
        setup(options.openclaw_cli)
    elif options.command == "start":
        guided_setup.start(setup, connect_agent)
    elif options.command == "board":
        guided_setup.setup_board()
    elif options.command == "rollback":
        rollback()
    elif options.command == "tailscale":
        enable_tailscale(options.cli)
    elif options.command == "cloudflare":
        enable_cloudflare(options.team, options.aud, options.origin, options.user)
    elif options.command in agents:
        connect_agent(agents[options.command], options.remove)
    elif options.command == "ota":
        stage_firmware(options.board, options.image, options.clear)
    elif options.command == "rotate-token":
        rotate_token(options.board, options.port, options.revoke)
    else:
        pair(options.port, options.command.removeprefix("pair-"))


if __name__ == "__main__":
    main()
