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


def history(state_dir, board):
    """The image each slot held before its latest change. None means the built-in image."""
    try:
        saved = json.loads((state_dir / f"custom-art-history-{board}.json").read_text())
    except (OSError, ValueError):
        return {}
    if not isinstance(saved, dict):
        return {}
    result = {}
    for slot in SLOTS:
        if slot in saved:
            try:
                result[slot] = None if saved[slot] is None else normalized(saved[slot])
            except ValueError:
                pass
    return result


def save(state_dir, board, request):
    undo = isinstance(request, dict) and set(request) == {"name", "undo"} and request["undo"] is True
    if (not isinstance(request, dict) or (set(request) != {"name", "pixels"} and not undo) or
            request["name"] not in SLOTS):
        raise ValueError("적용 대상 캐릭터")
    art = load(state_dir, board)
    previous = history(state_dir, board)
    slot = request["name"]
    if undo:
        if slot not in previous:
            raise ValueError("되돌릴 이전 이미지가 없어요.")
        content = previous[slot]
    else:
        content = None if request["pixels"] is None else normalized(request["pixels"])
    current = art.get(slot)
    if content == current:
        return art
    # Undo swaps the current and previous images, so a second undo restores the newer one.
    previous[slot] = current
    if content is None:
        art.pop(slot, None)
    else:
        art[slot] = content
    write_json(state_dir / f"custom-art-history-{board}.json", previous)
    write_json(state_dir / f"custom-art-{board}.json", art)
    return art


def frame(slot, pixels):
    return f"){SLOTS.index(slot)}:{pixels or '-'}\n".encode("ascii")
