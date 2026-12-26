"""Per-board physical control settings and their display wire format."""

import json

from screen_layout import write_json


SLOTS = ("userShort", "userLong", "bootShort", "bootLong", "powerShort")
ACTIONS = ("none", "next", "previous", "wifi", "first", "connection", "pair", "home", "alerts", "rotate", "usage")
DEFAULT = dict(zip(SLOTS, ("next", "wifi", "previous", "connection", "rotate")))


def validate(mapping):
    if not isinstance(mapping, dict) or set(mapping) != set(SLOTS):
        raise ValueError("버튼 동작을 모두 선택하세요.")
    if any(action not in ACTIONS for action in mapping.values()):
        raise ValueError("지원하는 버튼 동작을 선택하세요.")
    return mapping


def load(state_dir, board):
    try:
        return validate(json.loads((state_dir / f"buttons-{board}.json").read_text()))
    except (OSError, ValueError):
        return DEFAULT.copy()


def save(state_dir, board, mapping):
    validate(mapping)
    write_json(state_dir / f"buttons-{board}.json", mapping)


def code(action):
    """One character per action: 0-9, then the characters that follow 9."""
    return chr(ord("0") + ACTIONS.index(action))


def encode(mapping):
    return ("%" + "".join(code(mapping[slot]) for slot in SLOTS) + "\n").encode("ascii")


def for_device(mapping, supports_display, version=1):
    unavailable = {}
    if not supports_display:
        unavailable["pair"] = "none"
    if version < 4:
        unavailable["usage"] = "connection"
    if version < 3:
        unavailable["rotate"] = "none"
    if version < 2:
        unavailable.update(home="first", alerts="none")
    return {slot: unavailable.get(action, action) for slot, action in mapping.items()}
