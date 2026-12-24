"""Daily OLED settings and short-lived local Bluetooth pairing requests."""

from datetime import datetime
import json
import secrets
import time

from screen_layout import write_json


DEFAULT = {"mode": "on", "brightness": 55, "on": 480, "off": 1380, "idle": 120}
MODES = ("on", "off", "schedule")
IDLE_OPTIONS = (0, 15, 30, 60, 120, 300, 600)
PAIRING_SECONDS = 150
ROTATIONS = (0, 90, 180, 270)


def load(state_dir, board):
    try:
        return validate(json.loads((state_dir / f"power-{board}.json").read_text()))
    except (OSError, ValueError):
        return DEFAULT.copy()


def validate(power):
    if isinstance(power, dict) and set(power) == set(DEFAULT) - {"idle"}:
        power = dict(power, idle=DEFAULT["idle"])
    if not isinstance(power, dict) or set(power) != set(DEFAULT):
        raise ValueError("화면 켜기·끄기와 밝기 설정을 확인하세요.")
    if power["mode"] not in MODES:
        raise ValueError("올바른 화면 모드를 선택하세요.")
    for key, low, high in (("brightness", 1, 100), ("on", 0, 1439), ("off", 0, 1439)):
        if type(power[key]) is not int or not low <= power[key] <= high:
            raise ValueError("밝기 또는 예약 시간이 범위를 벗어났습니다.")
    if power["mode"] == "schedule" and power["on"] == power["off"]:
        raise ValueError("켜는 시간과 끄는 시간을 다르게 설정하세요.")
    if type(power["idle"]) is not int or power["idle"] not in IDLE_OPTIONS:
        raise ValueError("자동 절전 시간을 확인하세요.")
    return power


def save(state_dir, board, power):
    write_json(state_dir / f"power-{board}.json", validate(power))
    (state_dir / f"screen-{board}.json").unlink(missing_ok=True)


def timezone():
    local = datetime.now().astimezone()
    return int(local.utcoffset().total_seconds() // 60), local.tzname()


def override(state_dir, board):
    try:
        value = json.loads((state_dir / f"screen-{board}.json").read_text())
        if type(value["on"]) is bool and value["expires"] > time.time():
            return value
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return {}


def toggle(state_dir, board, on):
    power = load(state_dir, board)
    now = int(time.time())
    if power["mode"] != "schedule":
        if on and power["mode"] == "on":
            expires = max(now + 30, override(state_dir, board).get("expires", 0) + 1)
            write_json(state_dir / f"screen-{board}.json", {"on": True, "expires": expires})
            return power
        power["mode"] = "on" if on else "off"
        save(state_dir, board, power)
        return power
    minute = (now // 60 + timezone()[0]) % 1440
    distances = [((edge - minute) % 1440) * 60 - now % 60 for edge in (power["on"], power["off"])]
    expires = now + min(distance if distance > 0 else distance + 86400 for distance in distances)
    if on and expires > now + 1 and override(state_dir, board) == {"on": True, "expires": expires}:
        expires -= 1  # Wake a sleeping panel again before the same schedule edge.
    write_json(state_dir / f"screen-{board}.json", {"on": on, "expires": expires})
    return power


def rotation_setting(state_dir, board):
    try:
        value = json.loads((state_dir / f"rotation-{board}.json").read_text())
        if type(value) is int and value in ROTATIONS:
            return value, 1  # The earlier dashboard stored an angle without a revision.
        angle, revision = value["angle"], value["revision"]
        if (type(angle) is int and angle in ROTATIONS and
                type(revision) is int and 0 <= revision <= 9999999999999):
            return angle, revision
    except (OSError, ValueError, TypeError, KeyError):
        pass
    return 0, 0


def write_rotation(state_dir, board, angle, revision):
    write_json(state_dir / f"rotation-{board}.json", {"angle": angle, "revision": revision})


def save_rotation(state_dir, board, request):
    if (not isinstance(request, dict) or set(request) != {"angle"} or
            type(request["angle"]) is not int or request["angle"] not in ROTATIONS):
        raise ValueError("회전 각도는 0°, 90°, 180°, 270° 중에서 선택해 주세요.")
    angle, previous = rotation_setting(state_dir, board)
    angle = request["angle"]
    write_rotation(state_dir, board, angle, max(previous + 1, time.time_ns() // 1000000))
    return angle


def sync_rotation(state_dir, board, screen):
    angle, revision = rotation_setting(state_dir, board)
    observed = screen.get("rotationRevision", -1)
    if observed >= revision and (screen["rotation"], observed) != (angle, revision):
        angle = screen["rotation"]
        write_rotation(state_dir, board, angle, observed)
    return angle


def encode(power, offset, manual=None, version=2, rotation=(0, 0)):
    manual = manual or {}
    fields = (MODES.index(power["mode"]), power["brightness"], power["on"], power["off"], offset,
              int(manual["on"]) if manual else -1, manual.get("expires", 0))
    if version >= 2:
        fields += (power["idle"],)
    if version >= 3:
        fields += (rotation[0] // 90,)
    if version >= 4:
        fields += (rotation[1],)
    return ("&" + ",".join(map(str, fields)) + "\n").encode("ascii")


def pairing(state_dir, board):
    try:
        request = json.loads((state_dir / f"pairing-{board}.json").read_text())
        if request["expires"] > time.time() and 0 < request["id"] < 2**31:
            return request
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return {}


def request_pairing(state_dir, board):
    request = {"id": secrets.randbelow(2**31 - 1) + 1, "expires": int(time.time()) + PAIRING_SECONDS}
    write_json(state_dir / f"pairing-{board}.json", request)
    return request


def device_report(value):
    try:
        values = tuple(map(int, value.split(",")))
        if len(values) not in (4, 5, 6):
            return {}
        lit, percent, clock, pair_state = values[:4]
        if lit in (0, 1) and 1 <= percent <= 100 and clock in (0, 1) and pair_state in (0, 1, 2):
            report = {"screenOn": bool(lit), "brightness": percent, "clockReady": bool(clock),
                      "pairing": pair_state}
            if len(values) >= 5 and 0 <= values[4] <= 3:
                report["rotation"] = values[4] * 90
                if len(values) == 6 and 0 <= values[5] <= 9999999999999:
                    report["rotationRevision"] = values[5]
            return report
    except (AttributeError, ValueError):
        pass
    return {}
