"""Vitamin D: a personal, rough estimate of how much a person got and how far they fall short.

Three sources a day: the sun (the badge's UV dose, scaled by the personal profile), food and a
supplement (both logged on jarvis or the web page). Compared with the daily target, over the
last 7 days, because vitamin D is stored in the body and a weekly average matters more than a
single day.

Every number here is an estimate for a wellness nudge, not a medical measurement. Only a blood
test (serum 25(OH)D) says whether someone is deficient.

Sources for the constants:
- Daily targets (RDA): 600 IU for ages 1-70, 800 IU over 70. NIH Office of Dietary
  Supplements, Vitamin D fact sheet for health professionals.
- Food values: the same fact sheet's table of selected food sources.
- 1 minimal erythema dose (MED) on the whole body makes about 10,000 IU or more (Holick);
  we use 10,000, the low end, so we never promise too much.
- MED by Fitzpatrick skin type: typical values (J/m², erythemally weighted).
- Little or no vitamin D is made when the noon sun is below about 45 degrees ("vitamin D
  winter"; by that rule, in New York from late October to mid-February).
"""

from __future__ import annotations

import datetime as dt
import math

LATITUDE = 40.71                     # New York (the same as sunflower/config.py)
FULL_BODY_MED_IU = 10000
MIN_SUN_ELEVATION = 45.0             # below this at noon: almost no UVB reaches the skin

SKIN_TYPES = {                       # Fitzpatrick type -> (MED in J/m², short description)
    1: (200, "Very fair, always burns"),
    2: (250, "Fair, usually burns"),
    3: (350, "Light brown, sometimes burns"),
    4: (450, "Moderate brown, rarely burns"),
    5: (600, "Dark brown, very rarely burns"),
    6: (1000, "Deeply pigmented, never burns"),
}
EXPOSURE = {                         # how much skin the sun reaches outdoors
    "face_hands": (0.10, "Face and hands"),
    "forearms": (0.20, "Face, hands and forearms"),
    "tshirt": (0.35, "T-shirt and shorts"),
}
AGES = {                             # (daily target IU, how well the skin makes vitamin D)
    "under18": (600, 1.0),           # RDA 600 IU from age 1 to 70
    "under70": (600, 1.0),           # 18 to 70 (key kept from the first profile version)
    "70plus": (800, 0.5),            # the skin makes about half as much at 70 (less 7-DHC)
}
AGE_LABELS = {"under18": "Under 18", "under70": "18 to 70", "70plus": "Over 70"}
SUNSCREEN_FACTOR = 0.5               # daily sunscreen: as people really apply it, roughly half
DIETS = {                            # which of FOODS each diet eats
    "all": None,                     # None = every food
    "pescatarian": None,
    "vegetarian": {"mushrooms", "milk", "plant_milk", "cereal", "egg"},
    "vegan": {"mushrooms", "plant_milk", "cereal"},
}
DIET_LABELS = {"all": "Everything", "pescatarian": "Pescatarian", "vegetarian": "Vegetarian", "vegan": "Vegan"}
SUPPLEMENT_DOSES = (0, 400, 1000, 2000)

# NIH ODS table of selected food sources (IU per serving).
FOODS = [
    {"key": "salmon", "name": "Salmon", "serving": "3 oz, cooked", "iu": 570},
    {"key": "trout", "name": "Rainbow trout", "serving": "3 oz, cooked", "iu": 645},
    {"key": "mushrooms", "name": "UV mushrooms", "serving": "1/2 cup", "iu": 366},
    {"key": "milk", "name": "Fortified milk", "serving": "1 cup", "iu": 120},
    {"key": "plant_milk", "name": "Plant milk", "serving": "1 cup soy/oat, fortified", "iu": 120},
    {"key": "cereal", "name": "Fortified cereal", "serving": "1 serving", "iu": 80},
    {"key": "sardines", "name": "Sardines", "serving": "2 fish", "iu": 46},
    {"key": "egg", "name": "Egg", "serving": "1 large", "iu": 44},
    {"key": "tuna", "name": "Tuna, canned", "serving": "3 oz", "iu": 40},
]
FOOD_BY_KEY = {f["key"]: f for f in FOODS}

DEFAULT_PROFILE = {"skin": 3, "exposure": "face_hands", "age": "under70", "supplement_iu": 0,
                   "sunscreen": False, "diet": "all", "bmi30": False, "absorption": False, "set": False}


