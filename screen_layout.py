"""Shared layout contract for the admin page and display wire protocol."""

from copy import deepcopy
import json
from pathlib import Path
from tempfile import NamedTemporaryFile


ELEMENTS = ("face", "name", "title", "status")
PREVIOUS_DEFAULTS = {
    "square": {
        "face": [240, 260, 14], "name": [240, 50, 4],
        "title": [240, 112, 100], "status": [240, 400, 4],
    },
    "round": {
        "face": [240, 254, 13], "name": [240, 72, 4],
        "title": [240, 127, 82], "status": [240, 392, 4],
    },
}
BOARDS = {board: {"face": [240, 227, 20], "name": [240, 67, 4],
                 "title": [240, 423, 75], "status": [240, 387, 4]} for board in PREVIOUS_DEFAULTS}
SIZES = {"face": (4, 21), "name": (2, 7), "title": (45, 110), "status": (2, 7)}


def validate(layout):
    if not isinstance(layout, dict) or set(layout) != set(ELEMENTS):
        raise ValueError("레이아웃의 네 요소가 모두 필요합니다.")
    for part, values in layout.items():
        if not isinstance(values, list) or len(values) != 3 or any(type(v) is not int for v in values):
            raise ValueError("위치와 크기는 정수만 사용할 수 있습니다.")
        x, y, size = values
        lower, upper = SIZES[part]
        if not (0 <= x <= 480 and 0 <= y <= 480 and lower <= size <= upper):
            raise ValueError("위치 또는 크기가 화면 범위를 벗어났습니다.")
    return layout


def load(state_dir, board):
    try:
        layout = validate(json.loads((state_dir / f"layout-{board}.json").read_text()))
        # Migrate previously saved stock layouts once, leaving edited layouts intact.
        if layout == PREVIOUS_DEFAULTS[board] and not (state_dir / f"layout-motion-{board}.json").exists():
            return deepcopy(BOARDS[board])
        return layout
    except (OSError, ValueError):
        return deepcopy(BOARDS[board])


def save(state_dir, board, layout):
    validate(layout)
    write_json(state_dir / f"layout-motion-{board}.json", True)
    write_json(state_dir / f"layout-{board}.json", layout)


def write_json(destination: Path, value):
    with NamedTemporaryFile(dir=destination.parent, mode="w", encoding="utf-8", delete=False) as file:
        temporary = Path(file.name)
        try:
            json.dump(value, file, ensure_ascii=False)
            file.flush()
            temporary.replace(destination)
        finally:
            temporary.unlink(missing_ok=True)


def encode(layout):
    values = (str(value) for part in ELEMENTS for value in layout[part])
    return ("#" + ",".join(values) + "\n").encode("ascii")
