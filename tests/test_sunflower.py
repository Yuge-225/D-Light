from datetime import date, timedelta

import pytest

from sunflower import config as C
from sunflower.app import Sunflower
from sunflower.hw.servos import Head
from sunflower.logic import advice
from sunflower.logic.exposure import Sample, summarize
from sunflower.logic.forecast import DayForecast, parse
from sunflower.logic.store import Store
from sunflower.simdata import make_day
from sunflower.sync_server import parse_payload
from sunflower.tracker import Tracker

FC = DayForecast("2026-11-20", 13, 1.6, 1.6, 40, 3, "16:40", "default")


@pytest.mark.parametrize("kind,state", [
    ("winter", "droopy"), ("short", "okay"), ("cloudy", "okay"), ("sunny", "happy"), ("beach", "too_much"),
])
def test_sim_days_map_to_expected_state(kind, state):
    assert summarize(make_day(kind)).state == state


def test_winter_light_without_uv_can_still_be_happy():
    # 40 min of full daylight (10,000 lux: every minute counts in full) with zero UV
    # -> light part full, vit D zero -> score 0.7
    samples = [Sample(1_763_640_000 + i * 60, 10000 if i < 40 else 300, 0.0) for i in range(600)]
    s = summarize(samples)
    assert s.vitd_iu == 0 and s.state == "happy"


def test_gaps_are_capped():
    s = summarize([Sample(0, 20000, 0), Sample(10 * 3600, 20000, 0)])
    assert s.bright_minutes == (C.SAMPLE_GAP_CAP_S + 60) / 60


def test_store_dedupes(tmp_path):
    st = Store(tmp_path)
    day = make_day("sunny")
    st.add_samples(day[:100])
    added = st.add_samples(day[50:200])
    assert sum(added.values()) == 100
    assert len(st.load_samples(date.today().isoformat())) == 200


def test_badge_relative_clock():
    s = parse_payload({"badge_now": 1000, "samples": [{"t": 400, "lux": 1, "uvi": 0}]}, server_now=5000)
    assert s[0].t == 4400


def test_doctor_after_low_week():
    low = {"state": "droopy"}
    assert advice.needs_doctor([low] * 5 + [{}] * 2)
    assert not advice.needs_doctor([low] * 4 + [{"state": "happy"}] * 3)
    msg = advice.night(summarize(make_day("winter")), FC, [low] * 6, "2026-11-20")
    assert "doctor" in msg.speech


def test_night_advice_branches():
    d = "2026-11-20"
    assert advice.night(summarize(make_day("winter")), FC, [], d).title.startswith("Walk at")
    assert advice.night(summarize(make_day("short")), FC, [], d).title == "A bit more sun"
    assert "sunscreen" in advice.night(summarize(make_day("beach")), FC, [], d).speech
    assert advice.night(summarize(make_day("sunny")), FC, [], d).title == "Great day!"
    assert advice.night(None, FC, [], d).title == "Good night"


def test_review_messages():
    assert advice.day_label("2026-11-20", "2026-11-20") == "Today"
    assert advice.day_label("2026-11-19", "2026-11-20") == "Yesterday"
    assert advice.day_label("2026-11-16", "2026-11-20") == "Monday"
    m = advice.review("2026-11-19", "2026-11-20", summarize(make_day("sunny")))
    assert m.title == "Yesterday" and "bright light" in m.speech
    assert "no badge data" in advice.review("2026-11-18", "2026-11-20", None).body


def test_forecast_parse_picks_daylight_peak():
    hours = [f"2026-11-20T{h:02d}:00" for h in range(24)]
    uv = [0.0] * 24
    uv[12], uv[13] = 1.8, 1.9
    raw = {"hourly": {"time": hours, "uv_index": uv, "cloud_cover": [50] * 24, "temperature_2m": [2] * 24},
           "daily": {"time": ["2026-11-20"], "sunrise": ["2026-11-20T07:00"],
                     "sunset": ["2026-11-20T16:40"], "uv_index_max": [1.9]}}
    f = parse(raw, "2026-11-20")
    assert f.best_hour == 13 and not f.uv_useful and f.best_time_text() == "1 p.m."