def foods_for(diet: str) -> list[dict]:
    keep = DIETS.get(diet)
    return [f for f in FOODS if keep is None or f["key"] in keep]


def clean_profile(p: dict | None) -> dict:
    """A complete, valid profile (bad or missing fields fall back to the defaults)."""
    out = dict(DEFAULT_PROFILE)
    p = p or {}
    try:
        if int(p.get("skin")) in SKIN_TYPES:
            out["skin"] = int(p["skin"])
    except (TypeError, ValueError):
        pass
    if p.get("exposure") in EXPOSURE:
        out["exposure"] = p["exposure"]
    if p.get("age") in AGES:
        out["age"] = p["age"]
    try:
        if int(p.get("supplement_iu")) in SUPPLEMENT_DOSES:
            out["supplement_iu"] = int(p["supplement_iu"])
    except (TypeError, ValueError):
        pass
    for k in ("sunscreen", "bmi30", "absorption"):
        if isinstance(p.get(k), bool):
            out[k] = p[k]
    if p.get("diet") in DIETS:
        out["diet"] = p["diet"]
    out["set"] = bool(p.get("set", out["set"]))
    return out


def noon_elevation(day: dt.date, lat: float = LATITUDE) -> float:
    """The sun's height at solar noon, in degrees (declination by the usual cosine formula)."""
    n = day.timetuple().tm_yday
    decl = 23.44 * math.sin(math.radians(360.0 * (284 + n) / 365.0))
    return 90.0 - abs(lat - decl)


def vitd_winter(day: dt.date, lat: float = LATITUDE) -> bool:
    return noon_elevation(day, lat) < MIN_SUN_ELEVATION


def target_iu(profile: dict) -> int:
    return AGES[clean_profile(profile)["age"]][0]


def sun_iu(uv_dose_j_m2: float, profile: dict, day: dt.date | None = None) -> float:
    """Vitamin D the skin could make from this UV dose, for this person. With `day` in the
    vitamin D winter it is 0: the badge's UV sensor still sees light, but too little UVB."""
    p = clean_profile(profile)
    if day is not None and vitd_winter(day):
        return 0.0
    med = SKIN_TYPES[p["skin"]][0]
    skin = EXPOSURE[p["exposure"]][0]
    age_k = AGES[p["age"]][1]
    screen = SUNSCREEN_FACTOR if p["sunscreen"] else 1.0
    return max(0.0, uv_dose_j_m2) / med * skin * FULL_BODY_MED_IU * age_k * screen


def day_report(day: dt.date, uv_dose_j_m2: float, log: list[dict], profile: dict) -> dict:
    """One day: sun, food and supplement IU against the target."""
    p = clean_profile(profile)
    entries = [e for e in log if e.get("date") == day.isoformat()]
    food = sum(e["iu"] for e in entries if e.get("food") != "supplement")
    supp = sum(e["iu"] for e in entries if e.get("food") == "supplement")
    sun = sun_iu(uv_dose_j_m2, p, day)
    total = sun + food + supp
    tgt = target_iu(p)
    return {"date": day.isoformat(), "sun_iu": round(sun), "food_iu": round(food), "supplement_iu": round(supp),
            "total_iu": round(total), "target_iu": tgt, "pct": round(min(1.0, total / tgt), 3),
            "sun_iu_if_summer": round(sun_iu(uv_dose_j_m2, p)),     # what this UV would give out of winter
            "uv_dose_j_m2": round(uv_dose_j_m2, 1), "entries": entries}


