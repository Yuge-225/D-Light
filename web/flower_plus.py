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
import os
import queue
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
            self.voice.say("Good morning! Let me look at the sky.")
            self.show_text("Good morning!", "checking the sky...")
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

        def replay_today(self):
            self._replaying = True                 # their replay ends with do_home(): no second meal
            try:
                super().replay_today()
            finally:
                self._replaying = False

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
                msg = talk.day_summary(state, got, goal, talk.api_key(), notes, first)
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

        # ---- 4. talking ---------------------------------------------------------------
        def _wrap_knob(self):
            """One click keeps its old meaning (hear about the day on screen); two quick
            clicks start a conversation. A single click is passed on 0.6 s late."""
            knob, events = self.knob, self.events
            real_clicked = knob.clicked
            pending = {"at": None}

            def clicked():
                now = time.monotonic()
                if real_clicked():
                    if pending["at"] is not None and now - pending["at"] < DOUBLE_CLICK_S:
                        pending["at"] = None
                        events.put(("cmd", "talk"))
                    else:
                        pending["at"] = now
                    return False
                if pending["at"] is not None and now - pending["at"] >= DOUBLE_CLICK_S:
                    pending["at"] = None
                    return True
                return False

            knob.clicked = clicked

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


def main(argv=None):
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
