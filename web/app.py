"""D-Light web flower: a tamagotchi fed by the sunlight your badge collects.

It sits beside the teammates' sunflower program on the Pi and only reads its
data folder, so nothing in the badge, the bridge or the sunflower changes:

    badge --USB--> badge_dock.py --POST :8765/api/sync--> sunflower program
                                                            |
                                    <data>/samples/YYYY-MM-DD.jsonl
                                                            |
                                         this server (reads) --> web page

Run on the Pi:
    pip install flask
    SUNFLOWER_REPO=~/IDD_Final_Project python3 app.py     # http://<pi>:8000
"""

import datetime as dt
import importlib.util
import json
import os
import subprocess
import threading
import time
import urllib.error
import urllib.request
from zoneinfo import ZoneInfo

from flask import Flask, jsonify, request, send_from_directory

import pet
import sunflower_data
import vitd
from store import Store

HERE = os.path.dirname(os.path.abspath(__file__))
TZ = ZoneInfo(os.environ.get("DLIGHT_TZ", "America/New_York"))
FLOWER_DATA = os.path.expanduser(os.environ.get("DLIGHT_SUNFLOWER_DATA", sunflower_data.default_data_dir()))
DEMO_URL = os.environ.get("DLIGHT_DEMO_URL", "http://127.0.0.1:8766")   # flower_demo.py
FAKE_GENERATOR = os.environ.get(
    "DLIGHT_FAKE_GENERATOR", os.path.join(HERE, "..", "badge", "tools", "fake_badge_data.py"))

app = Flask(__name__, static_folder="static")
store = Store(os.path.join(HERE, "data", "web_state.json"))
flower = sunflower_data.SunflowerData(FLOWER_DATA)


# --- watch the sunflower's data folder: a changed day file = the flower was fed ---

class Watcher:
    def __init__(self):
        self.seen = flower.signatures()   # what was there at start-up is not "new"
        self.lock = threading.Lock()

    def check(self):
        with self.lock:
            now = flower.signatures()
            changed = sorted(d for d, sig in now.items() if self.seen.get(d) != sig)
            self.seen = now
        if changed:
            days = flower.days()
            for d in changed:
                if d in days:
                    store.add_event("feed", date=d, sun_minutes=round(days[d]["sun_minutes"]),
                                    samples=days[d]["samples"])
                    print(f"[watch] {d}: fed, {round(days[d]['sun_minutes'])} bright minutes")

    def accept_current(self):
        """After the web page itself wrote files (demo week), don't animate them."""
        with self.lock:
            self.seen = flower.signatures()


watcher = Watcher()


def watch_loop():
    while True:
        try:
            watcher.check()
        except Exception as e:   # a half-written line, a missing folder...
            print(f"[watch] {e}")
        time.sleep(1.5)


def with_live_sun(days, today):
    """Today's stored minutes plus the light the docked badge measured live since its last
    sync, so the page's progress moves while a light shines on the badge. The next sync
    stores those minutes (today's file changes) and the live part starts again from 0."""
    extra = live.dose_for(today, flower.signatures().get(today))
    if extra <= 0:
        return days, 0.0
    days = dict(days)
    day = dict(days.get(today) or sunflower_data.summarize_day(today, []))
    day["sun_minutes"] = day["sun_minutes"] + extra
    days[today] = day
    return days, extra


def state_now():
    web = store.snapshot()
    now = dt.datetime.now(dt.timezone.utc)
    days, extra = with_live_sun(flower.days(), now.astimezone(TZ).date().isoformat())
    s = pet.compute_state(days, web, now, TZ)
    s["live_sun"] = round(extra, 2)       # of today_sun: measured live, not yet synced
    today = s["today"]
    todays = [e for e in web["events"] if e.get("date") == today]
    s["morning"] = next((e for e in reversed(todays) if e["type"] == "morning"), None)
    s["summary"] = next((e for e in reversed(todays) if e["type"] == "summary"), None)
    start = web.get("day_start") or {}
    s["day_start_min"] = start.get("minute", 0) if start.get("date") == today else 0
    s["live_now"] = live.latest()
    h = health_now(web, days)
    s["health"] = {"today": {k: v for k, v in h["today"].items() if k != "entries"},
                   "week_avg_iu": h["week_avg_iu"], "week_gap_iu": h["week_gap_iu"],
                   "risk": h["risk"]["level"], "vitd_winter": h["vitd_winter"],
                   "noon_elevation": h["noon_elevation"], "profile_set": h["profile"]["set"],
                   "suggestion": h["suggestion"]}
    return s


