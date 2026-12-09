"""Vitamin D health station: the personal estimate (web/vitd.py) and the web API."""

import datetime as dt
import importlib
import os
import sys

WEB = os.path.join(os.path.dirname(__file__), "..", "web")
sys.path.insert(0, os.path.abspath(WEB))

import vitd  # noqa: E402

JUNE = dt.date(2026, 6, 21)
DEC = dt.date(2026, 12, 9)


def test_noon_sun_and_vitamin_d_winter_in_new_york():
    assert 25 < vitd.noon_elevation(DEC) < 28          # about 26 degrees in December
    assert vitd.noon_elevation(JUNE) > 70
    assert vitd.vitd_winter(DEC) and not vitd.vitd_winter(JUNE)


def test_darker_skin_and_age_make_less_from_the_same_sun():
    dose = 500.0                                       # J/m², a summer half hour
    fair = vitd.sun_iu(dose, {"skin": 2, "exposure": "face_hands"}, JUNE)
    dark = vitd.sun_iu(dose, {"skin": 6, "exposure": "face_hands"}, JUNE)
    older = vitd.sun_iu(dose, {"skin": 2, "exposure": "face_hands", "age": "70plus"}, JUNE)
    more_skin = vitd.sun_iu(dose, {"skin": 2, "exposure": "tshirt"}, JUNE)
    assert round(fair) == 2000                         # 500/250 MED x 10% x 10,000 IU
    assert dark == fair / 4 and older == fair / 2 and more_skin > fair
    assert vitd.sun_iu(dose, {"skin": 2}, DEC) == 0    # winter: the sun makes none


def test_report_adds_food_and_supplement_and_rates_the_risk():
    log = [vitd.add_entry([], DEC, "salmon", 0, 1.0), vitd.add_entry([], DEC, "egg", 0, 2.0)]
    r = vitd.report(DEC, {}, log, {"skin": 5, "supplement_iu": 1000, "set": True})
    assert r["today"]["food_iu"] == 614 and r["today"]["sun_iu"] == 0
    assert r["target_iu"] == 600 and r["vitd_winter"]
    assert r["week_avg_iu"] == round(614 / 7)
    assert r["risk"]["level"] == "high"                # winter + darker skin + a low week
    supp = [vitd.add_entry([], DEC - dt.timedelta(days=i), "supplement", 1000, 1.0) for i in range(7)]
    r2 = vitd.report(DEC, {}, supp, {"skin": 3, "supplement_iu": 1000})
    assert r2["today"]["supplement_iu"] == 1000 and r2["risk"]["level"] == "low"
    assert r2["suggestion"].startswith("On track")


def test_suggestion_names_a_food_and_bad_profiles_fall_back():
    r = vitd.report(DEC, {}, [], {"skin": 3})
    assert "salmon" in r["suggestion"] or "trout" in r["suggestion"]
    assert vitd.clean_profile({"skin": 9, "exposure": "x", "age": "?", "supplement_iu": 7}) == \
        {**vitd.DEFAULT_PROFILE}
    assert vitd.add_entry([], DEC, "pizza", 0, 1.0) is None


def test_web_api_profile_food_undo(tmp_path, monkeypatch):
    monkeypatch.setenv("DLIGHT_SUNFLOWER_DATA", str(tmp_path / "flower"))
    monkeypatch.setenv("DLIGHT_WEB_STATE", str(tmp_path / "web_state.json"))
    monkeypatch.setenv("DLIGHT_DEMO_URL", "http://127.0.0.1:9")     # no flower: fire-and-forget
    app = importlib.import_module("app")
    app = importlib.reload(app)
    app.store = app.Store(str(tmp_path / "web_state.json"))
    c = app.app.test_client()
    r = c.post("/api/health/profile", json={"skin": 4, "exposure": "forearms", "supplement_iu": 1000}).get_json()
    assert r["ok"] and {k: r["health"]["profile"][k] for k in ("skin", "exposure", "age", "supplement_iu", "set")} \
        == {"skin": 4, "exposure": "forearms", "age": "under70", "supplement_iu": 1000, "set": True}
    r = c.post("/api/health/profile", json={"reset": True}).get_json()
    assert r["health"]["profile"]["set"] is False
    c.post("/api/health/profile", json={"skin": 4, "exposure": "forearms", "supplement_iu": 1000})
    r = c.post("/api/health/food", json={"food": "salmon", "source": "jarvis"}).get_json()
    assert r["entry"]["iu"] == 570 and r["health"]["today"]["food_iu"] == 570
    r = c.post("/api/health/food", json={"food": "supplement"}).get_json()
    assert r["health"]["today"]["supplement_iu"] == 1000
    assert c.post("/api/health/food", json={"food": "pizza"}).status_code == 400
    r = c.post("/api/health/food", json={"undo": True}).get_json()
    assert r["removed"]["food"] == "supplement" and r["health"]["today"]["total_iu"] == 570
    st = c.get("/api/state").get_json()
    assert st["health"]["today"]["food_iu"] == 570 and st["health"]["profile_set"]


def test_demo_week_fills_and_clears_only_itself(tmp_path, monkeypatch):
    monkeypatch.setenv("DLIGHT_SUNFLOWER_DATA", str(tmp_path / "flower"))
    monkeypatch.setenv("DLIGHT_DEMO_URL", "http://127.0.0.1:9")
    app = importlib.reload(importlib.import_module("app"))
    app.store = app.Store(str(tmp_path / "web_state.json"))
    c = app.app.test_client()
    c.post("/api/health/food", json={"food": "salmon"})          # a real entry stays
    r = c.post("/api/demo/vitd", json={"action": "fill"}).get_json()
    assert r["added"] == sum(len(m) for _, m in app.DEMO_MEALS)
    assert r["health"]["week_avg_iu"] > 200 and r["health"]["supplement_days"] == 2
    assert r["health"]["today"]["food_iu"] == 570 + 164
    r = c.post("/api/demo/vitd", json={"action": "clear"}).get_json()
    assert r["removed"] == r["added"] + 0 or r["removed"] > 0
    assert r["health"]["today"]["food_iu"] == 570


def test_detailed_profile_sunscreen_diet_and_risk_factors():
    base = {"skin": 2, "exposure": "face_hands"}
    assert vitd.sun_iu(500, {**base, "sunscreen": True}, JUNE) == vitd.sun_iu(500, base, JUNE) / 2
    vegan = vitd.report(DEC, {}, [], {**base, "diet": "vegan", "bmi30": True, "absorption": True})
    assert {f["key"] for f in vegan["foods"]} == {"mushrooms", "plant_milk", "cereal"}
    assert "mushrooms" in vegan["suggestion"] and "salmon" not in vegan["suggestion"]
    assert vegan["risk"]["points"] >= 2 + 3 and vegan["risk"]["level"] == "high"
    assert vitd.clean_profile({"age": "under18", "sunscreen": "yes"})["sunscreen"] is False
    assert vitd.target_iu({"age": "under18"}) == 600
