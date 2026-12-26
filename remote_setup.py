"""Install the Mac console, configure Tailscale, or pair an ESP32 board."""

import argparse
from getpass import getpass
import json
import os
import platform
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
import terminal
import weather
from terminal import pick, say
import wifi_setup


LABEL = "com.local.codex-agent-console"
CONFIG = install.STATE_DIR / "remote.json"
HERE = Path(__file__).resolve().parent
CONSOLE_FILES = ("bridge.py", "screen_layout.py", "button_mapping.py", "display_power.py", "connection_log.py",
                 "remote.py", "remote_setup.py", "wifi_setup.py", "custom_art.py", "install.py",
                 "usage.py", "weather.py", "agent_hub.py", "agent_reports.py", "agent_sources.py", "access_jwt.py", "firmware_update.py", "guided_setup.py", "terminal.py",
                 "touch_mapping.py", "render_title.swift")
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
        raise RuntimeError(pick("이 Mac에 보관된 이전 콘솔이 없습니다. 이전 설치 패키지를 사용하세요.",
                                "No previous version is kept on this Mac."))
    screen_layout.write_json(install.STATE_DIR / "hub-mode.json", {"enabled": False})
    remove_unsupported_hooks()
    for name in CONSOLE_FILES:
        source = PREVIOUS / name
        if source.is_file():
            install.write_atomic(install.INSTALL_DIR / name, source.read_bytes())
    shutil.copytree(PREVIOUS / "dashboard", install.INSTALL_DIR / "dashboard", dirs_exist_ok=True)
    restart_if_loaded(install.LABEL)
    restart_if_loaded(LABEL)
    say("이전 에이전트 보드 버전으로 복원했습니다. http://127.0.0.1:8787/",
        "Restored the previous version. http://127.0.0.1:8787/")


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
                say(f"이전 버전이 지원하지 않는 {source.product} 연결을 해제했습니다.",
                    f"Disconnected {source.product}, which the previous version does not support.")
        except (OSError, RuntimeError) as error:
            print(pick(f"{source.product} 연결을 해제하지 못했습니다: {error}",
                       f"Could not disconnect {source.product}: {error}"), file=sys.stderr)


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
    added = install.install_hooks(hooks) if hooks.parent.is_dir() else []
    say("에이전트 보드  http://127.0.0.1:8787/", "Agent Board  http://127.0.0.1:8787/")
    if added:
        say("Codex 설정 → Hooks에서 AgentScreen 항목을 검토하고 신뢰로 표시하세요.",
                         "In Codex settings → Hooks, review the AgentScreen entries and mark them as trusted.")


def connect_agent(source, remove=False):
    if not remove and not (install.INSTALL_DIR / "agent_reports.py").is_file():
        raise RuntimeError(pick("install을 먼저 실행하세요.",
                                "Run `python3 remote_setup.py install` first."))
    folder = (source.connected_settings(install.STATE_DIR) if remove else source.settings).parent
    if not folder.is_dir():
        raise RuntimeError(pick(f"{source.product} 설정 폴더({folder})가 없습니다.",
                                f"{source.product} is not set up on this Mac: {folder} does not exist."))
    changed = install.set_report_hooks(source, not remove)
    if remove:
        say(f"{source.product} 연결을 해제했습니다." if changed else f"연결된 {source.product} 훅이 없습니다.",
            f"Disconnected {source.product}." if changed else f"{source.product} was not connected.")
    else:
        say(f"{source.product} 연결을 설정했습니다." if changed else f"{source.product} 연결이 이미 설정돼 있습니다.",
                         f"{source.product} is connected." if changed else f"{source.product} was already connected.")
        say("실행 중이던 세션이 보이지 않으면 그 세션을 다시 여세요.", "Reopen a running session if it does not appear.")


