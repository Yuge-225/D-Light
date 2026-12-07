"""Morning promise, badge reminder, replay today, and the laptop app's API."""

import json
import urllib.request
from datetime import date

from sunflower import config as C
from sunflower import sync_server
from sunflower.app import Sunflower
from sunflower.logic import advice, replay
from sunflower.logic.exposure import summarize
from sunflower.logic.store import Store
from sunflower.simdata import make_day

TODAY = date.today().isoformat()


def flower(tmp_path):
    return Sunflower(sim=True, offline=True, fast=True, store=Store(tmp_path))


def test_promise_is_the_days_target():
    day = make_day("cloudy")                     # about 25 sun minutes (weighted by strength)
    easy, hard = summarize(day, target_min=20), summarize(day, target_min=120)
    assert easy.target_min == 20 and hard.target_min == 120
    assert easy.score > hard.score and easy.state == "happy"
    assert summarize(day).target_min == C.BRIGHT_TARGET_MIN


def test_morning_asks_for_promise_and_knob_sets_it(tmp_path, capsys):
    f = flower(tmp_path)
    f.handle_command("m")
    assert f.mode == "promise" and f.promise_value == C.BRIGHT_TARGET_MIN
    out = capsys.readouterr().out
    assert "Good morning" in out and "Turn my knob" in out     # one sentence, not cut off
    f.promise_step(+3)
    f.promise_step(-1)
    assert f.promise_value == C.BRIGHT_TARGET_MIN + 2 * C.PROMISE_STEP_MIN
    f.make_promise(f.promise_value)
    assert f.mode == "idle" and f.store.get_day(TODAY)["promise_min"] == 40
    assert "take your badge" in capsys.readouterr().out
    f.promise_step(-100)                         # clamped
    assert f.promise_value == C.PROMISE_MIN_MIN


def test_reaction_and_night_compare_with_promise(tmp_path, capsys):
    f = flower(tmp_path)
    f.handle_command("promise 60")
    f.handle_command("h cloudy")                 # ~25 sun min < 60 (weighted by strength)
    assert "You promised 60 minutes and got 25 so far." in capsys.readouterr().out
    f.handle_command("n")
    out = capsys.readouterr().out
    assert "You promised 60 minutes and got 25." in out and "Tomorrow's promise? Maybe 60" in out


def test_kept_promise_suggests_a_bit_more():
    s = summarize(make_day("sunny"), target_min=30)
    assert advice.next_promise(s, 30) == 30 + C.PROMISE_STEP_MIN
    assert "Promise kept!" in advice.promise_line(s, 30)


def test_badge_taken_off_during_the_day(tmp_path, capsys, monkeypatch):
    f = flower(tmp_path)
    f.handle_command("promise 45")
    capsys.readouterr()
    monkeypatch.setattr(C, "NIGHT_START_H", 25)  # always "daytime" for this test
    f.set_badge(True)
    f.set_badge(False)
    assert "Have a sunny day! Let's get our 45 minutes." in capsys.readouterr().out
    monkeypatch.setattr(C, "NIGHT_START_H", -1)  # at night: no reminder
    f.set_badge(True)
    f.set_badge(False)
    assert "sunny day" not in capsys.readouterr().out


def test_replay_timeline_and_flower(tmp_path, capsys):
    frames = replay.timeline(make_day("cloudy"))
    assert frames[0]["clock"] == "07:00" and len(frames) == 48
    assert round(frames[-1]["total_bright_min"], 1) == summarize(make_day("cloudy")).bright_minutes
    assert any(fr["outside"] for fr in frames) and all(0 <= fr["level"] <= 1 for fr in frames)
    assert replay.light_level(1) == 0 and replay.light_level(20000) == 1
    f = flower(tmp_path)
    f.handle_command("t")
    assert "nothing to replay" in capsys.readouterr().out
    f.handle_command("h cloudy")
    f.handle_command("t")
    out = capsys.readouterr().out
    assert "Let's replay today." in out and "replay" not in (f.mode or "") and f.replay_state is None


def test_api_for_the_laptop_app(tmp_path):
    f = flower(tmp_path)
    f.handle_command("promise 20")   # a cloudy day: ~25 sun min
    f.handle_command("h cloudy")
    C.SYNC_PORT, port = 0, C.SYNC_PORT          # any free port
    try:
        srv = sync_server.start(f.store, lambda d: None, state=f.api_state, today=f.api_today,
                                command=lambda k, v=None: f.events.put((k, v)))
    finally:
        C.SYNC_PORT = port
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    st = json.load(urllib.request.urlopen(base + "/api/state"))
    assert st["promise_min"] == 20 and st["today"]["state"] == "happy" and len(st["week"]) == 7
    td = json.load(urllib.request.urlopen(base + "/api/today"))
    assert len(td["timeline"]) == 48 and td["target_min"] == 20
    post = lambda path, body: json.load(urllib.request.urlopen(urllib.request.Request(
        base + path, json.dumps(body).encode(), {"Content-Type": "application/json"})))
    assert post("/api/promise", {"minutes": 50})["ok"] and f.events.get_nowait() == ("promise", 50)
    assert post("/api/replay", {})["ok"] and f.events.get_nowait() == ("replay", None)
    try:
        post("/api/promise", {"minutes": 999})
        assert False, "should refuse"
    except urllib.error.HTTPError as e:
        assert e.code == 400
    srv.shutdown()


def test_web_page_and_badge_info(tmp_path):
    f = flower(tmp_path)
    C.SYNC_PORT, port = 0, C.SYNC_PORT
    try:
        srv = sync_server.start(f.store, lambda d: None, state=f.api_state, today=f.api_today,
                                command=lambda k, v=None: f.events.put((k, v)))
    finally:
        C.SYNC_PORT = port
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    with urllib.request.urlopen(base + "/") as r:
        assert r.headers["Content-Type"].startswith("text/html") and b"/api/state" in r.read()
    body = {"badge_id": "b", "battery_percent": 77.0, "samples": [{"t": 1.8e9, "lux": 5000, "uvi": 0}]}
    urllib.request.urlopen(urllib.request.Request(base + "/api/sync", json.dumps(body).encode(),
                                                  {"Content-Type": "application/json"}))
    kind, info = f.events.get_nowait()
    assert kind == "badge_info" and info["battery_percent"] == 77.0 and "last_sync" in info
    srv.shutdown()


def test_oled_card_comes_and_goes(tmp_path, capsys):
    f = flower(tmp_path)
    f.handle_command("promise 20")   # a cloudy day: ~25 sun min
    f.handle_command("h cloudy")
    face = f.face.current
    f.oled_card(f._card_next + 1)
    assert f.face.current == "card" and "promise kept!" in capsys.readouterr().out
    f.oled_card(f._card_until + 0.1)
    assert f.face.current == face


def test_demo_controls_reset_and_replay_the_day(tmp_path, capsys):
    f = flower(tmp_path)
    f.handle_command("promise 40")
    f.handle_command("h cloudy")
    f.do_act("night")
    assert f.store.get_day(TODAY).get("night_advice")
    f.do_act("reset")
    rec = f.store.get_day(TODAY)
    assert "promise_min" not in rec and "night_advice" not in rec and f.store.load_samples(TODAY)
    f.do_act("morning")
    assert f.mode == "promise"
