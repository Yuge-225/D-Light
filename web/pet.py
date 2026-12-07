"""The tamagotchi rules: history in, the flower's whole state out.

compute_state() is a pure function of the history, so the page, the
physical flower and any test all see the same thing. Change the numbers
below to tune the game.
"""

import datetime as dt
import math

import sunflower_data

DEFAULT_GOAL = sunflower_data.BRIGHT_TARGET_MIN   # same "enough" as the physical flower (30)
DEBT_INTEREST = 0.10       # per recorded day, on the debt carried over

# Growth: total sun minutes ever collected -> stage.
STAGES = [
    (0, "seed"),
    (30, "sprout"),
    (120, "bud"),
    (300, "bloom"),
    (600, "giant"),
]

LATITUDE, LONGITUDE = 40.75, -73.95   # New York, same as the badge's generator


# --- sun position (NOAA low-accuracy formulas, same as fake_badge_data.py) ----

def solar_elevation_deg(when_utc):
    doy = when_utc.timetuple().tm_yday
    hour = when_utc.hour + when_utc.minute / 60 + when_utc.second / 3600
    g = 2 * math.pi / 365 * (doy - 1 + (hour - 12) / 24)
    eqtime = 229.18 * (0.000075 + 0.001868 * math.cos(g) - 0.032077 * math.sin(g)
                       - 0.014615 * math.cos(2 * g) - 0.040849 * math.sin(2 * g))
    decl = (0.006918 - 0.399912 * math.cos(g) + 0.070257 * math.sin(g)
            - 0.006758 * math.cos(2 * g) + 0.000907 * math.sin(2 * g)
            - 0.002697 * math.cos(3 * g) + 0.00148 * math.sin(3 * g))
    true_solar_min = hour * 60 + eqtime + 4 * LONGITUDE
    hour_angle = math.radians(true_solar_min / 4 - 180)
    lat = math.radians(LATITUDE)
    cos_zenith = (math.sin(lat) * math.sin(decl)
                  + math.cos(lat) * math.cos(decl) * math.cos(hour_angle))
    return 90 - math.degrees(math.acos(max(-1.0, min(1.0, cos_zenith))))


def sun_times(date, tz):
    """(sunrise, sunset) as HH:MM local, found by scanning the day per minute."""
    start = dt.datetime.combine(date, dt.time(0, 0), tzinfo=tz)
    rise = sett = None
    prev = None
    for m in range(0, 24 * 60, 2):
        t = start + dt.timedelta(minutes=m)
        up = solar_elevation_deg(t.astimezone(dt.timezone.utc)) > -0.833
        if prev is not None and up != prev:
            if up and rise is None:
                rise = t.strftime("%H:%M")
            elif not up:
                sett = t.strftime("%H:%M")
        prev = up
    return rise, sett


# --- rules --------------------------------------------------------------------

def stage_for(xp):
    name, nxt = STAGES[0][1], None
    for i, (need, stage) in enumerate(STAGES):
        if xp >= need:
            name = stage
            nxt = STAGES[i + 1][0] if i + 1 < len(STAGES) else None
    return name, nxt


