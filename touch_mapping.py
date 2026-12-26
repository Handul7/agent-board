"""Per-board touchscreen gesture settings."""

import json

from button_mapping import ACTIONS as BUTTON_ACTIONS, code
from screen_layout import write_json


ACTIONS = tuple(action for action in BUTTON_ACTIONS if action != "rotate")


LEGACY_SLOTS = ("tap", "doubleTap", "hold", "up", "down", "left", "right")
SLOTS = (*LEGACY_SLOTS, "tapLeft", "tapRight")
DEFAULT = dict(zip(SLOTS, ("none", "connection", "usage", "alerts", "home", "next", "previous",
                           "previous", "next")))
DEAD_ZONE_PERCENT = 4


def validate(mapping):
    if not isinstance(mapping, dict) or set(mapping) != set(DEFAULT):
        raise ValueError("터치 제스처 동작을 모두 선택하세요.")
    if any(mapping[slot] not in ACTIONS for slot in SLOTS):
        raise ValueError("지원하는 제스처 동작을 선택하세요.")
    return dict(mapping, tap="none")


def with_defaults(mapping, previous):
    if not isinstance(mapping, dict):
        return mapping
    # An earlier dashboard exposed the gap as a setting.
    mapping = {slot: value for slot, value in mapping.items() if slot != "deadZone"}
    if set(mapping) == set(LEGACY_SLOTS):
        return {**previous, **mapping}
    return mapping


def load(state_dir, board):
    try:
        mapping = json.loads((state_dir / f"touch-{board}.json").read_text())
        return validate(with_defaults(mapping, DEFAULT))
    except (OSError, ValueError):
        return DEFAULT.copy()


def save(state_dir, board, mapping):
    mapping = validate(with_defaults(mapping, load(state_dir, board)))
    write_json(state_dir / f"touch-{board}.json", mapping)
    return mapping


def encode(mapping, version=3):
    slots = SLOTS if version >= 2 else LEGACY_SLOTS
    if version < 5:
        mapping = {slot: "connection" if action == "usage" else action for slot, action in mapping.items()}
    if version < 4:
        fallback = {"up": "next", "down": "previous"}
        mapping = {
            slot: fallback.get(slot, "first" if action == "home" else "none") if action in ("home", "alerts") else action
            for slot, action in mapping.items()
        }
    actions = "".join(code(mapping[slot]) for slot in slots)
    zone = f",{DEAD_ZONE_PERCENT}" if version >= 3 else ""
    return f"${actions}{zone}\n".encode("ascii")
