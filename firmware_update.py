"""Stage a firmware image on the host for a board to install over Wi-Fi."""

import hashlib
import re

import install

MARKER = b"agent-board-model:"
# The smaller of each model's two application slots (docs/firmware.md partition schemes).
SLOT_BYTES = {"square": 0x300000, "round": 0xC80000}
MIN_BYTES = 256 * 1024
REPORT = re.compile(r"[a-f0-9]{32}|-")
RESTARTS = {1: "power", 3: "software", 4: "crash", 5: "watchdog", 6: "watchdog", 7: "watchdog", 9: "brownout"}
_cache = {}


def path(state_dir, board):
    return state_dir / f"firmware-{board}.bin"


def check(board, image):
    """Raise ValueError unless the image is an ESP32 application built for this board model."""
    if board not in SLOT_BYTES:
        raise ValueError("보드 모델을 확인해 주세요.")
    if not MIN_BYTES <= len(image) <= SLOT_BYTES[board] or image[:1] != b"\xe9":
        raise ValueError("ESP32 앱 이미지(.ino.bin)가 아니거나 이 보드의 앱 영역보다 커요.")
    models = set(re.findall(re.escape(MARKER) + rb"([a-z]+)\x00", image))
    if models != {board.encode("ascii")}:
        found = ", ".join(sorted(model.decode() for model in models)) or "표시 없음"
        raise ValueError(f"이 펌웨어는 {board} 보드용이 아니에요 (모델 표시: {found}).")


def stage(state_dir, board, source):
    return stage_bytes(state_dir, board, source.read_bytes())


def stage_bytes(state_dir, board, image):
    check(board, image)
    state_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    install.write_atomic(path(state_dir, board), image)
    return staged(state_dir, board)


def clear(state_dir, board):
    path(state_dir, board).unlink(missing_ok=True)


def staged(state_dir, board):
    """{"md5", "size"} for the staged image, or None."""
    file = path(state_dir, board)
    try:
        stat = file.stat()
        key = stat.st_mtime_ns, stat.st_size
        cached = _cache.get(file)
        if not cached or cached[0] != key:
            cached = key, {"md5": hashlib.md5(file.read_bytes()).hexdigest(), "size": stat.st_size}
            _cache[file] = cached
        return cached[1]
    except OSError:
        return None


def offer(state_dir, board, reported):
    """Header value telling a board to install the staged image, or None when it already has it."""
    info = staged(state_dir, board)
    if not info or not isinstance(reported, str) or not REPORT.fullmatch(reported) or reported == info["md5"]:
        return None
    return f'{info["md5"]},{info["size"]}'


BUILD = re.compile(r"[A-Z][a-z]{2} [ 0-9]\d \d{4} \d{2}:\d{2}:\d{2}")
NET = re.compile(r"(\d{1,10}),(\d{1,10}),(\d{1,10}),(\d{1,6})")


def decode_build(value):
    """The firmware's compile time (__DATE__ __TIME__), or None."""
    return " ".join(value.split()) if isinstance(value, str) and BUILD.fullmatch(value) else None


def decode_net(value):
    match = NET.fullmatch(value or "")
    if not match:
        return None
    polls, handshakes, uptime, heap = map(int, match.groups())
    return {"polls": polls, "handshakes": handshakes, "uptime": uptime, "heapKb": heap}


def status(state_dir, board, heartbeat):
    info = staged(state_dir, board)
    reported = heartbeat.get("firmware")
    link = heartbeat.get("link") or {}
    return {
        "staged": info["md5"][:8] if info else None,
        "stagedSize": info["size"] if info else None,
        "maxSize": SLOT_BYTES.get(board),
        "supported": reported is not None,
        "installed": bool(info and reported == info["md5"]),
        "restart": RESTARTS.get(link.get("reset"), "other") if link else None,
        "build": heartbeat.get("build"),
        "net": heartbeat.get("net"),
        "wifiDrops": link.get("wifi_disconnects") if link else None,
        "requestFailures": link.get("request_failures") if link else None,
        "lastError": link.get("http_error") if link and link.get("request_failures") else None,
    }
