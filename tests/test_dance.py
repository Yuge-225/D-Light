"""Dancing with jarvis's rhythm game, and the idle gestures (no hardware)."""

import json
import time

from sunflower import config as C
from sunflower import dance
from sunflower.app import Sunflower
from sunflower.logic.store import Store


def test_pose_stays_small_whatever_happens():
    d = dance.Dance(t0=1000.0, bpm=132, duration_s=50, rest_lift=0.55)
    for i in range(0, 5000):
        now = 995.0 + i * 0.013
        if i % 37 == 0:
            d.hit("perfect" if i % 2 else "miss", i // 37, now)
        pan, lift, left, right = d.pose(now)
        assert abs(pan) <= C.RHYTHM_SWAY_DEG * 1.5 + 1e-9
        assert abs(lift - 0.55) <= C.RHYTHM_NOD * 2 + 1e-9
        assert 0.0 <= left <= 0.85 and 0.0 <= right <= 0.85


def test_the_nod_lands_on_the_beat():
    d = dance.Dance(t0=1000.0, bpm=120, duration_s=30, rest_lift=0.5)
    on_beat = d.pose(1000.0 + 4 * 0.5)[1]          # beat 4
    between = d.pose(1000.0 + 4.5 * 0.5)[1]
    assert on_beat < between                        # dips on the beat


def test_a_perfect_hit_hops_and_a_miss_wobbles():
    d = dance.Dance(t0=1000.0, bpm=120, duration_s=30, rest_lift=0.5)
    t = 1000.0 + 3.25 * 0.5                         # between beats
    calm = d.pose(t)
    d.hit("perfect", 5, t)
    assert d.pose(t + 0.02)[1] > calm[1]
    d2 = dance.Dance(t0=1000.0, bpm=120, duration_s=30, rest_lift=0.5)
    d2.hit("miss", 0, t)
    assert d2.pose(t + 0.03)[0] != calm[0]


def test_parse_checks_the_datagrams():
    now = time.time()
    ok = dance.parse(json.dumps({"ev": "start", "t0": now + 3, "bpm": 132, "duration_s": 50}).encode())
    assert ok and ok["bpm"] == 132
    assert dance.parse(json.dumps({"ev": "start", "t0": now + 3600, "bpm": 132}).encode()) is None
    assert dance.parse(b"not json") is None
    assert dance.parse(json.dumps({"ev": "hit", "verdict": "great"}).encode()) is None
    assert dance.parse(json.dumps({"ev": "hit", "verdict": "good", "combo": 3}).encode())["combo"] == 3


def test_a_whole_round_on_the_flower(tmp_path):
    f = Sunflower(sim=True, offline=True, fast=True, store=Store(tmp_path))
    f.face.show("neutral")
    now = time.time()
    f.on_rhythm({"ev": "start", "t0": now, "bpm": 132.0, "duration_s": 40.0, "title": "test"})
    assert f.mode == "rhythm" and f.face.current == "groove"
    f.dance_step(time.monotonic())
    for i in range(1, 11):
        f.on_rhythm({"ev": "hit", "verdict": "perfect", "combo": i})
    assert f.sfx.played[-1] == "combo" and "perfect" in f.sfx.played
    f.on_rhythm({"ev": "hit", "verdict": "miss", "combo": 0})
    assert f.face.current == "surprised"
    f.dance_step(time.monotonic() + 1)
    assert f.face.current == "groove"
    f.on_rhythm({"ev": "end", "grade": "A", "aborted": False})
    assert f.mode == "idle" and f.face.current == "love" and f.sfx.played[-1] == "fanfare"


def test_no_end_message_stops_the_dance(tmp_path):
    f = Sunflower(sim=True, offline=True, fast=True, store=Store(tmp_path))
    f.on_rhythm({"ev": "start", "t0": time.time() - 100, "bpm": 120.0, "duration_s": 30.0})
    f.dance_step(time.monotonic())
    assert f.mode == "idle" and f.dance is None


def test_busy_flower_does_not_dance(tmp_path):
    f = Sunflower(sim=True, offline=True, fast=True, store=Store(tmp_path))
    f.mode = "promise"
    f.on_rhythm({"ev": "start", "t0": time.time(), "bpm": 120.0, "duration_s": 30.0})
    assert f.mode == "promise" and f.dance is None


def test_every_idle_gesture_runs_and_puts_the_face_back(tmp_path):
    f = Sunflower(sim=True, offline=True, fast=True, store=Store(tmp_path))
    f.face.show("neutral")
    for g in ("look", "hum", "peek", "yawn"):
        f.idle_gesture(g)
        assert f.face.current == "neutral", g
        assert abs(f.head.pan) < 1 and abs(f.head.lift - f.rest_lift) < 0.2
