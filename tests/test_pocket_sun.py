"""The pocket sun: a flashlight seen by the three VCNL4040s' light sensors (no hardware)."""

from sunflower import config as C
from sunflower.app import Sunflower
from sunflower.logic.store import Store
from sunflower.pocket_sun import PocketSun, pan_for

ROOM = [1600.0, 2100.0, 3000.0]          # the room on 2026-12-07: brightest on the window side


def feed(p, rows, t0=0.0, step=0.25):
    out = []
    for i, r in enumerate(rows):
        ev = p.update(r, t0 + i * step)
        if ev:
            out.append(ev)
    return out


def lit(side, k=12.0):
    r = list(ROOM)
    r[("left", "center", "right").index(side)] *= k
    return r


def test_a_flashlight_on_each_side_and_gone():
    p = PocketSun()
    evs = feed(p, [ROOM] * 8 + [lit("left")] * 4 + [lit("right")] * 4 + [ROOM] * 6)
    assert evs == [("start", "left"), ("move", "right"), ("end", None)]


def test_one_bright_reading_is_not_a_light():
    p = PocketSun()
    assert feed(p, [ROOM] * 5 + [lit("center")] + [ROOM] * 5) == []


def test_the_room_brightening_slowly_is_not_a_light():
    """Clouds part, a lamp goes on: the room levels follow, nothing is called a pocket sun."""
    p = PocketSun()
    rows = [[v * (1 + 2.0 * i / 400) for v in ROOM] for i in range(400)]   # 3x over 100 s
    assert feed(p, rows) == []


def test_room_level_does_not_learn_the_flashlight():
    p = PocketSun()
    evs = feed(p, [ROOM] * 4 + [lit("center", 4)] * 600)    # held for 150 s
    assert evs == [("start", "center")]
    assert p.side == "center"


def test_pan_points_to_the_side():
    assert pan_for("left") < 0 < pan_for("right")
    assert pan_for("center") == 0


def test_the_flower_is_startled_dazzled_powered_up_then_dizzy(tmp_path):
    import time
    f = Sunflower(sim=True, offline=True, fast=True, store=Store(tmp_path))
    said = []
    f.voice.say = said.append
    f.face.show("neutral")
    f.pocket.side = "right"
    f.on_pocket_sun("start", "right")
    assert f.head.pan > 20
    assert f.face.current == "dazzled"
    assert said and "not the real sun" in said[0] and "count" in said[0]
    assert not any("pocket" in line.lower() for line in said)
    t0 = f._light_since
    f.light_step(t0 + 3.0)                        # still lit: 5 s of face (happy after the squint)
    assert f.face.current == "happy"
    f.light_step(t0 + 6.0)                        # ... then 5 s of the light meter
    assert f.face.current == "lightmeter"
    f.light_step(t0 + 10.5)                       # ... and round again: squint
    assert f.face.current == "dazzled"
    start_pan = f.head.pan
    f.on_pocket_sun("move", "left")               # the light moved: no jump, a humming glide
    assert f.head.pan == start_pan and f.face.current == "groove" and "hum" in f.sfx.played
    t, pans = time.monotonic(), []
    for i in range(200):
        t += 0.05
        f.light_step(t)
        pans.append(f.head.pan)
        if f._light_target is None:
            break
    steps = [abs(b - a) for a, b in zip([start_pan] + pans, pans)]
    assert max(steps) <= C.LIGHT_TURN_DEG_S * 0.07, "turned too fast"
    assert len(pans) > 20, "should take a while, not snap"
    assert f.head.pan < -20 and f.face.current == "happy"
    f.light_step(t + 4.0)
    assert f.face.current == "lightmeter"
    f.pocket.side = None
    f.on_pocket_sun("end", None)
    assert f.face.current == "dizzy"
    f.light_step(time.monotonic() + 5)
    assert f.face.current == "neutral"
    f.on_pocket_sun("start", "center")
    assert len(said) == 1, "talks again too soon"
    assert "sparkle" in f.sfx.played and "boing" in f.sfx.played


def test_no_line_says_pocket_sun():
    from sunflower.pocket_sun import LINES, LINES_FIRST
    assert all("pocket" not in x.lower() for x in (LINES_FIRST, *LINES))


def test_sim_command_makes_a_pretend_flashlight(tmp_path):
    f = Sunflower(sim=True, offline=True, fast=True, store=Store(tmp_path))
    f.handle_command("sun left")
    assert f.prox.read_light()[0] > 10 * f.prox.read_light()[1] / 2
    f.handle_command("sun off")
    assert f.prox.sim_light is None


def test_info_tells_how_bright_and_from_where():
    p = PocketSun()
    feed(p, [ROOM] * 8)
    i = p.info()
    assert not i["lit"] and i["side"] is None and i["peak"] is None and i["counted"] is False
    feed(p, [lit("left", 14)] * 3 + [lit("left", 20)] * 2, t0=10)
    i = p.info()
    assert i["lit"] and i["side"] == "left"
    assert 19 < i["ratio"] < 21 and i["peak"] >= i["ratio"]
    assert i["lux"] == round(ROOM[0] * 20 * C.LUX_PER_COUNT)
    assert [s["name"] for s in i["sensors"]] == ["left", "center", "right"]
    assert i["sensors"][0]["room_lux"] == round(ROOM[0] * C.LUX_PER_COUNT)
    assert i["since"] is not None
    feed(p, [ROOM] * 4, t0=20)
    assert not p.info()["lit"] and p.info()["since"] is None


def test_the_lightmeter_screen_draws(tmp_path):
    from sunflower.hw.face_anim import render
    p = PocketSun()
    feed(p, [ROOM] * 4 + [lit("right", 15)] * 3)
    img = render("lightmeter", 0.3, meter=p.info())
    assert img.size == (128, 32) and img.getbbox()
    right_bar = img.crop((117, 1, 126, 26))
    left_bar = img.crop((95, 1, 104, 26))
    assert sum(right_bar.getdata()) > 3 * sum(left_bar.getdata())   # the right bar is the full one
    assert render("lightmeter", 0.0).getbbox()                      # nothing measured yet: still draws


def test_the_flower_serves_its_light(tmp_path):
    import json
    import urllib.request
    from sunflower import sync_server
    f = Sunflower(sim=True, offline=True, fast=True, store=Store(tmp_path))
    feed(f.pocket, [ROOM] * 4 + [lit("center")] * 3)
    srv = sync_server.start(f.store, lambda d: None, light=f.pocket.info, port=0)
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{srv.server_address[1]}/api/light", timeout=2) as r:
            body = json.loads(r.read())
    finally:
        srv.shutdown()
    assert body["ok"] and body["lit"] and body["side"] == "center"
    assert f.api_state()["flashlight"]["side"] == "center"