def health_now(web=None, days=None):
    """The vitamin D report: profile + badge UV + food/supplement log (web/vitd.py)."""
    web = web or store.snapshot()
    today = dt.datetime.now(TZ).date()
    extra = 0.0
    if days is None:                      # jarvis asks: today's minutes include the docked badge, live
        days, extra = with_live_sun(flower.days(), today.isoformat())
    minutes = {d: v["sun_minutes"] for d, v in days.items()}
    rep = vitd.report(today, days, web.get("vitd_log", []), web.get("health_profile"), minutes)
    rep["live_sun"] = round(extra, 2)
    rep["live_now"] = live.latest()       # {"t", "lux", "uvi"} while the badge streams, else None
    return rep


# --- live light from the docked badge (badge_dock.py posts it, the page draws it) ---

class Live:
    """The last two minutes of readings, kept in memory only."""
    KEEP_S = 120

    def __init__(self):
        self.lock = threading.Lock()
        self.points = []          # (t, lux, uvi)
        self.dose, self.dose_key = 0.0, None   # sun minutes measured live since the last sync

    def add(self, t, lux, uvi):
        with self.lock:
            if self.points:           # each reading counts until the next (at most 5 s), by strength
                gap = min(5.0, max(0.0, t - self.points[-1][0]))
                self.dose += gap * sunflower_data.sun_weight(lux) / 60.0
            self.points.append((t, lux, uvi))
            cut = time.time() - self.KEEP_S
            while self.points and self.points[0][0] < cut:
                self.points.pop(0)

    def since(self, t0):
        with self.lock:
            return [p for p in self.points if p[0] > t0]

    def dose_for(self, day, signature):
        """The live minutes for `day`; 0 again after a new day or a sync (the file changed)."""
        with self.lock:
            key = (day, signature)
            if key != self.dose_key:
                self.dose, self.dose_key = 0.0, key
            return self.dose

    def latest(self):
        with self.lock:
            if self.points and time.time() - self.points[-1][0] < 5:
                t, lux, uvi = self.points[-1]
                return {"t": t, "lux": lux, "uvi": uvi}
        return None


live = Live()


# --- pages and API --------------------------------------------------------------

@app.get("/")
def index():
    return send_from_directory(app.static_folder, "index.html")


# Who polls /api/state: jarvis does it every 3 s from the other Pi, so this is its heartbeat.
pollers = {}          # remote address -> last poll time (memory only)


def note_poller():
    """jarvis polls from the other Pi with urllib: that is its heartbeat on the Devices page."""
    addr = request.remote_addr or "?"
    if addr not in ("127.0.0.1", "::1") and "urllib" in (request.headers.get("User-Agent") or "").lower():
        pollers[addr] = time.time()


@app.get("/api/state")
def api_state():
    note_poller()
    s = state_now()
    s["data_folder"] = FLOWER_DATA
    s["chats"] = [e for e in store.snapshot()["events"] if e["type"] == "chat"][-4:]
    s["server_now"] = time.time()
    return jsonify(s)


@app.post("/api/chat")
def api_chat():
    """flower_plus.py reports each exchange here, so the page can show what was heard."""
    body = request.get_json(silent=True) or {}
    heard, answer = str(body.get("heard", ""))[:500], str(body.get("answer", ""))[:800]
    return jsonify({"ok": True, "event": store.add_event("chat", heard=heard, answer=answer)})


@app.get("/api/events")
def api_events():
    return jsonify(store.events_since(int(request.args.get("since", 0))))


