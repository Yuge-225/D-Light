"""UV / weather forecast from Open-Meteo (free, no API key) and the best time to go outside."""

from __future__ import annotations

import json
import urllib.request
from dataclasses import dataclass
from datetime import date, datetime

from .. import config as C

URL = (
    "https://api.open-meteo.com/v1/forecast"
    "?latitude={lat}&longitude={lon}"
    "&hourly=uv_index,cloud_cover,temperature_2m"
    "&daily=sunrise,sunset,uv_index_max"
    "&timezone=auto&forecast_days=2"
)


@dataclass
class DayForecast:
    day: str
    best_hour: int            # local hour (0-23) that is best to go outside
    best_uvi: float
    max_uvi: float
    cloud_at_best: float      # %
    temp_at_best: float       # °C
    sunset: str               # "HH:MM"
    source: str               # "open-meteo", "cache" or "default"

    @property
    def uv_useful(self) -> bool:
        """UV index >= 3 is roughly where skin makes meaningful vitamin D."""
        return self.max_uvi >= 3

    def best_time_text(self) -> str:
        h = self.best_hour
        if h == 12:
            return "noon"
        return f"{(h - 1) % 12 + 1} {'a.m.' if h < 12 else 'p.m.'}"

    def sunset_text(self) -> str:
        hh, mm = map(int, self.sunset.split(":"))
        return f"{(hh - 1) % 12 + 1}:{mm:02d} {'a.m.' if hh < 12 else 'p.m.'}"


def _cache_path():
    return C.DATA_DIR / "forecast_cache.json"


def _fetch_raw(timeout: float = 5.0) -> dict:
    url = URL.format(lat=C.LATITUDE, lon=C.LONGITUDE)
    with urllib.request.urlopen(url, timeout=timeout) as r:
        return json.load(r)


def parse(raw: dict, day: str) -> DayForecast:
    hourly = raw["hourly"]
    daily = raw["daily"]
    di = daily["time"].index(day)
    sunrise = datetime.fromisoformat(daily["sunrise"][di]).hour
    sunset_dt = datetime.fromisoformat(daily["sunset"][di])
    best = None
    for i, t in enumerate(hourly["time"]):
        if not t.startswith(day):
            continue
        h = int(t[11:13])
        if not (sunrise < h < sunset_dt.hour):
            continue
        uvi = hourly["uv_index"][i] or 0.0
        cloud = hourly["cloud_cover"][i] or 0.0
        # Prefer high UV, then clear skies; lunch-time-ish hours win ties.
        key = (round(uvi, 1), -cloud, -abs(h - 12.5))
        if best is None or key > best[0]:
            best = (key, h, uvi, cloud, hourly["temperature_2m"][i])
    if best is None:
        best = ((0,), 12, 0.0, 0.0, 0.0)
    _, h, uvi, cloud, temp = best
    return DayForecast(
        day=day, best_hour=h, best_uvi=uvi,
        max_uvi=daily["uv_index_max"][di] or 0.0,
        cloud_at_best=cloud, temp_at_best=temp,
        sunset=sunset_dt.strftime("%H:%M"), source="open-meteo",
    )


def get_forecast(day: date | None = None, offline: bool = False) -> DayForecast:
    day_s = (day or date.today()).isoformat()
    if not offline:
        try:
            raw = _fetch_raw()
            _cache_path().parent.mkdir(parents=True, exist_ok=True)
            _cache_path().write_text(json.dumps(raw))
            return parse(raw, day_s)
        except Exception:
            pass
    try:
        f = parse(json.loads(_cache_path().read_text()), day_s)
        f.source = "cache"
        return f
    except Exception:
        # Typical New York winter day
        return DayForecast(day_s, 12, 1.5, 1.5, 60.0, 2.0, "16:40", "default")
