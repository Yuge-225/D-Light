#!/usr/bin/env python3
"""D-Light: the physical flower joins the web flower (sulking, eating, promises, debt).

Runs the sunflower exactly like Jason's demo wrapper (flower_demo.py), with
everything it adds, and adds four more things. No file of the teammates' and
no line of flower_demo.py is changed: this script loads flower_demo.py and
extends the class it builds.

    cd ~/IDD_Final_Project
    .venv/bin/python ~/dlight_web/flower_plus.py --no-tft --data ~/dlight_badge/demo_data

Same options as flower_demo.py, plus:
    --web URL            the web flower (default http://127.0.0.1:8000)
    --flower-demo PATH   flower_demo.py (default: ~/dlight_badge/flower_demo.py,
                         else ../badge/dock/demo/flower_demo.py next to this file)

The day, as the team's whiteboard draws it:
  0. RESET    the web page's "New day" button: today's sunlight goes to a backup, the
              flower forgets it said good morning, wakes up (animation) and waits.
  1. START    take the badge off the dock: the flower wakes up, looks at the sky and says
              today's sunshine hours, UV and best time, ONE activity Gemini suggests for
              this weather, and the goal. The goal is set only on the web page.
  2-4.        wear the badge; D1 shows live light; dock it: the flower drinks and eats.
  5. SUMMARY  one Gemini speech: minutes against the goal, a suggestion, and when the sun
              was short, foods with vitamin D and "ask a doctor" (never a dose).
Rules take over when there is no key or no network.

What it adds, so all four displays tell the same story as the web page:
  1. EATING   on every new day of data (real dock or demo day): the OLED face
              chomps and the head pecks, before the teammates' own reaction.
  2. PROMISE  after the reaction, the voice checks today's promise from the web
     + DEBT   page and says how much sunlight is still owed.
  3. SULKING  after three dark days (the web page's rule): when someone comes
              near, the head turns AWAY from them, droops a little, the face
              goes "sulky" and it says so. A good day ends it with a line.
  4. TALKING  double-click the knob (or the web page's Talk button, or type
              "talk"): the flower perks up and listens for 7 s through the webcam's
              microphone, then answers aloud using the day's sunlight data
              (talk.py: Groq's free speech-to-text and chat, one key).
  5. Keyboard commands for testing: "sulk" (act it out once), "web" (print what
     the web page says), "talk".
If the web page is not running, the flower behaves exactly like flower_demo.py.
"""

import argparse
import importlib.util
import json
import math
import os
import queue
import random
import subprocess
import sys
import threading
import time
import urllib.request
from datetime import date, datetime

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import talk  # noqa: E402  (next to this file)

DOUBLE_CLICK_S = 0.6
SEND_S = 35.0          # the show: a day "flows" from the badge to the flower this long
# a flashlight on the flower: one short joke every time (it still says, the first time, that
# only real sunshine counts); a shuffled bag, so no line comes back until all have been said
LIGHT_QUIP_GAP_S = 4.0    # not more often than this (a light waved on and off)
LIGHT_FIRST = "Whoa, bright! Fun, but only real sunshine counts."
LIGHT_QUIPS = (
    "Ooh, a pocket sun!",
    "Is it summer already?",
    "Photosynthesis, loading.",
    "Spotlight on me? Finally.",
    "Fake sun, real vibes.",
    "Tasty, but it's diet sunlight.",
    "I'll pretend it's noon.",
    "Careful, I might bloom.",
    "Nice try. That's a phone.",
    "My petals are blushing.",
    "Free tanning session!",
    "Ooh, mood lighting.",
    "Zero calories, all sparkle.",
    "Is this my red carpet?",
    "I'm not a moth, but okay.",
    "Hello, tiny sun!",
)
LIGHT_BLINDING = (            # a very strong light (many times the room)
    "Too bright! Sunglasses, please.",
    "Whoa! SPF fifty, please!",
    "My future is so bright.",
    "Easy! I'm a flower, not a solar panel.",
)
SUNBATH_S = 7.0           # the sun dance when the docked badge sees bright light
SUNBATH_LINES = (
    "Sunshine on my badge! Dance break!",
    "La la la, I feel the light!",
    "Ooh, that tickles my petals!",
    "Sun's out, leaves out!",
    "This is my song! Sun, sun, sun!",
    "Party in the pot!",
    "Brighter! I'm dancing!",
)
IDLE_EVERY_S = (12, 28)   # a little something to do this often when idle (random in the range)
IDLE_FACES = ("happy", "love", "smug", "wink", "neutral", "surprised")   # moods it drifts between
SENDING_LINES = (
    "Ooh, is that sunlight I smell? Bring it here, slowly, I want to savour it.",
    "Incoming sunshine! Hold still, I'm downloading summer.",
    "Data? No. Snacks. Sunlight snacks. Loading the buffet...",
)
TALK_HINT_GAP_S = 60.0    # turning the knob: the "double-click to talk" tip, at most this often
TALK_HINTS = (
    "Turning me shows your week. To talk with me, double-click my knob!",
    "Psst! That's my week view. Want to chat? Double-click the knob.",
    "Here's your week. If you want to talk, double-click my knob and ask me anything.",
)
FOOD_LINES = {             # what the flower says when jarvis logs a food (I U: the voice spells it out)
    "salmon": "Salmon! That's almost a whole day of vitamin D on one plate.",
    "trout": "Trout! Fishy, and full of vitamin D. Great pick.",
    "mushrooms": "Sun-kissed mushrooms! They made their own vitamin D. Respect.",
    "milk": "Fortified milk, a little vitamin D in every sip.",
    "plant_milk": "Fortified plant milk. Plants helping plants, I love it.",
    "cereal": "Fortified cereal, a small vitamin D crunch.",
    "sardines": "Sardines! Tiny fish, real vitamin D.",
    "egg": "An egg! The yolk carries a bit of vitamin D.",
    "tuna": "Tuna, a little vitamin D boost.",
    "supplement": "Vitamin D pill, taken. Your bones say thank you.",
}
SENDING_QUIP_S = (7.0, 10.0)   # while the day flows in: a short quip this often
SENDING_QUIPS = (
    "Mmm, I can taste the lunchtime sun.",
    "Keep it coming, I'm basically a solar sponge.",
    "Halfway there! My roots are tingling.",
    "Is that a cloud? Skip that part.",
    "Ooh, this minute was crunchy.",
    "Chewing slowly. Sunshine is best savoured.",
    "Buffering... buffering... delicious.",
    "Don't tell the cactus, but this is the good stuff.",
    "Every lux a little hug.",
    "Note to self: humans make great sun delivery.",
    "Almost there. Save me the sunset!",
    "Yum. Tastes like you went outside.",
)
WEB_POLL_S = 5.0
SULK_PAN = 50          # degrees away from the person (the flower's limit is 60)
SULK_LIFT = 0.3