@app.post("/api/goal")
@app.post("/api/promise")          # old name, same thing
def api_goal():
    """The daily goal, set only here: the flower reads it, the badge gets it from the bridge."""
    try:
        minutes = int((request.get_json(silent=True) or {}).get("minutes", pet.DEFAULT_GOAL))
    except (TypeError, ValueError):
        return jsonify({"ok": False, "error": "minutes must be a number"}), 400
    minutes = max(5, min(240, minutes))
    return jsonify({"ok": True, "event": store.set_goal(state_now()["today"], minutes)})


@app.post("/api/flower/event")
def api_flower_event():
    """flower_plus.py reports the morning plan and the docking summary, so the page shows them."""
    body = request.get_json(silent=True) or {}
    kind = body.get("type")
    if kind not in ("morning", "summary", "newday_done"):
        return jsonify({"ok": False, "error": "type must be morning or summary"}), 400
    keep = {k: body[k] for k in ("title", "body", "speech", "activity", "source", "weather", "got", "goal", "low")
            if k in body}
    if "speech" in keep:
        keep["speech"] = str(keep["speech"])[:1200]
    return jsonify({"ok": True, "event": store.add_event(kind, date=state_now()["today"], **keep)})


@app.get("/api/health")
def api_health():
    note_poller()                         # the health station on jarvis polls here
    return jsonify(health_now())


@app.post("/api/health/profile")
def api_health_profile():
    """The personal vitamin D profile, from jarvis's first-run questions or the web page."""
    body = request.get_json(silent=True) or {}
    if body.get("reset"):                 # start over: jarvis asks the questions again
        store.set_health_profile(None)
        store.add_event("health_profile", reset=True)
        return jsonify({"ok": True, "health": health_now()})
    old = store.snapshot().get("health_profile") or {}
    prof = vitd.clean_profile({**old, **body, "set": True})
    store.set_health_profile(prof)
    store.add_event("health_profile", **{k: v for k, v in prof.items() if k != "set"})
    return jsonify({"ok": True, "health": health_now()})


@app.post("/api/health/food")
def api_health_food():
    """Log a food or the supplement ({"food": key}), or take back today's last one ({"undo": true})."""
    body = request.get_json(silent=True) or {}
    today = dt.datetime.now(TZ).date()
    if body.get("undo"):
        gone = store.undo_vitd(today.isoformat())
        return jsonify({"ok": True, "removed": gone, "health": health_now()})
    prof = vitd.clean_profile(store.snapshot().get("health_profile"))
    entry = vitd.add_entry([], today, str(body.get("food", "")), prof["supplement_iu"], time.time())
    if entry is None:
        return jsonify({"ok": False, "error": "unknown food",
                        "foods": [f["key"] for f in vitd.FOODS] + ["supplement"]}), 400
    entry["source"] = str(body.get("source", "web"))[:20]
    entry = store.add_vitd(entry)
    store.add_event("vitd", date=today.isoformat(), food=entry["food"], name=entry["name"], iu=entry["iu"])
    tell_flower("vitd")                   # the flower says something about it (best effort)
    return jsonify({"ok": True, "entry": entry, "health": health_now()})


# A believable week of eating for the demo: (days ago, [(hour, food)]). Today is left part-way,
# so logging one more food on jarvis visibly fills the ring. The week averages a bit under
# 600 IU (risk "moderate"), so there is a gap to talk about.
DEMO_MEALS = [
    (6, [(8, "egg"), (8, "milk")]),
    (5, [(8, "supplement"), (13, "tuna")]),
    (4, [(8, "cereal"), (8, "milk")]),
    (3, [(8, "supplement"), (8, "egg")]),
    (2, [(8, "egg"), (12, "plant_milk"), (19, "sardines")]),
    (1, [(19, "trout")]),
    (0, [(8, "egg"), (8, "milk")]),
]


@app.post("/api/demo/vitd")
def api_demo_vitd():
    """{"action": "fill"}: a demo week of food and pills (source "demo"); "clear": remove it."""
    action = (request.get_json(silent=True) or {}).get("action", "fill")
    removed = store.clear_vitd("demo")
    added = 0
    if action == "fill":
        prof = vitd.clean_profile(store.snapshot().get("health_profile"))
        today = dt.datetime.now(TZ).date()
        for ago, meals in DEMO_MEALS:
            day = today - dt.timedelta(days=ago)
            for hour, food in meals:
                at = dt.datetime.combine(day, dt.time(hour, 10), tzinfo=TZ).timestamp()
                if ago == 0 and at > time.time():
                    at = time.time() - 60
                e = vitd.add_entry([], day, food, prof["supplement_iu"], at)
                e["source"] = "demo"
                store.add_vitd(e)
                added += 1
    elif action != "clear":
        return jsonify({"ok": False, "error": "action must be fill or clear"}), 400
    return jsonify({"ok": True, "added": added, "removed": removed, "health": health_now()})


