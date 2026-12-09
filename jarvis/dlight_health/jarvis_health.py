#!/usr/bin/env python3
"""D-Light vitamin D health station on jarvis: the Mini PiTFT + the joystick.

    ~/venv/bin/python ~/dlight_health/jarvis_health.py --url http://<sunflower Pi>:8000
    python3 jarvis_health.py --fake --url http://127.0.0.1:8000      # a Mac: keyboard + terminal

Everything goes through the web flower's API (web/app.py, web/vitd.py):
- First run (or after "Start over"): eight questions make the personal profile: skin type,
  skin the sun reaches, age, sunscreen, diet, BMI 30+, a condition that limits absorption,
  the supplement dose. POST /api/health/profile.
- Home: today's vitamin D ring (sun / food / pill against the daily need), breathing.
- Press the stick: the daily check-in, four steps:
    1. Sun today: the minutes of bright light the badge saw, and what they make (in winter: 0).
    2. Vitamin D pill today? Yes / No.
    3. What did you eat? A carousel of foods with pictures; left/right turns it, press adds,
       "Done" ends. Only foods of the profile's diet.
    4. Today's result: the ring fills to the new total; covered, or what is left and a tip.
- Double-click the stick on the home screen (or push right): the profile again.

It reuses the rhythm game's screen, joystick and drawing helpers (../dlight_rhythm).
"""

from __future__ import annotations

import argparse
import json
import math
import os
import signal
import sys
import threading
import time
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
for _p in (os.path.join(HERE, "..", "dlight_rhythm"), os.path.expanduser("~/dlight_rhythm")):
    if os.path.isdir(os.path.join(_p, "dlight_rhythm")) and _p not in sys.path:
        sys.path.insert(0, os.path.abspath(_p))
sys.path.insert(0, HERE)

from PIL import ImageDraw                                                   # noqa: E402
from dlight_rhythm.contract import Direction                               # noqa: E402
from dlight_rhythm.render import (BAD, BG, INK, LEAF, LINE, MUTED, PANEL, SUN,   # noqa: E402
                                  fit_font, font, mix, new_image, text_at, text_left,
                                  text_right, wrap)
import icons                                                                # noqa: E402

POLL_S = 4.0              # GET /api/health this often
LIVE_POLL_S = 1.0         # ...and this often while the docked badge streams live light
FPS = 15                  # frames a second (the PiTFT push takes 40-60 ms)
HOME_AFTER_S = 40.0       # back home after this long without input
DOUBLE_CLICK_S = 0.5      # two presses this close on the home screen: the profile again
W, H = 135, 240

FOOD_COL = (226, 96, 79)  # the web page's colours: sun gold, food red, supplement green
SUPP_COL = (63, 143, 74)
SKIN_COL = {1: (246, 220, 200), 2: (236, 195, 160), 3: (211, 158, 114), 4: (168, 114, 74),
            5: (110, 69, 39), 6: (60, 36, 20)}
RISK_COL = {"low": LEAF, "moderate": SUN, "high": BAD}

QUESTIONS = [   # (field, question, [(value, label)])
    ("skin", "Your skin colour?", [(1, "Very fair"), (2, "Fair"), (3, "Light brown"),
                                   (4, "Medium brown"), (5, "Dark brown"), (6, "Very dark")]),
    ("exposure", "Outdoors, the sun reaches your...", [("face_hands", "Face + hands"),
                                                       ("forearms", "+ forearms"),
                                                       ("tshirt", "T-shirt + shorts")]),
    ("age", "Your age?", [("under18", "Under 18"), ("under70", "18 to 70"), ("70plus", "Over 70")]),
    ("sunscreen", "Sunscreen every day?", [(False, "No"), (True, "Yes")]),
    ("diet", "What do you eat?", [("all", "Everything"), ("pescatarian", "Fish, no meat"),
                                  ("vegetarian", "Vegetarian"), ("vegan", "Vegan")]),
    ("bmi30", "BMI 30 or more?", [(False, "No / not sure"), (True, "Yes")]),
    ("absorption", "Crohn's, celiac or stomach surgery?", [(False, "No"), (True, "Yes")]),
    ("supplement_iu", "Your vitamin D pill?", [(0, "I don't take one"), (400, "400 IU"),
                                               (1000, "1000 IU"), (2000, "2000 IU")]),
]
STEPS = ("sun", "pill", "food", "result")


