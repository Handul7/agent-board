"""Outdoor temperature for the idle screen, from Open-Meteo. Off until someone chooses a city.

Only the city's rounded coordinates are sent, without an account or key.
"""

import json
import math
import time
from urllib.parse import urlencode
import urllib.request

import agent_hub
from screen_layout import write_json


SETTING = "weather.json"
READING = "weather-now.json"
PLACES = "https://geocoding-api.open-meteo.com/v1/search?"
FORECAST = "https://api.open-meteo.com/v1/forecast?"
READ_SECONDS = 30 * 60
RETRY_SECONDS = 5 * 60
KEEP_SECONDS = 2 * 3600
FAHRENHEIT = {"US", "LR", "BS", "BZ", "KY", "PW", "FM", "MH"}


def fetch(url):
    with urllib.request.urlopen(url, timeout=20) as response:
        return json.load(response)


def find(city, language="en"):
    """The largest town of that name, or None."""
    found = fetch(PLACES + urlencode({"name": city, "count": 20, "language": language})).get("results") or []
    towns = [place for place in found if str(place.get("feature_code", "")).startswith("PPL")]
    if not towns:
        return None
    place = max(towns, key=lambda item: item.get("population") or 0)
    return {"city": ", ".join(filter(None, (place["name"], place.get("country")))),
            "latitude": round(place["latitude"], 1), "longitude": round(place["longitude"], 1),
            "unit": "F" if place.get("country_code") in FAHRENHEIT else "C"}


def save(state_dir, place):
    (state_dir / READING).unlink(missing_ok=True)
    write_json(state_dir / SETTING, place or {})


def setting(state_dir):
    saved = agent_hub.read_json(state_dir / SETTING)
    return saved if saved.get("city") else None


def read(place):
    answer = fetch(FORECAST + urlencode({
        "latitude": place["latitude"], "longitude": place["longitude"], "current": "temperature_2m",
        "temperature_unit": "fahrenheit" if place["unit"] == "F" else "celsius"}))
    value = float(answer["current"]["temperature_2m"])
    if not math.isfinite(value) or not -150 <= value <= 150:
        raise ValueError("temperature")
    return f'{round(value)}{place["unit"]}'


def current(state_dir, now=None):
    """A text such as 3C or -12C. Empty when it is off or out of date."""
    now = time.time() if now is None else now
    saved = agent_hub.read_json(state_dir / READING)
    try:
        return saved["text"] if setting(state_dir) and 0 <= now - saved["time"] <= KEEP_SECONDS else ""
    except (KeyError, TypeError):
        return ""


def encode(text):
    return f"_{text}\n".encode("ascii")


class Reader:
    def __init__(self, state_dir):
        self.state_dir = state_dir
        self.next = 0
        self.place = None

    def update(self, now=None):
        now = time.time() if now is None else now
        place = setting(self.state_dir)
        if not place or (now < self.next and place == self.place):
            return
        self.place, self.next = place, now + RETRY_SECONDS
        text = read(place)
        write_json(self.state_dir / READING, {"time": now, "text": text})
        self.next = now + READ_SECONDS

    def run(self, stop):
        while not stop.wait(5):
            try:
                self.update()
            except Exception:
                pass  # The temperature is a convenience and must not stop the console.