def tell_flower(cmd):
    """Fire-and-forget: ask the flower's demo wrapper to act on cmd (it may not be running)."""
    def go():
        try:
            req = urllib.request.Request(DEMO_URL + "/demo", json.dumps({"cmd": cmd}).encode(),
                                         {"Content-Type": "application/json"})
            urllib.request.urlopen(req, timeout=3).close()
        except (urllib.error.URLError, OSError):
            pass
    threading.Thread(target=go, daemon=True).start()


@app.post("/api/live")
def api_live_post():
    body = request.get_json(silent=True) or {}
    pts = body.get("points") or [body]
    for p in pts[-40:]:
        try:
            live.add(float(p.get("t") or time.time()), max(0.0, float(p["lux"])), max(0.0, float(p.get("uvi") or 0)))
        except (KeyError, TypeError, ValueError):
            continue
    return jsonify({"ok": True})


@app.get("/api/live")
def api_live_get():
    try:
        since = float(request.args.get("since") or 0)
    except ValueError:
        since = 0.0
    pts = [{"t": t, "lux": round(lux, 1), "uvi": uvi} for t, lux, uvi in live.since(since)]
    return jsonify({"now": time.time(), "points": pts})


@app.get("/api/flashlight")
def api_flashlight():
    """The flower's three light sensors now (a flashlight shone at it: fun, never counted)."""
    try:
        with urllib.request.urlopen(FLOWER_URL + "/api/light", timeout=1.5) as r:
            return jsonify(json.loads(r.read().decode()))
    except (urllib.error.URLError, OSError, ValueError):
        return jsonify({"ok": False, "error": "flower not reachable"})



# --- the three pages: the flower's twin, device status, calendar, chats ------------

@app.get("/api/flower")
def api_flower():
    """The physical flower's state now (face, head, leaves, screen, badge), for its twin."""
    try:
        with urllib.request.urlopen(FLOWER_URL + "/api/state", timeout=1.5) as r:
            st = json.loads(r.read().decode())
        st["ok"] = True
        return jsonify(st)
    except (urllib.error.URLError, OSError, ValueError):
        return jsonify({"ok": False, "error": "flower not reachable"})


SERVICES = ("sunflower", "dlight-web", "badge-dock")
_net = {"at": 0.0, "weather": None}


def _service(name):
    """The Pi runs them as user services (systemctl --user); fall back to system ones."""
    state = "unknown"
    for scope in (["--user"], []):
        try:
            out = subprocess.run(["systemctl", *scope, "is-active", name], capture_output=True, text=True, timeout=2)
        except (OSError, subprocess.SubprocessError):
            continue
        state = out.stdout.strip() or state
        if state == "active":
            break
    return state


def _read(path):
    try:
        with open(path) as f:
            return f.read().strip()
    except OSError:
        return None


def _weather_ok():
    """Can the Pi reach the weather service? Checked at most every 5 minutes."""
    if time.time() - _net["at"] > 300:
        try:
            urllib.request.urlopen("https://api.open-meteo.com/v1/forecast?latitude=40.75&longitude=-73.95"
                                   "&current=temperature_2m", timeout=3).close()
            _net["weather"] = True
        except (urllib.error.URLError, OSError):
            _net["weather"] = False
        _net["at"] = time.time()
    return _net["weather"]