def say(msg: str) -> None:
    print(f"[health] {msg}", flush=True)


def ease(x):
    x = max(0.0, min(1.0, x))
    return 1 - (1 - x) ** 3


def back(x):
    """Ease out with a small overshoot."""
    x = max(0.0, min(1.0, x))
    c = 1.7
    return 1 + (c + 1) * (x - 1) ** 3 + c * (x - 1) ** 2


# ---- the web flower -----------------------------------------------------------------------

class HealthClient:
    def __init__(self, base: str, timeout: float = 4.0):
        self.base = base.rstrip("/")
        self.timeout = timeout

    def _call(self, path, body=None):
        data = None if body is None else json.dumps(body).encode()
        req = urllib.request.Request(self.base + path, data, {"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                return json.loads(r.read().decode() or "{}")
        except (urllib.error.URLError, OSError, ValueError) as e:
            say(f"{path}: {e}")
            return None

    def health(self):
        return self._call("/api/health")

    def log(self, food):
        r = self._call("/api/health/food", {"food": food, "source": "jarvis"})
        return r.get("health") if r and r.get("ok") else None

    def undo(self):
        r = self._call("/api/health/food", {"undo": True})
        return r.get("health") if r and r.get("ok") else None

    def set_profile(self, profile):
        r = self._call("/api/health/profile", profile)
        return r.get("health") if r and r.get("ok") else None


# ---- drawing helpers ------------------------------------------------------------------------

def _header(d, title, right=None):
    d.rectangle((0, 0, W, 22), fill=PANEL)
    text_left(d, 6, 11, title, font(11, bold=True), SUN)
    if right:
        text_right(d, W - 6, 11, right, font(10), MUTED)


def _hint(d, s):
    text_at(d, W / 2, H - 9, s, fit_font(d, s, W - 8, 10), MUTED)


def _dots(d, step):
    """Four dots: where we are in the check-in."""
    for i in range(len(STEPS)):
        x = W / 2 + (i - 1.5) * 12
        on = i <= step
        r = 3.5 if i == step else 2.5
        d.ellipse((x - r, 30 - r, x + r, 30 + r), fill=SUN if on else LINE)


def ring(d, cx, cy, r, wd, parts, target, glow=0.0):
    """parts: [(colour, iu)] stacked from 12 o'clock; glow 0..1 widens a soft halo."""
    if glow > 0:
        g = int(4 * glow)
        d.ellipse((cx - r - g, cy - r - g, cx + r + g, cy + r + g), outline=mix(BG, SUN, 0.25 * glow), width=g + 2)
    box = (cx - r, cy - r, cx + r, cy + r)
    d.ellipse(box, outline=LINE, width=wd)
    a = -90.0
    for col, v in parts:
        span = min(360.0 - (a + 90), 360.0 * max(0.0, v) / max(1, target))
        if span > 0.5:
            d.arc(box, a, a + span, fill=col, width=wd)
            a += span
    return a


def burst(d, cx, cy, r, t):
    """Rays and sparkles flying out of the ring (goal covered)."""
    for k in range(14):
        ang = 2 * math.pi * k / 14 + 0.2
        r0 = r + 6 + 26 * ease(t)
        r1 = r0 + 10 * (1 - t)
        col = mix(BG, SUN if k % 2 else LEAF, 1 - t * 0.8)
        d.line((cx + r0 * math.cos(ang), cy + r0 * math.sin(ang), cx + r1 * math.cos(ang), cy + r1 * math.sin(ang)),
               fill=col, width=2)


# ---- the station ---------------------------------------------------------------------------

class Station:
    """The state machine; draw(now) makes the frame. The main loop feeds it joystick events.
    sync=True (tests) makes the network calls in place; on jarvis they run in a thread so the
    animation never stops."""

    def __init__(self, client, clock=time.monotonic, sync=False):
        self.client, self.clock, self.sync = client, clock, sync
        self.h = None
        self.view = "home"          # home / sun / pill / food / result / setup
        self.t0 = clock()           # when this view started (its animation)
        self.sel = 0
        self.step, self.answers = 0, {}
        self.start_total = 0        # today's total when the check-in began (the result animates from it)
        self.added = []             # [(key, iu)] logged in this check-in
        self.flyers = []            # [(text, start)]: "+570 IU" rising
        self.slide = (0, 0.0)       # carousel: (direction, start)
        self.pill_choice = 0        # 0 = yes, 1 = no
        self.busy = False
        self.touched = clock()
        self.lock = threading.RLock()

    # -- data
    def refresh(self):
        h = self.client.health()
        with self.lock:
            if h is not None:
                first = self.h is None
                self.h = h
                if not h["profile"].get("set") and self.view == "home":
                    self.start_setup()
                elif first:
                    pass
            else:
                self.h = None

    def _go(self, view):
        self.view, self.t0 = view, self.clock()

    def _call(self, fn, after):
        """Run a network call; after(result) runs with the lock held."""
        def run():
            r = fn()
            with self.lock:
                self.busy = False
                after(r)
        self.busy = True
        if self.sync:
            run()
        else:
            threading.Thread(target=run, daemon=True).start()

    def foods(self):
        items = [(f["key"], f["name"], f["iu"]) for f in (self.h or {}).get("foods", [])]
        if self.added:
            items.append(("undo", "Undo last", None))
        return items + [("done", "Done", None)]

    def pill_logged(self):
        return any(e["food"] == "supplement" for e in (self.h or {}).get("today", {}).get("entries", []))

    # -- profile
    def start_setup(self):
        self._go("setup")
        self.step, self.answers = 0, {}
        self._preselect()

    def _preselect(self):
        field, _, opts = QUESTIONS[self.step]
        prof = (self.h or {}).get("profile") or {}
        cur = self.answers.get(field, prof.get(field))
        vals = [v for v, _ in opts]
        self.sel = vals.index(cur) if cur in vals and prof.get("set") else 0
        if field == "skin" and not prof.get("set"):
            self.sel = 2

    # -- input
    def on_event(self, direction, pressed=True):
        with self.lock:
            self.touched = self.clock()
            if self.busy:
                return
            v = self.view
            if v == "sun" and direction is None and self.clock() - self.t0 < DOUBLE_CLICK_S:
                self.start_setup()            # the second press of a double-click on home
                return
            if v == "home":
                if direction is None and self.h:
                    self.start_checkin()
                elif direction is Direction.RIGHT and self.h:
                    self.start_setup()
            elif v == "sun":
                if direction is None or direction is Direction.RIGHT:
                    self._go("pill")
                    self.pill_choice = 0
                elif direction is Direction.LEFT:
                    self._go("home")
            elif v == "pill":
                if self.pill_logged():
                    if direction is None or direction is Direction.RIGHT:
                        self._to_food()
                elif direction in (Direction.LEFT, Direction.RIGHT, Direction.UP, Direction.DOWN):
                    self.pill_choice = 1 - self.pill_choice
                elif direction is None:
                    if self.pill_choice == 0:
                        def after(h):
                            if h:
                                self.h = h
                                self.added.append(("supplement", h["today"]["supplement_iu"]))
                                self.flyers.append((f"+{h['today']['supplement_iu']} IU", self.clock()))
                            self._to_food(delay=True)
                        self._call(lambda: self.client.log("supplement"), after)
                    else:
                        self._to_food()
            elif v == "food":
                items = self.foods()
                if direction in (Direction.RIGHT, Direction.DOWN):
                    self.sel = (self.sel + 1) % len(items)
                    self.slide = (1, self.clock())
                elif direction in (Direction.LEFT, Direction.UP):
                    self.sel = (self.sel - 1) % len(items)
                    self.slide = (-1, self.clock())
                elif direction is None:
                    key, name, iu = items[self.sel]
                    if key == "done":
                        self._go("result")
                        return
                    if key == "undo":
                        def undone(h):
                            if h:
                                self.h = h
                                gone = self.added.pop() if self.added else None
                                if gone:
                                    self.flyers.append((f"-{gone[1]} IU", self.clock()))
                            self.sel = min(self.sel, len(self.foods()) - 1)
                        self._call(self.client.undo, undone)
                        return

                    def after(h, key=key, iu=iu):
                        if h:
                            self.h = h
                            self.added.append((key, iu))
                            self.flyers.append((f"+{iu} IU", self.clock()))
                            say(f"logged {key}: {iu} IU; today {h['today']['total_iu']}/{h['target_iu']}")
                    self._call(lambda: self.client.log(key), after)
            elif v == "result":
                if direction is None or direction is Direction.LEFT:
                    self._go("home")
            elif v == "setup":
                field, _, opts = QUESTIONS[self.step]
                if direction is Direction.UP:
                    self.sel = (self.sel - 1) % len(opts)
                elif direction is Direction.DOWN:
                    self.sel = (self.sel + 1) % len(opts)
                elif direction is Direction.LEFT:
                    if self.step:
                        self.step -= 1
                        self._preselect()
                    elif self.h and self.h["profile"].get("set"):
                        self._go("home")
                elif direction is None:
                    self.answers[field] = opts[self.sel][0]
                    if self.step + 1 < len(QUESTIONS):
                        self.step += 1
                        self._preselect()
                    else:
                        def after(h):
                            if h:
                                self.h = h
                                say(f"profile saved: {self.answers}")
                            self._go("home")
                        self._call(lambda: self.client.set_profile(dict(self.answers)), after)

    def start_checkin(self):
        self.start_total = self.h["today"]["total_iu"]
        self.added, self.flyers = [], []
        self._go("sun")

    def _to_food(self, delay=False):
        self.view, self.sel = "food", 0
        self.t0 = self.clock() + (0.6 if delay else 0.0)
        self.slide = (0, 0.0)

    def tick(self):
        with self.lock:
            now = self.clock()
            self.flyers = [f for f in self.flyers if now - f[1] < 1.2]
            if self.view not in ("home",) and now - self.touched > HOME_AFTER_S:
                if self.view == "setup" and not ((self.h or {}).get("profile") or {}).get("set"):
                    return            # the first-run questions wait for an answer
                self._go("home")

    # -- frames
    def frame(self, now=None):
        now = self.clock() if now is None else now
        img = new_image(W, H)
        d = ImageDraw.Draw(img)
        with self.lock:
            t = now - self.t0
            if not self.h and self.view != "setup":
                draw_offline(d, now)
            elif self.view == "sun":
                draw_sun(d, self.h, t, now)
            elif self.view == "pill":
                draw_pill(d, self.h, t, self.pill_choice, self.pill_logged(), self.flyers, now)
            elif self.view == "food":
                draw_food(d, self.h, self.foods(), self.sel, self.slide, now, self.flyers, self.added)
            elif self.view == "result":
                draw_result(d, self.h, self.start_total, t)
            elif self.view == "setup":
                draw_setup(d, self.step, self.sel, t)
            else:
                draw_home(d, self.h, now)
            if self.busy:
                a = now * 8
                d.arc((W - 16, 5, W - 5, 16), math.degrees(a), math.degrees(a) + 250, fill=INK, width=2)
        return img


# ---- the screens ---------------------------------------------------------------------------

def _fmt_lux(lux):
    return f"{lux / 1000:.1f}k" if lux >= 1000 else f"{lux:.0f}"


def live_banner(d, h, y, now):
    """While the badge streams: a gold strip with the light it sees and today's minutes growing."""
    ln = h.get("live_now")
    if not ln:
        return False
    lux = ln.get("lux") or 0
    weight = 0.0 if lux < 1000 else min(1.0, lux / 10000)   # web/sunflower_data.sun_weight
    pulse = 0.5 + 0.5 * math.sin(now * 6)
    col = mix(PANEL, SUN, 0.35 + 0.35 * pulse * (weight > 0))
    d.rounded_rectangle((4, y, W - 4, y + 34), radius=9, fill=col)
    icons.sun(d, 18, y + 17, 22 if weight else 16, 1.0 if weight else 0.5, now)
    text_left(d, 32, y + 9, f"{_fmt_lux(lux)} lux", font(11, bold=True), INK)
    mins = h.get("sun_minutes_today", 0) or 0
    if weight:
        text_left(d, 32, y + 24, f"{mins:.1f} min · counts {weight * 100:.0f}%", font(9), INK)
    else:
        text_left(d, 32, y + 24, "too dim to count", font(9), MUTED)
    text_right(d, W - 8, y + 9, "LIVE", font(8, bold=True), BAD if int(now * 2) % 2 else INK)
    return True


def draw_offline(d, now):
    _header(d, "VITAMIN D")
    text_at(d, W / 2, 100, "Flower offline", font(14, bold=True), BAD)
    dots = "." * (1 + int(now * 2) % 3)
    for i, line in enumerate(wrap(d, "Waiting for the sunflower's web page" + dots, font(11), W - 16)):
        text_at(d, W / 2, 128 + 15 * i, line, font(11), MUTED)


def draw_home(d, h, now):
    _header(d, "VITAMIN D", time.strftime("%H:%M"))
    t, tgt = h["today"], h["target_iu"]
    breathe = 0.5 + 0.5 * math.sin(now * (6.0 if h.get("live_now") else 2.0))
    cx, cy, r = W / 2, 84, 44
    ring(d, cx, cy, r, 11, [(SUN, t["sun_iu"]), (FOOD_COL, t["food_iu"]), (SUPP_COL, t["supplement_iu"])],
         tgt, glow=breathe)
    text_at(d, cx, cy - 6, f"{t['total_iu']}", fit_font(d, str(t["total_iu"]), 2 * r - 26, 22, bold=True), INK)
    text_at(d, cx, cy + 13, f"of {tgt} IU", font(10), MUTED)
    # a food picture drifting round the ring
    keys = [f["key"] for f in h.get("foods", [])] or ["egg"]
    k = keys[int(now / 3) % len(keys)]
    ang = now * 0.9
    icons.draw(d, k, cx + (r + 4) * math.cos(ang), cy + (r + 4) * math.sin(ang), 18,
               fade=0.5 + 0.5 * math.sin(math.pi * ((now / 3) % 1)))
    y = 146
    if live_banner(d, h, 138, now):       # the badge sees light: the strip replaces the rows
        y = 191
    else:
        for col, name, v in ((SUN, "Sun", t["sun_iu"]), (FOOD_COL, "Food", t["food_iu"]),
                             (SUPP_COL, "Pill", t["supplement_iu"])):
            d.rounded_rectangle((8, y - 5, 18, y + 5), radius=2, fill=col)
            text_left(d, 24, y, name, font(11), INK)
            text_right(d, W - 8, y, f"{v} IU", font(11, bold=True), INK)
            y += 15
    risk = h["risk"]["level"]
    d.rounded_rectangle((6, y, W - 6, y + 18), radius=8, fill=mix(BG, RISK_COL[risk], 0.25))
    text_at(d, W / 2, y + 9, f"Risk: {risk}", font(10, bold=True), RISK_COL[risk])
    pulse = 0.55 + 0.45 * math.sin(now * 3.0)
    d.rounded_rectangle((6, H - 30, W - 6, H - 14), radius=8, fill=mix(BG, SUN, 0.35 + 0.4 * pulse))
    text_at(d, W / 2, H - 22, "Press: daily check-in", font(10, bold=True), BG)
    text_at(d, W / 2, H - 6, "double-click: profile", font(8), MUTED)


def draw_sun(d, h, t, now=0.0):
    _header(d, "SUN TODAY", "1/4")
    _dots(d, 0)
    mins = h.get("sun_minutes_today", 0) or 0
    elev = h["noon_elevation"]
    sun_iu = h["today"]["sun_iu"]
    # the sky arc: the sun climbs to today's noon height
    cx, base, rr = W / 2, 112, 52
    d.arc((cx - rr, base - rr, cx + rr, base + rr), 180, 360, fill=LINE, width=1)
    d.line((8, base, W - 8, base), fill=LINE, width=1)
    k = ease(t / 1.6)
    ang = math.radians(180 + min(90, elev) * k)        # rises from the left toward its noon angle
    sx, sy = cx + rr * math.cos(ang), base + rr * math.sin(ang)
    icons.sun(d, sx, sy, 30, 1.0, t)
    text_at(d, cx, base + 10, f"noon sun {elev * k:.0f}°", font(9), MUTED)
    n = mins * ease((t - 0.4) / 1.4)
    text_at(d, cx, 146, f"{n:.1f}" if h.get("live_now") else f"{n:.0f}", font(26, bold=True), SUN)
    text_at(d, cx, 168, "min of bright light", font(10), MUTED)
    if live_banner(d, h, 184, now):
        _hint(d, "press: next")
        return
    if t > 1.9:
        f = ease((t - 1.9) / 0.5)
        col = mix(BG, INK, f)
        if h["vitd_winter"]:
            text_at(d, cx, 188, "= 0 IU vitamin D", font(11, bold=True), col)
            for i, line in enumerate(wrap(d, "Sun too low: good for mood, not for vitamin D", font(9), W - 12)[:2]):
                text_at(d, cx, 204 + 11 * i, line, font(9), mix(BG, MUTED, f))
        else:
            text_at(d, cx, 192, f"= {sun_iu} IU vitamin D", font(11, bold=True), col)
    _hint(d, "press: next")


def draw_pill(d, h, t, choice, logged, flyers, now):
    _header(d, "VITAMIN D PILL", "2/4")
    _dots(d, 1)
    cx = W / 2
    dose = h["profile"].get("supplement_iu") or 1000
    text_at(d, cx, 48, "Took it today?", font(13, bold=True), INK)
    bob = 4 * math.sin(now * 3)
    icons.supplement(d, cx, 98 + bob, 56, 1.0, angle=-35 + 10 * math.sin(now * 1.5))
    text_at(d, cx, 134, f"{dose} IU", font(11), MUTED)
    if logged:
        d.rounded_rectangle((10, 156, W - 10, 182), radius=10, fill=mix(BG, LEAF, 0.35))
        text_at(d, cx, 169, "Logged today", font(12, bold=True), LEAF)
        _hint(d, "press: next")
    else:
        for i, (label, col) in enumerate((("Yes", LEAF), ("No", MUTED))):
            x0 = 8 + i * 62
            on = i == choice
            pop = 1 + (0.08 * back(min(1, t * 3)) if on else 0)
            w = 56 * pop
            d.rounded_rectangle((x0 + 28 - w / 2, 156, x0 + 28 + w / 2, 184), radius=10,
                                fill=col if on else PANEL, outline=None if on else LINE)
            text_at(d, x0 + 28, 170, label, font(13, bold=True), BG if on else INK)
        _hint(d, "← → choose · press ok")
    _flyers(d, flyers, now, cx, 100)


def _flyers(d, flyers, now, x, y):
    for text, start in flyers:
        k = (now - start) / 1.2
        if 0 <= k <= 1:
            yy = y - 55 * ease(k)
            f = font(14, bold=True)
            tw = d.textlength(text, font=f)
            d.rounded_rectangle((x - tw / 2 - 5, yy - 10, x + tw / 2 + 5, yy + 10), radius=9,
                                fill=mix(BG, SUN, 0.9 * (1 - k * 0.6)))
            text_at(d, x, yy, text, f, BG)


def draw_food(d, h, items, sel, slide, now, flyers, added):
    t = h["today"]
    _header(d, "FOOD TODAY", "3/4")
    _dots(d, 2)
    # a small running total
    tot, tgt = t["total_iu"], h["target_iu"]
    d.rounded_rectangle((8, 40, W - 8, 46), radius=3, fill=LINE)
    d.rounded_rectangle((8, 40, 8 + (W - 16) * min(1.0, tot / tgt), 46), radius=3,
                        fill=LEAF if tot >= tgt else SUN)
    text_at(d, W / 2, 55, f"{tot} / {tgt} IU today", font(9), MUTED)
    # the carousel: the chosen one big in the middle, its neighbours small at the sides
    direction, st = slide
    k = 1 - ease((now - st) / 0.28) if st else 0.0
    off = direction * 46 * k                             # slides in from the side it came from
    cy = 104
    n = len(items)
    for rel in (-2, -1, 1, 2, 0):
        i = (sel + rel) % n
        x = W / 2 + rel * 46 + off
        size = 50 if rel == 0 else 24
        if rel == 0 and k:
            size = 24 + 26 * (1 - k)
        fade = 1.0 if rel == 0 else 0.45 if abs(rel) == 1 else 0.2
        if -20 < x < W + 20:
            icons.draw(d, items[i][0], x, cy + (0 if rel == 0 else 4), size, fade)
    key, name, iu = items[sel]
    text_at(d, W / 2, 146, name, fit_font(d, name, W - 10, 13, bold=True), INK)
    sub = f"{iu} IU per serving" if iu else "remove the last one" if key == "undo" else "finish the check-in"
    text_at(d, W / 2, 163, sub, font(10), SUN if iu else MUTED)
    # what was added in this check-in, as little pictures
    if added:
        text_at(d, W / 2, 184, "Added", font(8), MUTED)
        show = added[-6:]
        x0 = W / 2 - (len(show) - 1) * 10
        for j, (k2, _) in enumerate(show):
            icons.draw(d, k2, x0 + 20 * j, 200, 16)
    _flyers(d, flyers, now, W / 2, 104)
    _hint(d, "← → turn · press add")


def draw_result(d, h, start_total, t):
    _header(d, "TODAY", "4/4")
    _dots(d, 3)
    tt, tgt = h["today"], h["target_iu"]
    final = tt["total_iu"]
    shown = start_total + (final - start_total) * ease(t / 1.5)
    scale = shown / max(1, final)
    cx, cy, r = W / 2, 92, 46
    ring(d, cx, cy, r, 12, [(SUN, tt["sun_iu"] * scale), (FOOD_COL, tt["food_iu"] * scale),
                            (SUPP_COL, tt["supplement_iu"] * scale)], tgt)
    text_at(d, cx, cy - 6, f"{shown:.0f}", font(22, bold=True), INK)
    text_at(d, cx, cy + 13, f"of {tgt} IU", font(10), MUTED)
    left = tgt - final
    if t > 1.5:
        f = ease((t - 1.5) / 0.4)
        if left <= 0:
            burst(d, cx, cy, r, min(1.0, (t - 1.5) / 1.0))
            text_at(d, cx, 158, "Covered for today!", font(13, bold=True), mix(BG, LEAF, f))
            text_at(d, cx, 176, "Your flower is proud.", font(10), mix(BG, MUTED, f))
        else:
            text_at(d, cx, 156, f"{left} IU to go", font(14, bold=True), mix(BG, SUN, f))
            tip = (h.get("suggestion") or "").split(":", 1)[-1].strip()
            for i, line in enumerate(wrap(d, tip, font(9), W - 12)[:4]):
                text_at(d, cx, 174 + 11 * i, line, font(9), mix(BG, MUTED, f))
    _hint(d, "press: done")


def draw_setup(d, step, sel, t):
    _header(d, "YOUR PROFILE", f"{step + 1}/{len(QUESTIONS)}")
    d.rectangle((0, 22, W * (step + 1) / len(QUESTIONS), 24), fill=SUN)
    field, q, opts = QUESTIONS[step]
    slide = 30 * (1 - ease(t / 0.3))
    y = 34
    for line in wrap(d, q, font(13, bold=True), W - 12)[:3]:
        text_left(d, 6 + slide, y, line, font(13, bold=True), INK)
        y += 17
    y += 4
    row = 24 if len(opts) > 4 else 28
    for i, (v, label) in enumerate(opts):
        on = i == sel
        if on:
            d.rounded_rectangle((3, y, W - 3, y + row - 3), radius=7, fill=SUN)
        x = 8 + slide * (1 + i * 0.3)
        if field == "skin":
            d.ellipse((x, y + 4, x + row - 11, y + row - 7), fill=SKIN_COL[v], outline=BG if on else LINE)
            x += row - 6
        f = fit_font(d, label, W - x - 6, 11, bold=on)
        text_left(d, x, y + (row - 3) / 2, label, f, BG if on else INK)
        y += row
    _hint(d, "↑↓ choose · press next" + (" · ← back" if step else ""))


# ---- running it ----------------------------------------------------------------------------

def _poller(station, stop):
    while not stop.is_set():
        station.refresh()
        stop.wait(LIVE_POLL_S if (station.h or {}).get("live_now") else POLL_S)


def _make_screen(fake, rotation):
    from dlight_rhythm import screens
    if not fake:
        try:
            return screens.TftScreen(rotation=rotation)
        except Exception as e:  # noqa: BLE001 - any hardware/library problem: fall back
            say(f"Mini PiTFT not available ({type(e).__name__}: {e}); using the terminal")
    return screens.TerminalScreen() if sys.stdout.isatty() else screens.NullScreen()


def _make_input(fake, invert_x, invert_y):
    if fake:
        from dlight_rhythm.inputs import KeyboardInput
        return KeyboardInput()
    import board
    from dlight_rhythm.inputs import JoystickInput, probe_joystick
    i2c = board.I2C()
    if not probe_joystick(i2c):
        say("no joystick at 0x20: the screen still shows today's vitamin D")
        return None
    return JoystickInput(i2c, invert_x=invert_x, invert_y=invert_y)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--url", default=os.environ.get("DLIGHT_WEB_URL", "http://127.0.0.1:8000"))
    ap.add_argument("--fake", action="store_true", help="keyboard + terminal picture, no hardware")
    ap.add_argument("--rotation", type=int, choices=(0, 180), default=0)
    ap.add_argument("--invert-x", action="store_true")
    ap.add_argument("--invert-y", action="store_true")
    args = ap.parse_args(argv)

    station = Station(HealthClient(args.url))
    screen = _make_screen(args.fake, args.rotation)
    stop = threading.Event()
    threading.Thread(target=_poller, args=(station, stop), daemon=True).start()
    signal.signal(signal.SIGTERM, lambda *a: stop.set())
    say(f"web flower at {args.url}")
    inp, probe_at = None, 0.0
    try:
        while not stop.is_set():
            now = time.monotonic()
            if inp is None and now >= probe_at:
                try:
                    inp = _make_input(args.fake, args.invert_x, args.invert_y)
                except Exception as e:  # noqa: BLE001
                    say(f"joystick: {e}")
                probe_at = now + 5.0
            if inp is not None:
                for ev in inp.poll():
                    if ev.direction is not None or ev.pressed:
                        station.on_event(ev.direction, ev.pressed)
                if getattr(inp, "quit", False):
                    break
                if getattr(inp, "lost", False) and not getattr(inp, "available", True):
                    inp = None
            station.tick()
            screen.show(station.frame())
            time.sleep(max(0.0, 1.0 / FPS - (time.monotonic() - now)))
    except KeyboardInterrupt:
        pass
    finally:
        stop.set()
        try:
            if inp is not None:
                inp.close()
            screen.close()
        except Exception:  # noqa: BLE001
            pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