def check():
    """Nothing here names a chat, a network or an address, so the output can go into a bug report."""
    version = subprocess.run(["git", "-C", str(HERE), "log", "-1", "--format=%h %cs"], stdout=subprocess.PIPE,
                             stderr=subprocess.DEVNULL, universal_newlines=True).stdout.strip()
    print(f"Agent Board {version or '-'} · macOS {platform.mac_ver()[0]} · Python {platform.python_version()}")
    status = guided_setup.console_status()
    if status is None:
        raise RuntimeError(pick(f"대시보드가 응답하지 않아요. `python3 remote_setup.py install`을 실행하세요. 기록: {install.STATE_DIR}/console-error.log",
                                f"The dashboard does not answer. Run `python3 remote_setup.py install`. Log: {install.STATE_DIR}/console-error.log"))
    say("대시보드: 실행 중", "Dashboard: running")
    states = {"connected": pick("연결됨", "connected"), "partial": pick("일부만 연결됨. 다시 연결하세요", "partly connected. Connect it again"),
              "offline": pick("응답 없음", "not responding"), "setup": pick("연결 안 함", "not connected"),
              "waiting": pick("첫 작업을 기다리는 중", "waiting for the first task")}
    for name, source in ((status.get("hub") or {}).get("sources") or {}).items():
        print(f"{name}: {states.get(source.get('state'), source.get('state'))}")
    for board, info in status["boards"].items():
        method, seen = info.get("method"), info.get("lastSeen")
        if method:
            detail = pick("연결됨", "connected") + f" · {method}"
        elif seen:
            detail = pick("지금은 연결 안 됨 · 마지막 ", "not connected now · last seen ") + time.strftime("%Y-%m-%d %H:%M", time.localtime(seen))
        else:
            detail = pick("등록한 적 없음", "never connected")
        print(f"{board}: {detail}")
    say("Wi-Fi 주소: " + ("설정됨" if config().get("origin") else "없음 (USB와 Bluetooth만 사용)"),
        "Wi-Fi address: " + ("set" if config().get("origin") else "none (USB and Bluetooth only)"))