def report(today: dt.date, days: dict, log: list[dict], profile: dict, sun_minutes: dict | None = None) -> dict:
    """Today, the last 7 days and the risk of falling short.
    days: {date: {"uv_dose_j_m2": ...}} (sunflower_data day summaries); log: food/supplement
    entries [{date, food, iu, at}]; sun_minutes: {date: minutes} for the outdoor light."""
    p = clean_profile(profile)
    week = []
    for i in range(6, -1, -1):
        d = today - dt.timedelta(days=i)
        dose = (days.get(d.isoformat()) or {}).get("uv_dose_j_m2") or 0.0
        week.append(day_report(d, dose, log, p))
    tgt = target_iu(p)
    avg = sum(w["total_iu"] for w in week) / 7.0
    supp_days = sum(1 for w in week if w["supplement_iu"] > 0)
    mins = [(sun_minutes or {}).get(w["date"]) for w in week]
    known = [m for m in mins if m is not None]
    avg_min = sum(known) / len(known) if known else None
    elev = noon_elevation(today)
    winter = elev < MIN_SUN_ELEVATION

    points, reasons = 0, []
    if winter:
        points += 2
        reasons.append(f"Noon sun only {elev:.0f}°: too low for the skin to make vitamin D")
    if p["skin"] >= 5:
        points += 1
        reasons.append("Darker skin needs much more sun for the same vitamin D")
    if p["age"] == "70plus":
        points += 1
        reasons.append("After 70 the skin makes about half as much")
    if p["bmi30"]:
        points += 1
        reasons.append("A BMI of 30 or more holds vitamin D in body fat, so more is needed")
    if p["absorption"]:
        points += 1
        reasons.append("A digestive condition can absorb less from food: worth asking a doctor")
    if p["diet"] == "vegan":
        points += 1
        reasons.append("Few vegan foods have vitamin D (UV mushrooms and fortified foods do)")
    if avg < 0.5 * tgt:
        points += 2
        reasons.append(f"7-day average {avg:.0f} IU, under half of {tgt} IU")
    elif avg < tgt:
        points += 1
        reasons.append(f"7-day average {avg:.0f} IU, below {tgt} IU")
    if avg_min is not None and avg_min < 15:
        points += 1
        reasons.append(f"Little time outside this week ({avg_min:.0f} sun min a day)")
    if supp_days >= 5:
        points -= 2
        reasons.append(f"Supplement taken {supp_days} of 7 days")
    level = "high" if points >= 5 else "moderate" if points >= 3 else "low"

    t = week[-1]
    return {"profile": p, "today": t, "week": week, "target_iu": tgt,
            "week_avg_iu": round(avg), "week_gap_iu": round(max(0.0, tgt - avg)),
            "supplement_days": supp_days, "sun_min_avg": None if avg_min is None else round(avg_min, 1),
            "noon_elevation": round(elev, 1), "vitd_winter": winter,
            "risk": {"level": level, "points": points, "reasons": reasons},
            "suggestion": suggestion(tgt - t["total_iu"], max(0.0, tgt - avg), winter, p),
            "foods": foods_for(p["diet"]), "skin_types": {k: v[1] for k, v in SKIN_TYPES.items()},
            "exposure": {k: v[1] for k, v in EXPOSURE.items()},
            "ages": AGE_LABELS, "diets": DIET_LABELS,
            "sun_minutes_today": round((sun_minutes or {}).get(today.isoformat()) or 0, 1),
            "note": "Estimate only, not a medical measurement. A blood test (25(OH)D) tells for sure."}


def suggestion(today_short: float, week_gap: float, winter: bool, profile: dict) -> str:
    """One concrete, food-first line about what is left today."""
    short = max(today_short, 0.0)
    if short <= 0:
        if week_gap <= 0:
            return "On track: today's vitamin D is covered."
        return (f"Today is covered. This week still averages about {week_gap:.0f} IU a day short; "
                "a couple more days like today will fix it.")
    need = short
    menu = sorted(foods_for(profile.get("diet", "all")), key=lambda f: f["iu"])
    pick = next((f for f in menu if f["iu"] >= need), None)
    if pick:
        food = f"one serving of {pick['name'].lower()} ({pick['iu']} IU) would cover it"
    else:
        best = menu[-1]
        n = math.ceil(need / best["iu"])
        food = f"{n} servings of {best['name'].lower()} would cover it"
    sun = " The sun can't help much this time of year." if winter else ""
    supp = "" if profile.get("supplement_iu") else " Ask a doctor whether a supplement makes sense for you."
    return f"{need:.0f} IU to go today: {food}.{sun}{supp}"


def add_entry(log: list[dict], day: dt.date, food: str, supplement_iu: int, now: float) -> dict | None:
    """A new log entry for `food` (a FOODS key or "supplement"), or None if unknown."""
    if food == "supplement":
        iu = int(supplement_iu) or 1000
        name = f"Vitamin D supplement ({iu} IU)"
    elif food in FOOD_BY_KEY:
        iu, name = FOOD_BY_KEY[food]["iu"], FOOD_BY_KEY[food]["name"]
    else:
        return None
    return {"date": day.isoformat(), "food": food, "name": name, "iu": iu, "at": now}
