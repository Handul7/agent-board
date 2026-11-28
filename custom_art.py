"""Local, per-board replacements for the built-in portrait slots."""

import base64
import binascii
import json

from screen_layout import write_json

SLOTS = ("rodi", "jarvis", "yul", "ludwig", "anne", "argos", "dots")
PIXEL_BYTES = 64 * 40 * 2
ENCODED_BYTES = (PIXEL_BYTES + 2) // 3 * 4


def normalized(pixels):
    if not isinstance(pixels, str) or len(pixels) != ENCODED_BYTES:
        raise ValueError("이미지를 저장하지 못했어요.")
    try:
        raw = base64.b64decode(pixels, validate=True)
    except (ValueError, binascii.Error):
        raise ValueError("이미지를 저장하지 못했어요.") from None
    if len(raw) != PIXEL_BYTES:
        raise ValueError("이미지를 저장하지 못했어요.")
    return base64.b64encode(raw).decode("ascii")


def load(state_dir, board):
    try:
        saved = json.loads((state_dir / f"custom-art-{board}.json").read_text())
    except (OSError, ValueError):
        return {}
    if not isinstance(saved, dict):
        return {}
    result = {}
    for slot in SLOTS:
        if slot in saved:
            try:
                result[slot] = normalized(saved[slot])
            except ValueError:
                pass
    return result


def save(state_dir, board, request):
    if (not isinstance(request, dict) or set(request) != {"name", "pixels"} or
            request["name"] not in SLOTS):
        raise ValueError("적용 대상 캐릭터")
    art = load(state_dir, board)
    slot, content = request["name"], request["pixels"]
    if content is None:
        art.pop(slot, None)
    else:
        art[slot] = normalized(content)
    write_json(state_dir / f"custom-art-{board}.json", art)
    return art


def frame(slot, pixels):
    return f"){SLOTS.index(slot)}:{pixels or '-'}\n".encode("ascii")