def uninstall(everything=False):
    if not terminal.ask("이 Mac에서 에이전트 보드를 지울까요?" + (" 보드 설정과 기록도 모두 지워요." if everything else ""),
                        "Remove Agent Board from this Mac?" + (" This also deletes board settings and history." if everything else ""), default=False):
        return
    remote_access = bool(config().get("origin")) if CONFIG.is_file() else False
    # Agents first: a hook must not point at a file that is gone.
    install.remove_hooks(install.config_path())
    for source in agent_sources.HOOK_SOURCES:
        if source.registered(install.STATE_DIR):
            install.set_report_hooks(source, False)
    for label in (LABEL, install.LABEL, install.ROUND_LABEL):
        subprocess.run([install.LAUNCHCTL, "bootout", f"gui/{os.getuid()}/{label}"],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        (Path.home() / "Library" / "LaunchAgents" / f"{label}.plist").unlink(missing_ok=True)
    for name in (*CONSOLE_FILES, "render-title", "pyserial-LICENSE.txt"):
        (install.INSTALL_DIR / name).unlink(missing_ok=True)
    for name in ("dashboard", "serial", "tools", "previous-console", "__pycache__", *(("state",) if everything else ())):
        shutil.rmtree(install.INSTALL_DIR / name, ignore_errors=True)
    say("에이전트 보드를 지웠습니다. 내려받은 agent-board 폴더는 직접 지우면 됩니다.",
        "Removed Agent Board. You can delete the downloaded agent-board folder yourself.")
    if not everything and install.STATE_DIR.is_dir():
        say(f"다시 설치할 때 쓰도록 보드 설정은 남겨 뒀어요: {install.STATE_DIR}",
            f"Board settings are kept for a later installation: {install.STATE_DIR}")
    if remote_access:
        say("Tailscale 설정은 그대로예요. 끄려면 `tailscale funnel --https=443 off`와 `tailscale serve --https=8443 off`를 실행하세요.",
            "Tailscale is unchanged. To stop it, run `tailscale funnel --https=443 off` and `tailscale serve --https=8443 off`.")


def choose_city(city=None, off=False):
    if off:
        weather.save(install.STATE_DIR, None)
        say("날씨 표시를 껐습니다.", "Turned the temperature off.")
        return
    if not city:
        place = weather.setting(install.STATE_DIR)
        now = weather.current(install.STATE_DIR) or "-"
        say(f"날씨 지역: {place['city']} · 현재 {now}" if place else "날씨 지역이 없습니다. 도시 이름을 붙여 실행하세요. 예: weather Seoul",
            f"Weather: {place['city']} · now {now}" if place else "No city yet. Add its name, for example: weather London")
        return
    if not install.STATE_DIR.is_dir():
        raise RuntimeError(pick("install을 먼저 실행하세요.", "Run `python3 remote_setup.py install` first."))
    place = weather.find(city)
    if not place:
        raise RuntimeError(pick(f"{city}을(를) 찾지 못했어요. 영어 이름으로 다시 해보세요. 예: Busan",
                                f"Could not find {city}. Try another spelling."))
    weather.save(install.STATE_DIR, place)
    say(f"대기 화면에 {place['city']}의 기온을 표시합니다.", f"The idle screen shows the temperature in {place['city']}.")


def status_json(binary, *arguments):
    output = subprocess.check_output([binary, *arguments, "--json"], text=True).strip()
    return json.loads(output) if output else {}


def require_port_available(settings, port, target):
    for bind, site in (settings.get("Web") or {}).items():
        if bind.rsplit(":", 1)[-1] != str(port):
            continue
        handlers = site.get("Handlers") or {}
        if (set(handlers) != {"/"} or handlers["/"].get("Proxy") != target):
            raise RuntimeError(pick(f"Tailscale HTTPS {port}가 이미 다른 서비스에 사용되고 있습니다.",
                                    f"Another service already uses Tailscale HTTPS {port}."))
    for bind, options in (settings.get("TCP") or {}).items():
        if str(bind) == str(port) and not options.get("HTTPS"):
            raise RuntimeError(pick(f"Tailscale 포트 {port}가 이미 다른 서비스에 사용되고 있습니다.",
                                    f"Another service already uses Tailscale port {port}."))


def enable_tailscale(binary):
    settings = config()
    if not settings.get("tokens"):
        raise RuntimeError(pick("install을 먼저 실행하세요.",
                                "Run `python3 remote_setup.py install` first."))
    status = status_json(binary, "status")
    host = status.get("Self") or {}
    name = (host.get("DNSName") or "").rstrip(".").lower()
    user = (status.get("User") or {}).get(str(host.get("UserID", "")), {}).get("LoginName", "")
    if status.get("BackendState") != "Running" or not re.fullmatch(r"[a-z0-9.-]+\.ts\.net", name) or not user:
        raise RuntimeError(pick("맥미니의 Tailscale에 로그인하고 MagicDNS를 켠 뒤 다시 실행하세요.",
                                "Sign in to Tailscale on this Mac, turn on MagicDNS and run this again."))
    local_device = "http://127.0.0.1:8788"
    local_admin = "http://127.0.0.1:8789"
    for command in ("serve", "funnel"):
        current = status_json(binary, command, "status")
        require_port_available(current, 443, local_device)
        require_port_available(current, 8443, local_admin)
        modes = current.get("AllowFunnel") or {}
        if modes.get(f"{name}:8443"):
            raise RuntimeError(pick("HTTPS 8443의 기존 Funnel 설정을 다른 포트로 옮겨야 합니다.",
                                    "Move the existing Funnel on HTTPS 8443 to another port first."))
        web = current.get("Web") or {}
        if f"{name}:443" in web and not modes.get(f"{name}:443"):
            raise RuntimeError(pick("HTTPS 443에서 기존 비공개 Serve가 실행 중입니다.",
                                    "A private Serve already runs on HTTPS 443."))
    subprocess.run([binary, "funnel", "--bg", local_device], check=True)
    subprocess.run([binary, "serve", "--bg", "--https=8443", local_admin], check=True)
    settings.update(origin=f"https://{name}", adminOrigin=f"https://{name}:8443", adminUser=user)
    screen_layout.write_json(CONFIG, settings)
    say(f"외부 콘솔  {settings['adminOrigin']}",
        f"Remote dashboard  {settings['adminOrigin']}")
    say("콘솔에는 맥미니와 같은 Tailscale 계정으로 접속하세요.",
        "Open it with the same Tailscale account as this Mac.")


def pair(port, board):
    ssid = input(pick("보드가 접속할 2.4 GHz Wi-Fi 이름: ", "Name of the 2.4 GHz Wi-Fi for the board: "))
    password = getpass(pick("Wi-Fi 비밀번호 (입력은 표시되지 않습니다): ", "Wi-Fi password (not shown while typing): "))
    wifi_setup.provision(config(), board, {"ssid": ssid, "password": password}, port=port)
    say("Wi-Fi 설정을 저장했습니다. USB 데이터 연결을 끊으면 Wi-Fi로 접속합니다.",
        "Saved the Wi-Fi settings. The board uses Wi-Fi once the USB data cable is unplugged.")


def enable_cloudflare(team, aud, origin=None, user=None):
    settings = config()
    domain = access_jwt.team_domain(team)
    aud = aud.strip().lower()
    if not access_jwt.valid_aud(aud):
        raise RuntimeError(pick("Access 애플리케이션의 AUD 태그(64자리)를 확인해 주세요.",
                                "Check the AUD tag of the Access application. It has 64 characters."))
    origin = origin or settings.get("cloudflareOrigin")
    user = user or settings.get("cloudflareUser")
    parsed = urlsplit(origin or "")
    if parsed.scheme != "https" or not parsed.netloc or parsed.path not in ("", "/"):
        raise RuntimeError(pick("--origin에 대시보드의 https 주소를 입력해 주세요.",
                                "Give the https address of the dashboard with --origin."))
    if not user or "@" not in user:
        raise RuntimeError(pick("--user에 Access 정책에서 허용한 이메일을 입력해 주세요.",
                                "Give the email that the Access policy allows with --user."))
    try:
        access_jwt.KeySet().key(domain, "")
    except access_jwt.InvalidToken as error:
        if str(error) != "unknown signing key":
            raise RuntimeError(pick(f"{domain}의 서명 키를 받지 못했어요. 팀 이름과 인터넷 연결을 확인해 주세요.",
                                    f"Could not get the signing keys of {domain}. Check the team name and the internet connection.")) from None
    settings.update(cloudflareTeam=domain.split(".")[0], cloudflareAud=aud,
                    cloudflareOrigin=f"https://{parsed.netloc}", cloudflareUser=user)
    screen_layout.write_json(CONFIG, settings)
    say(f"Cloudflare Access JWT 검증을 켰습니다. {settings['cloudflareOrigin']} · {user}",
        f"Cloudflare Access JWT verification is on. {settings['cloudflareOrigin']} · {user}")


def rotate_token(board, port=None, revoke=False):
    settings = config()
    tokens = settings.setdefault("tokens", {})
    if not remote.TOKEN.fullmatch(tokens.get(board, "")):
        raise RuntimeError(pick("install을 먼저 실행하세요.",
                                "Run `python3 remote_setup.py install` first."))
    token = secrets.token_hex(32)
    if not revoke:
        try:
            wifi_setup.update_token(board, token, port)
        except wifi_setup.BoardUnavailable as error:
            raise RuntimeError(terminal.explain(error) + "\n" + pick("보드를 잃어버렸다면 --revoke로 이전 토큰만 폐기할 수 있어요.",
                                                                       "If the board is lost, --revoke disables only the old token.")) from None
    tokens[board] = token
    screen_layout.write_json(CONFIG, settings)
    if revoke:
        say("이전 토큰을 폐기했습니다. 이 보드는 Wi-Fi 등록(pair-*)을 다시 해야 연결됩니다.",
            "Revoked the old token. Set up Wi-Fi on this board again to reconnect it.")
    else:
        say("새 토큰을 보드에 저장했습니다. 보드가 재시작한 뒤 새 토큰으로 접속합니다.",
            "Saved a new token on the board. It is used after the board restarts.")


def stage_firmware(board, image=None, clear=False):
    if clear:
        firmware_update.clear(install.STATE_DIR, board)
        say("대기 중인 펌웨어를 지웠습니다.",
            "Removed the waiting firmware.")
        return
    if not image:
        info = firmware_update.staged(install.STATE_DIR, board)
        if info:
            say(f"대기 중인 펌웨어: {info['md5'][:8]} · {info['size']:,}바이트",
                f"Waiting firmware: {info['md5'][:8]} · {info['size']:,} bytes")
        else:
            say("대기 중인 펌웨어가 없습니다.", "No firmware is waiting.")
        return
    info = firmware_update.stage(install.STATE_DIR, board, Path(image).expanduser())
    say(f"{board} 보드용 펌웨어 {info['md5'][:8]}({info['size']:,}바이트)을 준비했습니다.",
        f"Firmware {info['md5'][:8]} ({info['size']:,} bytes) is ready for the {board} board.")
    say("Wi-Fi로 연결된 보드가 다음 응답 때 내려받아 설치하고 재시작합니다. 전원을 연결해 두세요.",
        "The board fetches it over Wi-Fi, installs it and restarts. Keep it on power.")


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="command", required=True)
    installer = commands.add_parser("install", help=pick("대시보드만 설치하거나 업데이트합니다.",
                                                         "Install or update only the dashboard."))
    installer.add_argument("--openclaw-cli", help=pick("OpenClaw CLI 경로. PATH에서 발견되면 생략할 수 있습니다.",
                                 "Path of the OpenClaw CLI, if it is not on PATH."))
    commands.add_parser("start", help=pick("대시보드, 에이전트, 보드를 차례로 설치하거나 업데이트합니다.",
                                            "Install or update everything step by step."))
    commands.add_parser("board", help=pick("USB로 연결한 보드에 펌웨어를 올리고 등록합니다.",
                                            "Write the firmware to a USB board and pair it."))
    forecast = commands.add_parser("weather", help=pick("대기 화면에 표시할 날씨 지역을 정합니다.",
                                                        "Choose the city whose temperature the idle screen shows."))
    forecast.add_argument("city", nargs="?", help=pick("도시의 영어 이름. 예: Seoul", "Name of the city, such as London"))
    forecast.add_argument("--off", action="store_true", help=pick("기온을 표시하지 않습니다.", "Hide the temperature."))
    commands.add_parser("check", help=pick("설치와 연결 상태를 점검합니다.", "Check the installation and the connections."))
    remover = commands.add_parser("uninstall", help=pick("이 Mac에서 에이전트 보드를 지웁니다.", "Remove Agent Board from this Mac."))
    remover.add_argument("--all", action="store_true", help=pick("보드 설정과 기록도 지웁니다.", "Also delete board settings and history."))
    commands.add_parser("rollback", help=pick("이전 버전으로 되돌립니다.", "Return to the previous version."))
    agents = {source.key: source for source in agent_sources.HOOK_SOURCES}
    for key, source in agents.items():
        agent = commands.add_parser(key, help=pick(f"이 Mac의 {source.product} 작업을 보드에 표시합니다.",
                                                   f"Show this Mac's {source.product} tasks on the board."))
        agent.add_argument("--remove", action="store_true", help=pick(
            f"{source.product} 설정에서 이 앱의 훅만 지웁니다.", f"Remove only this app's hooks from {source.product}."))
    tunnel = commands.add_parser("tailscale", help=pick("Wi-Fi 보드와 외부 접속을 위해 Tailscale을 설정합니다.",
                                                          "Set up Tailscale for Wi-Fi boards and remote access."))
    tunnel.add_argument("--cli", default=shutil.which("tailscale") or
                        "/Applications/Tailscale.app/Contents/MacOS/Tailscale")
    wifi = commands.add_parser("pair-square", help=pick("보드에 Wi-Fi를 등록합니다.", "Set up Wi-Fi on a board."))
    wifi.add_argument("port")
    round_wifi = commands.add_parser("pair-round", help=pick("보드에 Wi-Fi를 등록합니다.", "Set up Wi-Fi on a board."))
    round_wifi.add_argument("port")
    cloudflare = commands.add_parser("cloudflare", help=pick("Access JWT를 대시보드에서 직접 검증합니다.",
                                 "Verify the Cloudflare Access JWT in the dashboard."))
    cloudflare.add_argument("--team", required=True, help=pick("Zero Trust 팀 이름 (예: myteam 또는 myteam.cloudflareaccess.com)",
                                 "Zero Trust team name, such as myteam or myteam.cloudflareaccess.com"))
    cloudflare.add_argument("--aud", required=True, help=pick("Access 애플리케이션의 Application Audience (AUD) 태그",
                                 "Application Audience (AUD) tag of the Access application"))
    cloudflare.add_argument("--origin", help=pick("대시보드 https 주소. 이미 설정돼 있으면 생략",
                                 "https address of the dashboard. Optional once set."))
    cloudflare.add_argument("--user", help=pick("허용한 이메일. 이미 설정돼 있으면 생략",
                                 "Allowed email. Optional once set."))
    rotate = commands.add_parser("rotate-token", help=pick("보드 접속 토큰을 새로 발급합니다.",
                                 "Give a board a new access token."))
    rotate.add_argument("board", choices=screen_layout.BOARDS)
    rotate.add_argument("--port", help=pick("USB 포트. 보드가 하나만 연결돼 있으면 생략",
                                 "USB port. Optional with one board attached."))
    rotate.add_argument("--revoke", action="store_true",
                        help=pick("보드 없이 이전 토큰만 폐기합니다 (분실 시). 이후 Wi-Fi 등록을 다시 해야 합니다.",
                                 "Disable the old token without the board, for a lost board."))
    ota = commands.add_parser("ota", help=pick("Wi-Fi로 연결된 보드에 펌웨어를 보냅니다.",
                                 "Send firmware to a board over Wi-Fi."))
    ota.add_argument("board", choices=screen_layout.BOARDS)
    ota.add_argument("image", nargs="?", help=pick("arduino-cli가 만든 AgentScreen.ino.bin 경로. 생략하면 대기 상태를 표시",
                                 "Path of a built AgentScreen.ino.bin. Without it, show what is waiting."))
    ota.add_argument("--latest", action="store_true", help=pick("공개된 최신 펌웨어를 내려받아 보냅니다.",
                                                                "Download and send the latest released firmware."))
    ota.add_argument("--clear", action="store_true", help=pick("대기 중인 펌웨어를 지웁니다.",
                                 "Remove the waiting firmware."))
    options = parser.parse_args()
    if options.command == "install":
        setup(options.openclaw_cli)
    elif options.command == "start":
        guided_setup.start(setup, connect_agent)
    elif options.command == "board":
        guided_setup.setup_board()
    elif options.command == "weather":
        choose_city(options.city, options.off)
    elif options.command == "check":
        check()
    elif options.command == "uninstall":
        uninstall(options.all)
    elif options.command == "rollback":
        rollback()
    elif options.command == "tailscale":
        enable_tailscale(options.cli)
    elif options.command == "cloudflare":
        enable_cloudflare(options.team, options.aud, options.origin, options.user)
    elif options.command in agents:
        connect_agent(agents[options.command], options.remove)
    elif options.command == "ota":
        if options.latest:
            guided_setup.stage_latest(options.board)
        else:
            stage_firmware(options.board, options.image, options.clear)
    elif options.command == "rotate-token":
        rotate_token(options.board, options.port, options.revoke)
    else:
        pair(options.port, options.command.removeprefix("pair-"))


if __name__ == "__main__":
    terminal.run(main)