@app.get("/api/devices")
def api_devices():
    now = time.time()
    up = _read("/proc/uptime")
    temp = _read("/sys/class/thermal/thermal_zone0/temp")
    try:
        with urllib.request.urlopen(FLOWER_URL + "/api/state", timeout=1.5) as r:
            fl = json.loads(r.read().decode())
    except (urllib.error.URLError, OSError, ValueError):
        fl = None
    live_pt = live.latest()
    seen = max(pollers.values()) if pollers else None
    events = store.snapshot()["events"]
    try:
        import talk
        key, prov = bool(talk.api_key()), talk.provider()
    except Exception:
        key, prov = False, None
    return jsonify({
        "now": now,
        "pi": {"services": {n: _service(n) for n in SERVICES},
               "uptime_s": float(up.split()[0]) if up else None,
               "cpu_c": round(int(temp) / 1000, 1) if temp and temp.isdigit() else None,
               "flower_ok": fl is not None,
               "flower_mode": fl and fl.get("mode"), "flower_face": fl and fl.get("face"),
               "data_folder": FLOWER_DATA},
        "badge": {"docked": fl and fl.get("badge_docked"), "info": (fl or {}).get("badge") or {},
                  "transfer": fl and fl.get("transfer"),
                  "live": live_pt, "last_feed": next((e for e in reversed(events) if e["type"] == "feed"), None)},
        "jarvis": {"last_poll": seen, "ago_s": None if seen is None else round(now - seen, 1),
                   "last_joy": next((e["at"] for e in reversed(events) if e["type"] == "joy"), None)},
        "internet": {"ai_key": key, "provider": prov, "weather": _weather_ok(),
                     "last_ai": next((e["at"] for e in reversed(events)
                                      if e["type"] in ("chat", "morning", "summary")), None)},
        "events": events[-40:],
    })


@app.get("/api/day/<date>")
def api_day(date):
    """One day for the calendar: hour by hour, the numbers, and what the flower said."""
    d = flower.days().get(date)
    evs = [e for e in store.snapshot()["events"] if (e.get("date") or time.strftime("%Y-%m-%d", time.localtime(e["at"]))) == date]
    out = {"date": date, "recorded": d is not None,
           "morning": next((e for e in reversed(evs) if e["type"] == "morning"), None),
           "summary": next((e for e in reversed(evs) if e["type"] == "summary"), None),
           "chats": [e for e in evs if e["type"] == "chat"]}
    if d:
        out.update({"sun": round(d["sun_minutes"]), "max_lux": round(d["max_lux"]), "peak_time": d["peak_time"],
                    "max_uvi": d["max_uvi"], "first_sun": d["first_sun"], "last_sun": d["last_sun"],
                    "samples": d["samples"],
                    "hourly": [{"hour": h["hour"], "sun": round(h["sun_minutes"]),
                                "lux": round(h["lux_sum"] / h["n"]) if h["n"] else None} for h in d["hourly"]]})
    return jsonify(out)


@app.get("/api/chats")
def api_chats():
    return jsonify([e for e in store.snapshot()["events"] if e["type"] == "chat"][-60:])


@app.get("/classic")
def classic():
    return send_from_directory(app.static_folder, "classic.html")

# --- demo -------------------------------------------------------------------------