def test_head_mapping_and_limits():
    assert Head.pan_to_servo(0) == C.PAN_CENTER_DEG
    assert Head.pan_to_servo(999) == C.PAN_CENTER_DEG + C.PAN_LIMIT_DEG
    assert Head.lift_to_servo(0) == C.TILT_DOWN_DEG
    assert Head.lift_to_servo(1) == C.TILT_UP_DEG
    h = Head(sim=True, sleep=lambda s: None)
    h.move(pan=30, lift=1.0, duration=0.2)
    assert (h.pan, h.lift) == (30, 1.0)


def test_tracker_follows_right_then_recenters():
    t = Tracker()
    t.calibrate([[5, 5, 5]] * 3)
    pan, now = 0.0, 0.0
    for _ in range(100):
        now += 0.05
        p = t.update([5, 40, 120], now, 0.05, pan)
        pan = p if p is not None else pan
    assert t.present and pan > 20
    for _ in range(300):
        now += 0.05
        p = t.update([5, 5, 5], now, 0.05, pan)
        pan = p if p is not None else pan
    assert not t.present and abs(pan) <= C.TRACK_DEADBAND_DEG


def test_full_day_in_sim(tmp_path, capsys):
    f = Sunflower(sim=True, offline=True, fast=True, store=Store(tmp_path))
    f.handle_command("m")
    f.handle_command("h winter")
    assert f.head.lift < 0.3                     # drooped
    f.handle_command("h sunny")
    assert f.head.lift > 0.8                     # lifted
    f.handle_command("n")
    rec = f.store.get_day(date.today().isoformat())
    assert rec["state"] == "happy" and rec["night_advice"] == "Great day!"


def test_knob_scrubs_through_week(tmp_path, capsys):
    f = Sunflower(sim=True, offline=True, fast=True, store=Store(tmp_path))
    f.handle_command("w")                        # sunny, cloudy, winter, winter, short, winter
    f.handle_command("h winter")                 # today
    f.handle_command("[")                        # first turn back: yesterday = winter -> droopy
    assert f.mode == "review" and f.review_offset == -1 and f.face.current == "review:sad"
    f.handle_command("[")                        # 2 days ago = short -> okay
    assert f.review_offset == -2 and f.face.current == "review:neutral"
    for _ in range(4):
        f.handle_command("[")                    # 6 days ago = sunny
    assert f.review_offset == -6 and f.face.current == "review:happy" and f.head.lift > 0.8
    f.handle_command("[")                        # can't go further back
    assert f.review_offset == -6
    f.handle_command("r")
    assert "bright light" in capsys.readouterr().out
    f.end_review()
    assert f.mode == "idle" and f.face.current == "sad"


def test_doctor_from_demo_week(tmp_path, capsys):
    f = Sunflower(sim=True, offline=True, fast=True, store=Store(tmp_path))
    f.store.add_samples([s for d in simdata_week(["winter"] * 6).values() for s in d])
    f.handle_command("h winter")
    f.handle_command("n")
    assert "doctor" in capsys.readouterr().out


def simdata_week(kinds):
    from sunflower.simdata import make_week
    return make_week(kinds)


def test_sun_minutes_follow_how_strong_the_light_was():
    from sunflower.logic.exposure import sun_weight
    assert sun_weight(500) == 0 and sun_weight(1000) == 0.1 and sun_weight(5000) == 0.5
    assert sun_weight(10000) == 1 and sun_weight(80000) == 1            # never faster than the clock
    ten_min = lambda lux: summarize([Sample(1_763_640_000 + i * 60, lux, 0.0) for i in range(10)]).bright_minutes
    assert ten_min(800) == 0 and ten_min(2000) == 2 and ten_min(5000) == 5 and ten_min(30000) == 10