def compute_state(days, web, now, tz):
    """days: {date: summary} from sunflower_data; web: the Store snapshot."""
    promises = web["promises"]
    goals = sorted(web.get("goals", []), key=lambda g: g["from"])
    real_today = now.astimezone(tz).date()
    # Ignore anything filed after today (a wrong Pi clock), so "today" is the real day.
    dates = sorted(d for d in days if d <= real_today.isoformat())
    today = real_today
    today_s = today.isoformat()

    def goal(d):
        """The goal set on the page (the latest one from on or before d); an old
        per-day promise wins for its own day."""
        if d in promises:
            return promises[d]
        g = DEFAULT_GOAL
        for entry in goals:
            if entry["from"] <= d:
                g = entry["minutes"]
        return g

    # Debt and streak walk through the recorded days in order.
    debt, streak, best_streak, met_days = 0.0, 0, 0, 0
    ledger = []
    for d in dates:
        sun, g = days[d]["sun_minutes"], goal(d)
        debt = max(0.0, debt * (1 + DEBT_INTEREST) + g - sun)
        met = sun >= g
        streak = streak + 1 if met else 0
        best_streak = max(best_streak, streak)
        met_days += met
        ledger.append({"date": d, "sun": round(sun), "goal": g, "met": met, "debt_after": round(debt, 1),
                       "uvi": round(days[d].get("max_uvi") or 0, 1)})

    xp = round(sum(days[d]["sun_minutes"] for d in dates))
    stage, next_at = stage_for(xp)

    today_day = days.get(today_s)
    today_sun = round(today_day["sun_minutes"]) if today_day else 0
    today_goal = goal(today_s)
    energy = min(100, round(100 * today_sun / today_goal)) if today_goal else 100

    # Health looks at the last three recorded days, so one bad day is forgivable.
    recent = dates[-3:]
    ratio = (sum(min(1.5, days[d]["sun_minutes"] / max(1, goal(d))) for d in recent) / len(recent)) if recent else 1.0
    if ratio >= 1:
        health = "thriving"
    elif ratio >= 0.6:
        health = "okay"
    elif ratio >= 0.25:
        health = "thirsty"
    else:
        health = "wilting"
    sulking = len(recent) == 3 and all(days[d]["sun_minutes"] < 0.5 * goal(d) for d in recent)

    sunrise, sunset = sun_times(today, tz)
    local_now = now.astimezone(tz)
    hhmm = local_now.strftime("%H:%M")
    # Bedtime follows the sunflower program's routine (20:00-06:00), not sunset:
    # in December the sun sets before people even get home to dock.
    is_night = not (sunflower_data.MORNING_START_H <= local_now.hour < sunflower_data.NIGHT_START_H)
    minutes_to_sunset = None
    if sunset and today == real_today and hhmm < sunset:
        h, m = map(int, sunset.split(":"))
        minutes_to_sunset = (h * 60 + m) - (local_now.hour * 60 + local_now.minute)

    achievements = []
    if any(days[d]["morning_sun_minutes"] >= 10 for d in dates):
        achievements.append({"id": "early_bird", "name": "Early Bird", "desc": "10+ sun minutes before 10am"})
    if any(days[d]["max_lux"] >= 10000 for d in dates):
        achievements.append({"id": "sun_hunter", "name": "Sun Hunter", "desc": "Found 10,000+ lux"})
    if best_streak >= 3:
        achievements.append({"id": "streak_3", "name": "3-Day Streak", "desc": "Hit your goal 3 days in a row"})
    if xp >= 300:
        achievements.append({"id": "first_bloom", "name": "First Bloom", "desc": "Grew into a full sunflower"})
    if debt == 0 and len(dates) >= 2 and any(l["debt_after"] > 0 for l in ledger):
        achievements.append({"id": "debt_free", "name": "Debt Free", "desc": "Paid back all your sunlight debt"})

    # Replay data for today: sun minutes and mean lux per hour.
    hourly = []
    if today_day:
        for h in today_day["hourly"]:
            hourly.append({"hour": h["hour"], "sun_minutes": round(h["sun_minutes"]),
                           "avg_lux": round(h["lux_sum"] / h["n"]) if h["n"] else None})

    history = [{"date": l["date"], "sun": l["sun"], "goal": l["goal"], "met": l["met"]} for l in ledger[-14:]]

    state = {
        "today": today_s,
        "stage": stage,
        "xp": xp,
        "next_stage_at": next_at,
        "health": health,
        "sulking": sulking,
        "today_sun": today_sun,
        "today_goal": today_goal,
        "today_promised": False,           # the morning knob promise is gone: one goal, set on the page
        "goal_set_on_page": bool(goals),
        "today_docked": today_day is not None,
        "energy": energy,
        "debt": round(debt),
        "streak": streak,
        "best_streak": best_streak,
        "days_recorded": len(dates),
        "days_met": met_days,
        "sunrise": sunrise,
        "sunset": sunset,
        "is_night": is_night,
        "minutes_to_sunset": minutes_to_sunset,
        "today_detail": None if not today_day else {
            "morning_sun": round(today_day["morning_sun_minutes"]),
            "max_lux": round(today_day["max_lux"]),
            "peak_time": today_day["peak_time"],
            "max_uvi": today_day["max_uvi"],
            "first_sun": today_day["first_sun"],
            "last_sun": today_day["last_sun"],
            "flower_state": today_day["flower_state"],
            "vitd_iu": today_day["vitd_iu"],
            "samples": today_day["samples"],
        },
        "hourly": hourly,
        "history": history,
        "calendar": [{k: l[k] for k in ("date", "sun", "goal", "met", "uvi")} for l in ledger],
        "achievements": achievements,
        "last_event_id": web["events"][-1]["id"] if web["events"] else 0,
    }
    state["message"] = message_for(state)
    return state


def message_for(s):
    """One line the flower says. The physical flower can speak the same line."""
    if s["today_detail"] and s["today_detail"]["flower_state"] == "too_much":
        return "That's a lot of UV today! Sunscreen next time, okay?"
    if s["sulking"]:
        return "Hmph. Three dark days in a row. I'm not looking at you."
    if not s["today_docked"]:
        if s["is_night"]:
            return "Zzz... it's late. Dim your lights, and dock your badge."
        if s["debt"] > 0:
            return f"You owe me {s['debt']} minutes of sunlight. Dock your badge tonight!"
        if s["minutes_to_sunset"] is not None:
            return f"{s['minutes_to_sunset']} minutes of daylight left. Go find some sun!"
        return "Wear your badge and bring me some sunlight!"
    if s["today_sun"] >= s["today_goal"]:
        if s["debt"] == 0:
            return f"{s['today_sun']} sun minutes! I'm glowing!"
        return f"{s['today_sun']} sun minutes, nice! Still {s['debt']} minutes of debt to go."
    return f"Only {s['today_sun']} of {s['today_goal']} minutes today... I'm hungry."