@app.post("/api/demo/flower")
def api_demo_flower():
    """Ask flower_demo.py (port 8766) to act out a day: sunny / dark / joy.
    The physical flower moves and speaks; the web page follows from the data."""
    cmd = (request.get_json(silent=True) or {}).get("cmd")
    if cmd not in ("sunny", "dark", "joy", "talk", "start"):
        return jsonify({"ok": False, "error": "cmd must be sunny, dark, joy, talk or start"}), 400
    req = urllib.request.Request(DEMO_URL + "/demo", json.dumps({"cmd": cmd}).encode(),
                                 {"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            reply = json.loads(r.read().decode() or "{}")
    except (urllib.error.URLError, OSError) as e:
        return jsonify({"ok": False, "error": f"flower demo wrapper not reachable at {DEMO_URL} "
                                              f"(start it with start_demo.sh): {e}"}), 502
    if cmd == "joy":   # joy changes no data, so tell the page directly
        store.add_event("joy")
    return jsonify({"ok": True, "flower": reply})


# Oldest first. Three dark days at the end, so the flower starts out sulking and
# a Sunny dock today visibly cheers it up.
DEMO_WEEK = ["sunny", "sunny", "overcast", "dark", "dark", "dark"]


def dark_day(day):
    """07:00-19:00 of office light, no UV: the same day flower_demo.py's "dark" makes.
    (The generator's "indoors" day has a lunch by a window that passes 1,000 lux.)"""
    import random
    rng = random.Random(f"dark|{day}")
    start = dt.datetime.combine(day, dt.time(7, 0), tzinfo=TZ).timestamp()
    return [(start + 60 * m, round(rng.uniform(150, 500), 1), 0.0) for m in range(12 * 60)]


def _demo_folder_ok():
    return "demo" in FLOWER_DATA or os.environ.get("DLIGHT_ALLOW_FAKE") == "1"


@app.post("/api/demo/week")
def api_demo_week():
    """Fill the 6 days before today with a made-up week, so growth, debt and sulking
    can be shown in one demo. Only into a demo data folder, never a real one."""
    if not _demo_folder_ok():
        return jsonify({"ok": False, "error": f"{FLOWER_DATA} is not a demo folder; "
                                              "set DLIGHT_ALLOW_FAKE=1 to allow it"}), 403
    if not os.path.exists(FAKE_GENERATOR):
        return jsonify({"ok": False, "error": f"fake generator not found at {FAKE_GENERATOR}"}), 500
    spec = importlib.util.spec_from_file_location("fake_badge_data", FAKE_GENERATOR)
    gen = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(gen)
    today = dt.datetime.now(TZ).date()
    written = []
    for i, scenario in enumerate(DEMO_WEEK):
        day = today - dt.timedelta(days=len(DEMO_WEEK) - i)
        if scenario == "dark":
            samples = dark_day(day)
        else:
            lines = gen.generate(scenario, day, i + 1, dt.time(7, 30), dt.time(22, 0), str(TZ), False)
            samples = [(dt.datetime.fromisoformat(o["t"]).timestamp(), o["lux"], o["uvi"])
                       for o in lines if o.get("type") == "sample"]
        flower.write_day(day.isoformat(), samples)
        written.append(day.isoformat())
    watcher.accept_current()
    store.add_event("week", dates=written)
    return jsonify({"ok": True, "written": written, "folder": FLOWER_DATA})


FLOWER_URL = os.environ.get("DLIGHT_FLOWER_URL", "http://127.0.0.1:8765")


def _post_json(url, body, timeout=5):
    req = urllib.request.Request(url, json.dumps(body).encode(), {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode() or "{}")


@app.post("/api/newday")
@app.post("/api/demo/reset")
def api_newday():
    """One click, a fresh demo day: today's sunlight is moved to a backup folder, today's
    chats, morning plan and summary are forgotten, the flower forgets it said good morning,
    and the bridge zeroes the badge's count for today the next time it is docked. Past days
    and the goal stay."""
    today = state_now()["today"]
    samples = os.path.join(FLOWER_DATA, "samples")
    backup = os.path.join(FLOWER_DATA, "reset_backups")
    stamp = dt.datetime.now(TZ).strftime("%H%M%S")
    moved = []
    for name in (f"{today}.jsonl", f"{today}.before-demo.jsonl"):
        src = os.path.join(samples, name)
        if os.path.exists(src):
            os.makedirs(backup, exist_ok=True)
            os.replace(src, os.path.join(backup, f"{name}.{stamp}"))
            moved.append(name)
    store.new_day(today)
    now = dt.datetime.now(TZ)
    with store.lock:
        store.data["day_start"] = {"date": today, "minute": now.hour * 60 + now.minute, "at": time.time()}
    watcher.accept_current()
    flower_ok = True
    try:
        _post_json(FLOWER_URL + "/api/act", {"do": "reset"})
    except (urllib.error.URLError, OSError, ValueError) as e:
        flower_ok = False
        print(f"[newday] flower not reachable: {e}")
    ev = store.add_event("newday", date=today, moved=moved)
    print(f"[newday] {today}: moved {moved or 'nothing'} to {backup}")
    return jsonify({"ok": True, "event": ev, "backed_up": moved, "flower": flower_ok})


if __name__ == "__main__":
    print(f"reading sunflower data from {FLOWER_DATA}")
    threading.Thread(target=watch_loop, daemon=True).start()
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 8000)), threaded=True)