# --- two new OLED faces, drawn the same way as the teammates' face.py ---------------

def extra_faces(draw, w, h, face, x0=0, y0=0):
    """Returns True if `face` is one of ours and was drawn."""
    cx, cy = x0 + w // 2, y0 + h // 2
    ex, ey, r, mw, my = w // 6, cy - h // 6, max(2, h // 8), w // 6, cy + h // 5
    if face == "sulky":
        # eyes shut tight and slanted, looking away; a crooked "hmph" mouth
        for x, d in ((cx - ex, 1), (cx + ex, -1)):
            draw.line((x - r - 1, ey - d * 2, x + r + 1, ey + d * 2), fill=1, width=2)
        draw.line((cx - mw // 2, my + 2, cx + mw // 2 + 2, my - 1), fill=1, width=2)
        draw.text((x0 + w - 10, y0), "!", fill=1)
        return True
    if face in ("eat_open", "eat_shut"):
        # happy ^ ^ eyes, mouth chomping
        for x in (cx - ex, cx + ex):
            draw.line((x - r, ey + r // 2, x, ey - r // 2), fill=1, width=2)
            draw.line((x, ey - r // 2, x + r, ey + r // 2), fill=1, width=2)
        if face == "eat_open":
            draw.ellipse((cx - mw // 2, my - 4, cx + mw // 2, my + 4), fill=1)
        else:
            draw.line((cx - mw // 2, my, cx + mw // 2, my), fill=1, width=3)
        return True
    return False


def install_faces():
    from sunflower.hw import face as face_mod
    original = face_mod.draw_face

    def draw_face(draw, w, h, face, x0=0, y0=0):
        if not extra_faces(draw, w, h, face, x0, y0):
            original(draw, w, h, face, x0, y0)

    face_mod.draw_face = draw_face
    face_mod.FACES = tuple(face_mod.FACES) + ("sulky", "eat_open", "eat_shut")


def _short_lux(v):
    return f"{v / 1000:.0f}k lux" if v >= 1000 else f"{v:.0f} lux"


# --- lines -----------------------------------------------------------------------------

SULK_LINE = "Hmph. Three dark days in a row. I'm not looking at you until you bring me some sun."
UNSULK_LINE = "Okay... I forgive you. That sunshine was really nice."


# --- the class --------------------------------------------------------------------------

def make_plus_class(Demo, web_url):
    from sunflower import config as C
    from sunflower import motions
    from sunflower.hw.servos import ease_in_out, ease_out, ease_out_back
    from sunflower.hw import leaves as leaf_moods
    from sunflower.logic import advice

    C.IDLE_GESTURE_S = IDLE_EVERY_S

    class PlusSunflower(Demo):
        def __init__(self, *a, **kw):
            super().__init__(*a, **kw)
            self.web = {}
            self.web_ok = None
            self.sulk_shown = False
            self._web_lock = threading.Lock()
            self.conversation = talk.Conversation()
            self.listening = False
            self._later = queue.Queue()            # work a background thread hands to the main loop
            self._replaying = False
            self._summary_busy = False
            # the two arm leaves (pHAT channels 2 and 3): up when the goal is met, down when not
            self.leaves = leaf_moods.Leaves(self.head)
            self.leaves.settle(leaf_moods.REST, duration=0.4)
            threading.Thread(target=self._web_loop, daemon=True).start()
            self._wrap_tracker()
            self._wrap_knob()
            self._wrap_voice()

        def _wrap_voice(self):
            """While the microphone records, the flower keeps quiet: its own voice (a debt
            line from a dock, say) would drown out the person."""
            real_say = self.voice.say

            def say(text):
                if self.listening:
                    print(f"  [talk] (quiet while listening, skipped: {text})")
                    return
                real_say(text)

            self.voice.say = say

        # ---- web page link ------------------------------------------------------------
        def fetch_web(self):
            try:
                with urllib.request.urlopen(web_url + "/api/state", timeout=3) as r:
                    s = json.loads(r.read().decode())
                with self._web_lock:
                    self.web = s
                if self.web_ok is not True:
                    print(f"  [plus] web flower connected at {web_url}")
                self.web_ok = True
                return s
            except (OSError, ValueError) as e:
                if self.web_ok is not False:
                    print(f"  [plus] web flower not reachable at {web_url} ({e}); "
                          "promises, debt and sulking are off until it is")
                self.web_ok = False
                return None

        def _web_loop(self):
            while self.running:
                self.fetch_web()
                time.sleep(WEB_POLL_S)

        def web_goal(self, day):
            """The goal set on the web page for `day` (None if the page is not reachable)."""
            with self._web_lock:
                w = self.web
            if not w:
                return None
            if day == w.get("today"):
                return w.get("today_goal")
            return next((h["goal"] for h in w.get("history") or [] if h["date"] == day), None)

        def promise_for(self, day):
            """One goal everywhere: the web page's. (The morning knob promise is gone.)"""
            return self.web_goal(day) or super().promise_for(day)

        def goal_today(self):
            return int(self.promise_for(self.today()) or C.BRIGHT_TARGET_MIN)

        def start_promise(self, speak=True):
            goal = self.goal_today()
            msg = advice.Message("Today's goal", f"{goal} min of sun",
                                 f"Today's goal is {goal} minutes of bright light. You can change it on the web page.")
            if speak:
                self.say(msg)
            return msg

        def later(self, fn):
            """Run fn on the main loop: servos and the OLED share the I2C bus with the
            proximity sensors, so only the main loop may move or draw."""
            self._later.put(fn)
            self.events.put(("cmd", "_plus"))

        def post_event(self, kind, **fields):
            try:
                req = urllib.request.Request(web_url + "/api/flower/event", json.dumps({"type": kind, **fields}).encode(),
                                             {"Content-Type": "application/json"})
                urllib.request.urlopen(req, timeout=3).close()
            except OSError as e:
                print(f"  [plus] could not tell the web page ({e})")

        @property
        def sulking(self):
            with self._web_lock:
                return bool(self.web.get("sulking"))

        # ---- 3. sulking: follow the person, but the other way ----------------------
        def _wrap_tracker(self):
            tracker, flower = self.tracker, self
            follow = tracker.update

            def update(readings, now, dt, current_pan):
                new = follow(readings, now, dt, current_pan)
                if not (flower.sulking and tracker.present):
                    return new
                away = -SULK_PAN if tracker.target >= 0 else SULK_PAN
                err = away - current_pan
                if abs(err) < 3:
                    return None
                step = max(-90 * dt, min(90 * dt, err * 0.15))
                return current_pan + step

            tracker.update = update

        def act_sulk(self):
            print("  [plus] sulking: turning away")
            side = -SULK_PAN if self.tracker.target >= 0 else SULK_PAN
            self.face.show("sulky")
            self.head.move(pan=side, lift=SULK_LIFT + 0.15, duration=0.9, ease=ease_in_out)
            self.head.move(lift=SULK_LIFT, duration=0.8, ease=ease_out)
            self.rest_lift = SULK_LIFT
            self.leaves.settle(0.15, duration=1.0)          # arms hanging, crossed in a huff
            self.say_line("Hmph.", "Three dark days", SULK_LINE)
            self.sulk_shown = True

        def _on_arrival(self):
            """The day now starts when the badge leaves the dock, so arriving people get a
            sulk or the night routine, not the morning greeting."""
            if self.sulking:
                self.act_sulk()
            elif datetime.now().hour >= C.NIGHT_START_H and "night_advice" not in self.store.get_day(self.today()):
                self.do_night()

        # ---- 0. a new day, 1. the badge leaves the dock ------------------------------
        def act_wake(self):
            """Sleepy and low, then up toward the sky, a look left and right, settle."""
            self.face.show("sleepy")
            self.head.move(pan=0, lift=0.12, duration=0.7, ease=ease_in_out)
            time.sleep(0.3)
            self.face.show("surprised")
            self.leaves.move(0.9, 0.9, duration=1.1, ease=ease_out_back, lift=0.95)   # stretch, arms up
            self.face.show("happy")
            self.leaves.settle(leaf_moods.REST, duration=0.5)
            self.head.move(pan=-28, duration=0.7, ease=ease_in_out)
            self.head.move(pan=28, duration=1.0, ease=ease_in_out)
            self.head.move(pan=0, lift=0.75, duration=0.7, ease=ease_out)
            self.rest_lift = 0.75

        def do_act(self, what):
            if what != "reset":
                return super().do_act(what)
            super().do_act("reset")                # their reset: greeting and day fields cleared
            self.sulk_shown = False
            self.conversation = talk.Conversation()
            self.voice.stop()
            self.leaves.move(0.1, 0.1, duration=0.9, ease=ease_in_out, lift=0.1)   # a short night...
            self.face.show("sleepy")
            time.sleep(0.8)
            self.head.move(lift=0.6, duration=1.2, ease=ease_out)          # ...and a new morning
            self.face.show("happy")
            self.leaves.wake()
            self.rest_lift = self.head.lift
            self.say_line("A new day!", "take the badge\nto start",
                          "A brand new day! Take my badge off the dock when you're ready to go out.")

        def do_morning(self):
            self.start_day()

        def start_day(self):
            print("  [plus] the day starts: weather, a plan and the goal")
            self.greeted_on = date.today()
            self.mode, self.review_offset = "idle", 0
            self.show_text("Morning brief", "coming up...")   # the AI brief speaks first (no canned line)
            self.act_wake()
            threading.Thread(target=self._morning_thread, daemon=True).start()

        def _morning_thread(self):
            state = self.fetch_web() or {}
            goal = int(state.get("today_goal") or self.goal_today())
            plan = talk.morning_plan(state, goal, talk.api_key())
            print(f"  [plus] morning plan ({plan['source']}): {plan['speech']}")
            f = plan.get("weather")
            if f:
                self.store.update_day(self.today(), best_hour=f["best_hour"], max_uvi_forecast=f["max_uvi"])
            self.wait_voice(8)

            def speak():
                self.say_line(plan["title"], plan["body"], plan["speech"])
                self.leaves.wave("right")
                motions.nod(self.head, times=1, depth=0.08)
                self.rest_lift = self.head.lift

            self.later(speak)
            self.post_event("morning", goal=goal, **{k: plan.get(k) for k in
                                                     ("title", "body", "speech", "activity", "source", "weather")})

        def set_badge(self, docked):
            was = self.badge_docked
            if not (was and not docked and self.mode in ("idle", "review")):
                return super().set_badge(docked)
            self.badge_docked = docked
            print("  [badge] taken off the dock")
            if self.greeted_on != date.today():
                self.start_day()                   # the first time today: the whole morning
            else:
                self.face.show("happy")
                motions.nod(self.head, times=1, depth=0.08)
                self.rest_lift = self.head.lift
                self.say(advice.badge_taken(self.goal_today()))

        # ---- 1. eating, then their reaction, then 2. promise + debt -----------------
        def act_eat(self, minutes):
            bites = max(1, min(6, round(minutes / 15)))
            print(f"  [plus] eating: {bites} bites for {minutes:.0f} bright minutes")
            self.head.move(pan=C.DOCK_PAN_DEG, lift=0.6, duration=0.4)   # toward the badge on its dock
            for _ in range(bites):
                self.face.show("eat_open")
                self.head.move(lift=0.45, duration=0.18, ease=ease_in_out)
                self.face.show("eat_shut")
                self.head.move(lift=0.6, duration=0.22, ease=ease_out)

        def leaf_mood(self, got, goal):
            """The leaves tell the goal: met = flap up and down, then stay up;
            missed = sink down and stay there."""
            if got >= goal:
                print(f"  [leaves] goal met ({got}/{goal}): happy flap")
                self.face.show("love")             # LIMIT BREAK!
                self.leaves.happy()
            else:
                print(f"  [leaves] goal missed ({got}/{goal}): drooping")
                self.leaves.sad()

        def do_home(self):
            """Eat, show the mood, then ONE summary (Gemini) instead of several lines."""
            s = self.today_summary()
            if self._replaying or s is None:
                return super().do_home()
            debt_before = self.web.get("debt")
            was_sulking = self.sulking or self.sulk_shown
            self.store.update_day(self.today(), **s.to_dict())
            goal, got = self.goal_today(), round(s.bright_minutes)
            self.show_text(f"{got} / {goal} min", "yum...")
            if got >= 5:                           # nothing to eat on a dark day
                self.voice.say(f"Yum! {got} minutes of sunshine.")
                self.act_eat(s.bright_minutes)
            else:
                self.voice.say("Hmm, hardly any sunshine today.")
            if s.state == "too_much":
                motions.worried(self.head, self.face)
            else:
                motions.by_state(s.state)(self.head, self.face, s.score)
            self.leaf_mood(got, goal)
            self.rest_lift = self.head.lift
            self.show_text(f"{got} / {goal} min", "thinking about\nyour day...")
            if self._summary_busy:
                return
            self._summary_busy = True
            threading.Thread(target=self._summary_thread, args=(got, goal, s.state, debt_before, was_sulking),
                             daemon=True).start()

        def _summary_thread(self, got, goal, mood, debt_before, was_sulking):
            try:
                time.sleep(2.5)                    # the web page re-reads the day file within ~1.5 s
                state = self.fetch_web() or {}
                goal = int(state.get("today_goal") or goal)
                notes, first = [], []
                debt = state.get("debt", 0)
                if debt_before and debt_before > 0 and debt == 0:
                    notes.append("Today also paid off all of their sunlight debt: say 'we're even!'.")
                elif debt and debt > 0:
                    notes.append(f"Mention briefly that they still owe you {debt} minutes of sunlight debt.")
                if mood == "too_much":
                    notes.append("They got a lot of UV today: remind them about sunscreen and shade.")
                if was_sulking and not state.get("sulking"):
                    first.append(UNSULK_LINE)
                    self.sulk_shown = False
                vd = talk.vitd_line(state.get("health"))      # real numbers from the health station
                msg = talk.day_summary(state, got, goal, talk.api_key(), notes, first, after=[vd] if vd else ())
                print(f"  [plus] summary ({msg['source']}): {msg['speech']}")
                self.wait_voice(10)

                def speak():
                    self.say_line(msg["title"], msg["body"], msg["speech"])
                    if got >= goal:
                        self.leaves.happy(times=1)
                        motions.nod(self.head, times=2, depth=0.1)
                    self.rest_lift = self.head.lift

                self.later(speak)
                self.post_event("summary", got=got, goal=goal,
                                **{k: msg.get(k) for k in ("title", "body", "speech", "source", "low")})
            finally:
                self._summary_busy = False

        # ---- one click on the knob: today's story ----------------------------------------
        def _say_wait(self, text, limit=12.0):
            """Say a line and wait until it has been spoken (the voice is made in the background
            first, so wait for it to start, then to end)."""
            self.voice.say(text)
            if self.sim:
                return
            t0 = time.monotonic()
            while time.monotonic() - t0 < 4.0 and not getattr(self.voice, "busy", False):
                time.sleep(0.05)
            while time.monotonic() - t0 < limit and getattr(self.voice, "busy", False):
                time.sleep(0.1)
            time.sleep(0.25)

        @staticmethod
        def _day_story_facts(samples, bright_lux):
            """First and last bright minute, the brightest moment, the longest unbroken bright
            stretch and the total, from one day's samples (one a minute)."""
            pts = sorted(samples, key=lambda x: x.t)
            bright = [x for x in pts if x.lux >= bright_lux]
            hm = lambda t: datetime.fromtimestamp(t).strftime("%-I:%M")
            peak = max(pts, key=lambda x: x.lux) if pts else None
            run = best = 0
            prev = None
            for x in pts:
                if x.lux >= bright_lux:
                    run = run + 1 if prev is not None and prev.lux >= bright_lux and x.t - prev.t <= 150 else 1
                    best = max(best, run)
                prev = x
            ampm = lambda t: datetime.fromtimestamp(t).strftime("%-I:%M ") + \
                ("a.m." if datetime.fromtimestamp(t).hour < 12 else "p.m.")
            hmt = lambda t: (datetime.fromtimestamp(t).hour, datetime.fromtimestamp(t).minute)
            from sunflower.logic.exposure import sun_weight
            return {"total": round(sum(sun_weight(x.lux) for x in pts)),
                    "first": hm(bright[0].t) if bright else None,
                    "first_hm": hmt(bright[0].t) if bright else None,
                    "last_hm": hmt(bright[-1].t) if bright else None,
                    "peak_hm": hmt(peak.t) if peak else None,
                    "first_said": ampm(bright[0].t) if bright else None,
                    "peak_said": ampm(peak.t) if peak else None,
                    "by_peak": round(sum(sun_weight(x.lux) for x in pts if peak and x.t <= peak.t)),
                    "last": hm(bright[-1].t) if bright else None,
                    "peak_lux": peak.lux if peak else 0, "peak_at": hm(peak.t) if peak else None,
                    "longest": best}

        def replay_today(self):
            """One click: the flower tells today's story out loud, like a friend recapping the
            day (written by the AI from the day's facts, or the same beats in plain words). Each
            sentence comes with its own body moves and a card on the OLED, so it makes sense
            without the web page. Replaces the old fast replay (the head sweeping the sky)."""
            day = self.today()
            samples = self.store.load_samples(day)
            goal = self.goal_today()
            self.mode, self.review_offset = "replay", 0
            self.replay_state = None
            l0 = self.rest_lift
            try:
                if not samples:
                    self.face.show("sleepy")
                    self.show_text("No story yet", "dock the badge")
                    self._say_wait("I don't have your day yet. Dock the badge and I'll tell you a story.")
                    return
                f = self._day_story_facts(samples, C.BRIGHT_LUX)
                print(f"  [story] {f}")
                box = {}
                threading.Thread(target=lambda: box.update(out=talk.day_story(f, goal, talk.api_key())),
                                 daemon=True).start()
                self.face.show("surprised")           # thinking back over the day
                self.head.move(pan=12, lift=min(1.0, l0 + 0.1), duration=0.5, ease=ease_in_out)
                self._say_wait(random.choice(("Ooh, story time. Let me remember...",
                                              "Hmm, let me think back...",
                                              "Okay, okay, let me remember your day...")))
                t0 = time.monotonic()
                while "out" not in box and time.monotonic() - t0 < 8:
                    time.sleep(0.1)
                beats, source = box.get("out") or (talk.story_rules(f, goal), "rules")
                print(f"  [story] ({source}) " + " / ".join(t for _, t in beats))
                for moment, text in beats:
                    self._story_beat(moment, f, goal)
                    self._say_wait(text)
                self._story_end(f["total"], goal)
            finally:
                self.mode = "idle"
                self.replay_state = None
                self.head.move(pan=0, lift=l0, duration=0.6, ease=ease_in_out)
                self.leaves.settle(duration=0.5)
                self.rest_lift = self.head.lift

        def _story_beat(self, moment, f, goal):
            """The body and the OLED for one sentence of the story."""
            got = f["total"]
            if moment == "intro":
                self.face.show("happy")
                self.head.move(pan=0, lift=0.8, duration=0.5, ease=ease_out)
            elif moment == "morning" and f["first"]:
                self.face.show_card("happy", 1, goal, "first sun", title=f["first"])
                self.head.move(pan=-25, lift=0.7, duration=0.7, ease=ease_in_out)   # the morning side
                self.leaves.both(0.6, duration=0.5)
            elif moment == "peak" and f["peak_at"]:
                self.face.show_card("happy", f["by_peak"], goal, "brightest", title=f["peak_at"])
                self.head.move(pan=0, lift=1.0, duration=0.6, ease=ease_out_back)  # stretch tall
                self.leaves.both(0.95, duration=0.5, ease=ease_out_back)
            elif moment == "stretch":
                self.face.show("love")
                self.head.move(lift=0.85, duration=0.4)
            elif moment == "total":
                self.face.show_card("happy" if got >= goal else "neutral", got, goal,
                                    "goal met!" if got >= goal else f"{max(0, goal - got)} min short",
                                    title="Today")
                self.leaves.both(0.2 + 0.75 * min(1.0, got / max(1, goal)), duration=0.8)
            elif moment == "verdict":
                if got >= goal:
                    self.face.show("love")
                    self.leaves.happy(times=1)
                else:
                    self.face.show("sad" if got < goal / 2 else "worried")
                    self.head.move(lift=0.45, duration=0.8)

        def _story_end(self, got, goal):
            if got >= goal:
                self.leaves.happy(times=2)
            else:
                self.leaves.sad()

        # ---- bright light on the docked badge: sing and dance -----------------------------
        def do_sunbath(self):
            """A happy song from the speaker, a short line, the head swaying and bobbing on the
            beat, the leaves flapping in turn, the dancing face; then back to rest."""
            if self.mode not in ("idle", "review") or self.listening or getattr(self, "_dance_busy", False):
                print("  [sun] sun dance skipped (busy)")
                return
            self._dance_busy = True
            try:
                print("  [sun] the docked badge sees bright light: sing and dance")
                self.mode, self.review_offset = "idle", 0
                before = self.face.current if self.face.current not in (None, "card", "groove") else "happy"
                bag = self.__dict__.setdefault("_sunbath_bag", [])
                if not bag:
                    bag.extend(random.sample(SUNBATH_LINES, len(SUNBATH_LINES)))
                self.voice.say(bag.pop())
                self.face.show("groove")
                p0, l0 = self.head.pan, self.head.lift
                lim = C.PAN_LIMIT_DEG - 2
                t0, sung = time.monotonic(), False
                while time.monotonic() - t0 < SUNBATH_S:
                    t = time.monotonic() - t0
                    if not sung and t > 1.6:              # the line first, then the song
                        self.sfx.play("song")
                        sung = True
                    b = t * 2.4                           # beats
                    pan = max(-lim, min(lim, p0 + 16 * math.sin(math.pi * b / 2)))
                    lift = max(0.0, min(1.0, l0 + 0.06 * abs(math.sin(math.pi * b))))
                    self.head.set(pan=pan, lift=lift)
                    k = math.sin(math.pi * b)
                    self.leaves.place(0.55 + 0.3 * k, 0.55 - 0.3 * k)
                    self.face.tick(time.monotonic(), beat=b)
                    time.sleep(0.0 if self.sim else 0.04)
                self.leaves.happy(times=1)
                self.head.move(pan=p0, lift=l0, duration=0.5, ease=ease_in_out)
                self.face.show(before)
            finally:
                self._dance_busy = False

        # ---- knob turned: a spoken tip that talking is a double-click -----------------
        def review_step(self, d):
            first = self.mode != "review"
            super().review_step(d)
            now = time.monotonic()
            if (first and self.mode == "review" and not self.listening and not self.voice.busy
                    and now - getattr(self, "_talk_hint_at", -1e9) >= TALK_HINT_GAP_S):
                self._talk_hint_at = now
                line = random.choice(TALK_HINTS)
                print(f"  [knob] tip: {line}")
                self.voice.say(line)

        # ---- the health station logged a food: the flower reacts ----------------------
        def react_vitd(self):
            try:
                with urllib.request.urlopen(web_url + "/api/health", timeout=3) as r:
                    h = json.loads(r.read().decode())
            except (OSError, ValueError) as e:
                print(f"  [vitd] health not reachable ({e})")
                return
            t = h["today"]
            if not t["entries"]:
                return
            e = t["entries"][-1]
            left = t["target_iu"] - t["total_iu"]
            line = FOOD_LINES.get(e["food"], f"{e['name']}, noted.")
            line += (" Today's vitamin D is covered!" if left <= 0
                     else f" {left} I U to go today.")
            print(f"  [vitd] {e['name']} +{e['iu']} IU -> {t['total_iu']}/{t['target_iu']}: {line}")

            def act():
                if self.listening:
                    return
                self.face.show("love" if left <= 0 else "happy")
                self.show_text(f"+{e['iu']} IU", f"{t['total_iu']} / {t['target_iu']} IU today")
                self.voice.say(line)
                self.leaves.happy(times=2 if left <= 0 else 1)
                if left <= 0:
                    motions.nod(self.head, times=2, depth=0.1)
            self.later(act)

        # ---- the show: a day flowing from the badge -----------------------------------
        def on_sending(self, info):
            """A day is on its way (35 s): the flower turns to the dock, heart-eyed, and cracks
            a short joke every few seconds until the data arrives."""
            super().on_sending(info)
            self.mode, self.review_offset = "sending", 0     # no idle wandering while it waits
            self.voice.say(random.choice(SENDING_LINES))
            self.face.show("surprised")
            self.head.move(pan=C.DOCK_PAN_DEG, lift=0.62, duration=0.6, ease=ease_out)
            self.leaves.move(0.8, 0.8, duration=0.5, ease=ease_out_back)
            self.leaves.settle(leaf_moods.REST, duration=0.5)
            self.face.show("love")
            sid = self.sending["id"]
            secs = float(info.get("seconds") or SEND_S)
            t0 = time.monotonic()
            still = lambda: self.mode == "sending" and (self.sending or {}).get("id") == sid

            def quips():                        # short, playful lines while the day flows in
                bag = list(SENDING_QUIPS)
                random.shuffle(bag)
                while True:
                    time.sleep(random.uniform(*SENDING_QUIP_S))
                    if not still() or time.monotonic() - t0 > secs - 4 or not bag:
                        return
                    if self.voice.busy or self.listening:
                        continue
                    line = bag.pop()
                    print(f"  [sync] quip: {line}")
                    self.voice.say(line)
                    self.later(lambda: still() and self.face.show(random.choice(("love", "happy", "wink"))))
            threading.Thread(target=quips, daemon=True).start()

            def give_up():                      # the data never came: back to normal
                time.sleep(secs + 20)
                self.later(lambda: still() and self._end_sending())
            threading.Thread(target=give_up, daemon=True).start()

        def _end_sending(self):
            self.mode = "idle"
            self.face.show("neutral")

        def demo_day(self, kind):
            """The web page's Sunny / Dark: the same 35 s flow as a real dock, then the day."""
            if getattr(self, "_demo_now", False):
                self._demo_now = False
                return super().demo_day(kind)
            from sunflower import simdata
            from sunflower.logic.exposure import sun_weight
            n, bright = 720, 0
            try:
                if kind == "sunny":
                    day = simdata.make_day("sunny")
                    n, bright = len(day), round(sum(sun_weight(x.lux) for x in day))
            except Exception:
                pass
            self.on_sending({"records": n, "bright_minutes": bright, "seconds": SEND_S,
                             "demo": kind, "source": "web"})

            def go():
                time.sleep(SEND_S)
                self._demo_now = True
                self.events.put(("cmd", f"demo {kind}"))
            threading.Thread(target=go, daemon=True).start()

        # ---- a flashlight on the flower: a short joke every time -----------------------
        def _light_quip(self):
            if not getattr(self, "_said_light_first", False):
                self._said_light_first = True
                return LIGHT_FIRST
            try:
                strong = self.pocket.ratio_now() >= 8
            except Exception:
                strong = False
            pool = LIGHT_BLINDING if strong else LIGHT_QUIPS
            bags = self.__dict__.setdefault("_quip_bags", {})
            bag = bags.get(pool)
            if not bag:                        # a fresh shuffle, not starting with the last one
                bag = list(pool)
                random.shuffle(bag)
                if len(bag) > 1 and bag[-1] == getattr(self, "_last_quip", None):
                    bag.insert(0, bag.pop())
                bags[pool] = bag
            self._last_quip = bag.pop()
            return self._last_quip

        def on_pocket_sun(self, kind, side):
            if kind != "start":
                return super().on_pocket_sun(kind, side)
            now = time.monotonic()
            talk_now = now - getattr(self, "_light_quip_at", -1e9) >= LIGHT_QUIP_GAP_S and not self.listening
            self._pocket_talked = now          # the teammates' line stays quiet: ours instead
            self._pocket_first = False
            super().on_pocket_sun(kind, side)
            if talk_now:
                self._light_quip_at = now
                line = self._light_quip()
                print(f"  [sun] quip: {line}")
                self.voice.say(line)

        # ---- idle life: moods, leaves, whistling -------------------------------------------
        def idle_gesture(self, which=None):
            """Every few tens of seconds: whistle a tune, change mood, dance the leaves, or one
            of the teammates' gestures. A sad or sulky flower keeps to the quiet ones."""
            if self.listening or self.voice.busy or self.mode != "idle":
                return
            before = self.face.current
            if before in (None, "card", "blink", "whistle") or str(before).startswith(("review", "promise")):
                before = getattr(self, "_idle_face", None) or "neutral"
            gloomy = before in ("sad", "sulky", "worried", "sleepy")
            if which is None:
                pool = ["base"] * 3 if gloomy else ["whistle"] * 3 + ["mood"] * 3 + ["leafdance"] * 2 + ["base"] * 3
                which = random.choice(pool)
            if which == "whistle":
                self._idle_whistle()
            elif which == "mood":
                self._idle_mood()
            elif which == "leafdance":
                self._idle_leafdance()
            else:
                super().idle_gesture()
            # back to a resting face: the mood it drifted to, or the one it had before
            self.face.show(self._idle_face if not gloomy and getattr(self, "_idle_face", None) else before)

        def _idle_whistle(self):
            print("  [idle] whistle")
            p0, l0 = self.head.pan, self.head.lift
            rest = self.leaves.rest
            self.face.show("whistle")
            self.sfx.play("whistle")
            t0, again = time.monotonic(), False
            while time.monotonic() - t0 < 5.2:            # the tune twice (about 1.6 s each)
                t = time.monotonic() - t0
                if not again and t > 2.6:
                    self.sfx.play("whistle")
                    again = True
                self.head.set(pan=p0 + 5 * math.sin(t * 2.6), lift=l0 + 0.03 * math.sin(t * 5.2))
                self.leaves.place(rest + 0.12 * math.sin(t * 5.2), rest + 0.12 * math.sin(t * 5.2 + math.pi))
                self.face.tick(time.monotonic())
                time.sleep(0.0 if self.sim else 0.05)
            self.head.move(pan=p0, lift=l0, duration=0.4)
            self.leaves.settle(duration=0.4)

        def _idle_mood(self):
            new = random.choice([f for f in IDLE_FACES if f != self.face.current])
            print(f"  [idle] mood: {new}")
            self._idle_face = new
            self.face.show(new)
            l0 = self.head.lift
            if new in ("happy", "love", "wink"):
                self.leaves.both(min(1.0, self.leaves.rest + 0.2), duration=0.4, ease=ease_out_back)
                self.leaves.settle(duration=0.5)
            elif new == "smug":
                self.head.move(lift=l0 + 0.05, duration=0.5)
                self.leaves.move(left=min(1.0, self.leaves.rest + 0.25), duration=0.4)
                self.leaves.settle(duration=0.6)
                self.head.move(lift=l0, duration=0.5)
            elif new == "surprised":
                self.head.move(lift=l0 + 0.06, duration=0.25)
                self.head.move(lift=l0, duration=0.5)

        def _idle_leafdance(self):
            print("  [idle] leaf dance")
            self.face.show("happy")
            for _ in range(2):
                self.leaves.move(0.85, 0.35, duration=0.3, ease=ease_in_out)
                self.leaves.move(0.35, 0.85, duration=0.3, ease=ease_in_out)
            self.leaves.settle(duration=0.4)

        def _wrap_knob(self):
            """One click keeps its old meaning (hear about the day on screen); two quick
            clicks start a conversation. A single click is passed on 0.6 s late.

            The main loop looks at the button only once per pass, and not at all while the
            flower is busy (talking, eating, a routine), so quick presses were missed and a
            double-click rarely got through. A small thread watches only the button, 50
            times a second, and decides single or double itself. Turning stays in the main loop:
            the encoder counts in hardware."""
            knob, events = self.knob, self.events
            if getattr(knob, "sim", False) or not hasattr(knob, "_down"):
                return
            lock = threading.Lock()
            single = {"ready": False}
            # A seesaw read is two bus steps (ask for a register, then read it). If the main
            # loop's position read and this thread's button read interleave, each can get the
            # other's answer: phantom presses (talk started by itself) and phantom turns. So
            # every read of the knob goes through one lock.
            bus = threading.Lock()
            raw_down, raw_pos = knob._down, knob._pos

            def locked_down():
                with bus:
                    return raw_down()

            def locked_pos():
                with bus:
                    return raw_pos()

            knob._pos = locked_pos

            def watch():
                was, first, fails, streak, last_raw = False, None, 0, 0, False
                while getattr(self, "running", True):
                    try:
                        raw = bool(locked_down())
                        fails = 0
                    except Exception as e:          # a bus hiccup: try again shortly
                        fails += 1
                        if fails in (1, 50):
                            print(f"  [knob] button read failed ({e})")
                        time.sleep(0.05)
                        continue
                    # debounce: the same reading twice in a row (about 30 ms), so a quick
                    # second tap of a double-click still counts
                    streak = streak + 1 if raw == last_raw else 1
                    last_raw = raw
                    if streak < 2:
                        time.sleep(0.015)
                        continue
                    down = raw
                    now = time.monotonic()
                    if down and not was:
                        if first is not None and now - first < DOUBLE_CLICK_S:
                            first = None
                            if self.listening:
                                print("  [knob] double-click while listening: ignored")
                            else:
                                print("  [knob] double-click: talk")
                                events.put(("cmd", "talk"))
                        else:
                            first = now
                    elif first is not None and not down and now - first >= DOUBLE_CLICK_S:
                        first = None
                        with lock:
                            single["ready"] = True
                    was = down
                    time.sleep(0.015)

            def clicked():
                with lock:
                    fired, single["ready"] = single["ready"], False
                return fired

            knob.clicked = clicked
            threading.Thread(target=watch, daemon=True, name="knob-button").start()

        def do_talk(self):
            key = talk.api_key()
            if not key:
                print("  [talk] no AI key: run deploy/set_gemini_key.sh (Gemini, free at "
                      "https://aistudio.google.com/apikey) or put a Groq key in ~/dlight_badge/groq_key.txt")
                self.say_line("Can't hear yet", "no API key", "I can't hear you yet. My listening key is missing.")
                return
            self.mode, self.review_offset = "idle", 0
            if hasattr(self.voice, "stop"):
                self.voice.stop()                  # stop talking before listening
            self.listening = True
            print(f"  [talk] listening for {talk.RECORD_S:.0f} s")
            self.face.show("surprised")
            self.head.move(pan=0, lift=0.75, duration=0.4, ease=ease_out)      # perk up: listening
            self.screen.show("Listening...", "Talk to me!")
            try:
                try:
                    talk.beep()                    # "go ahead": the head has stopped moving
                    wav = talk.record()
                finally:
                    self.listening = False
                self.face.show("neutral")
                self.screen.show("Thinking...", "")
                if talk.provider() == "gemini":          # one call: hears and answers
                    heard, answer = self.conversation.reply_audio(wav, self.fetch_web(), key)
                else:
                    heard = talk.transcribe(wav, key)
                    answer = "" if len(heard.strip(" .!?")) < 2 else None
                print(f"  [talk] heard: {heard!r}")
                if not answer and len(heard.strip(" .!?")) < 2:
                    self.say_line("Hmm?", "didn't catch that", "Sorry, I didn't catch that. Double-click my knob and try again.")
                    return
                if answer is None:
                    answer = self.conversation.reply(heard, self.fetch_web(), key)
            except (RuntimeError, OSError, ValueError, KeyError, subprocess.SubprocessError) as e:
                print(f"  [talk] failed: {e}")
                self.face.show("worried")
                self.say_line("Oops", "I couldn't hear", "Oops, something went wrong with my ears. Try again in a moment.")
                return
            print(f"  [talk] answer: {answer}")
            self.face.show("happy")
            self.screen.show("D-Light", answer[:60])
            self.voice.say(answer)
            self.post_chat(heard, answer)
            motions.nod(self.head, times=1, depth=0.08)
            self.rest_lift = self.head.lift

        def post_chat(self, heard, answer):
            try:
                req = urllib.request.Request(web_url + "/api/chat", json.dumps({"heard": heard, "answer": answer}).encode(),
                                             {"Content-Type": "application/json"})
                urllib.request.urlopen(req, timeout=3).close()
            except OSError:
                pass

        # ---- helpers ------------------------------------------------------------------
        def wait_voice(self, limit=20.0):
            """Their voice cuts off whatever is playing, so wait for the reaction to finish."""
            end = time.monotonic() + limit
            time.sleep(0.5)
            while time.monotonic() < end and getattr(self.voice, "busy", False):
                time.sleep(0.2)
            time.sleep(0.4)

        def shutdown(self):
            try:
                self.leaves.release()
            except Exception:
                pass
            super().shutdown()

        def say_line(self, title, body, speech):
            from sunflower.logic import advice
            self.say(advice.Message(title, body, speech))

        def handle_command(self, line):
            parts = line.strip().lower().split()
            if parts == ["_plus"]:
                while True:
                    try:
                        fn = self._later.get_nowait()
                    except queue.Empty:
                        break
                    try:
                        fn()
                    except Exception as e:     # one bad step must not stop the flower
                        print(f"  [plus] {e}")
            elif len(parts) == 2 and parts[0] == "leaves" and parts[1] in leaf_moods.MOODS:
                leaf_moods.act(self.leaves, parts[1])
            elif parts == ["newday"]:
                self.do_act("reset")
            elif parts == ["start"]:
                self.start_day()
            elif parts == ["sulk"]:
                self.act_sulk()
            elif parts == ["talk"]:
                self.do_talk()
            elif parts == ["sunbath"]:
                self.do_sunbath()
            elif parts == ["vitd"]:
                threading.Thread(target=self.react_vitd, daemon=True).start()
            elif len(parts) == 2 and parts[0] == "idle" and parts[1] in ("whistle", "mood", "leafdance", "base"):
                self.mode, self.review_offset = "idle", 0
                self.idle_gesture(parts[1])     # for testing: one idle gesture now
            elif parts == ["web"]:
                s = self.fetch_web()
                print("  [plus] " + (json.dumps({k: s.get(k) for k in (
                    "today_sun", "today_goal", "debt", "streak", "health", "sulking", "message")})
                    if s else "web flower not reachable"))
            else:
                super().handle_command(line)

    return PlusSunflower


# --- start-up: reuse flower_demo.py's main() with our class slotted in ------------------

def load_flower_demo(path):
    spec = importlib.util.spec_from_file_location("flower_demo", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def share_mux_lock():
    """One real lock for every I2C mux transaction, before any hardware starts.

    Each part of the flower (OLED, knob, proximity sensors) makes its own board.I2C(), and
    Blinka's bus "lock" is a plain flag, not a thread lock. That was fine while only the main
    loop used the bus, but the knob's button thread made the two switch the TCA9548A mux under
    each other: Remote I/O errors, and an OLED that went dark. With this, choosing a mux
    channel and the read or write on it always happen together, one thread at a time."""
    try:
        import adafruit_tca9548a as tca
    except ImportError:                        # a computer without the Blinka libraries (--sim)
        return
    ch = tca.TCA9548A_Channel
    if getattr(ch, "_dlight_shared_lock", None):
        return
    lock = threading.RLock()
    real_try, real_unlock = ch.try_lock, ch.unlock

    def try_lock(self):
        lock.acquire()
        try:
            return real_try(self)
        except BaseException:
            lock.release()
            raise

    def unlock(self):
        try:
            return real_unlock(self)
        finally:
            lock.release()

    ch.try_lock, ch.unlock, ch._dlight_shared_lock = try_lock, unlock, lock


def main(argv=None):
    share_mux_lock()
    ap = argparse.ArgumentParser(add_help=False)
    ap.add_argument("--web", default=os.environ.get("DLIGHT_WEB_URL", "http://127.0.0.1:8000"))
    ap.add_argument("--flower-demo", default=None)
    args, rest = ap.parse_known_args(argv)

    candidates = [args.flower_demo,
                  os.path.expanduser("~/dlight_badge/flower_demo.py"),
                  os.path.join(HERE, "..", "badge", "dock", "demo", "flower_demo.py")]
    path = next((p for p in candidates if p and os.path.exists(p)), None)
    if not path:
        sys.exit("flower_plus: flower_demo.py not found; give --flower-demo PATH")
    demo = load_flower_demo(path)
    demo.DEMO_CMDS["talk"] = "talk"        # his endpoint checks this table, so POST {"cmd":"talk"} works too
    for g in ("whistle", "mood", "leafdance"):   # one idle gesture now (testing the faces)
        demo.DEMO_CMDS[g] = "idle " + g
    demo.DEMO_CMDS["story"] = "t"          # today's story, as one click on the knob
    demo.DEMO_CMDS["vitd"] = "vitd"        # the web page / jarvis: food or a pill was just logged
    demo.DEMO_CMDS["sunbath"] = "sunbath"  # the bridge: bright light on the docked badge
    demo.DEMO_CMDS["start"] = "start"      # the morning, as if the badge had just left the dock
    for mood in ("happy", "sad", "rest", "wake", "wave"):   # the arm leaves alone, for testing
        demo.DEMO_CMDS["leaves_" + mood] = "leaves " + mood
    print(f"[plus] using {path}; web flower at {args.web}")

    make_demo_class = demo.make_demo_class

    def make_class(app, tempo=1.0):
        install_faces()
        return make_plus_class(make_demo_class(app, tempo), args.web.rstrip("/"))

    demo.make_demo_class = make_class      # flower_demo.main() builds the class through this name
    demo.main(rest)


if __name__ == "__main__":
    main()
