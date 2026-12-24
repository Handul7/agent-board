"""Per-board touchscreen gesture settings."""

import json

from button_mapping import ACTIONS as BUTTON_ACTIONS


ACTIONS = BUTTON_ACTIONS[:-1]
from screen_layout import write_json


LEGACY_SLOTS = ("tap", "doubleTap", "hold", "up", "down", "left", "right")
SLOTS = (*LEGACY_SLOTS, "tapLeft", "tapRight")
DEFAULT = dict(zip(SLOTS, ("none", "first", "connection", "alerts", "home", "next", "previous",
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
    if version < 4:
        fallback = {"up": "next", "down": "previous"}
        mapping = {
            slot: fallback.get(slot, "first" if action == "home" else "none") if action in ACTIONS[7:] else action
            for slot, action in mapping.items()
        }
    actions = "".join(str(ACTIONS.index(mapping[slot])) for slot in slots)
    zone = f",{DEAD_ZONE_PERCENT}" if version >= 3 else ""
    return f"${actions}{zone}\n".encode("ascii")
