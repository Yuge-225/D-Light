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
import subprocess
import sys
import threading
import time
import urllib.request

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

def promise_and_debt_lines(s, debt_before):
    """What to say after the day's reaction, from the web page's state."""
    lines = []
    if s.get("today_promised"):
        goal, got = s["today_goal"], s["today_sun"]
        if got >= goal:
            lines.append(f"You promised {goal} minutes of sunlight, and you got {got}. Promise kept! I'm proud of you.")
        else:
            lines.append(f"You promised {goal} minutes. The badge says {got}. I'm a little disappointed.")
    debt = s.get("debt", 0)
    if debt_before and debt_before > 0 and debt == 0:
        lines.append("And that pays off all your sunlight debt. We're even!")
    elif debt > 0:
        lines.append(f"You still owe me {debt} minutes of sunlight.")
    return lines


SULK_LINE = "Hmph. Three dark days in a row. I'm not looking at you until you bring me some sun."
UNSULK_LINE = "Okay... I forgive you. That sunshine was really nice."


# --- the class --------------------------------------------------------------------------

def make_plus_class(Demo, web_url):
    from sunflower import motions
    from sunflower.hw.servos import ease_in_out, ease_out

    class PlusSunflower(Demo):
        def __init__(self, *a, **kw):
            super().__init__(*a, **kw)
            self.web = {}
            self.web_ok = None
            self.sulk_shown = False
            self._web_lock = threading.Lock()
            self.conversation = talk.Conversation()
            self.listening = False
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
            self.say_line("Hmph.", "Three dark days", SULK_LINE)
            self.sulk_shown = True

        def _on_arrival(self):
            if self.sulking:
                self.act_sulk()
            else:
                super()._on_arrival()

        # ---- 1. eating, then their reaction, then 2. promise + debt -----------------
        def act_eat(self, minutes):
            bites = max(1, min(6, round(minutes / 15)))
            print(f"  [plus] eating: {bites} bites for {minutes:.0f} bright minutes")
            self.head.move(pan=0, lift=0.6, duration=0.4)
            for _ in range(bites):
                self.face.show("eat_open")
                self.head.move(lift=0.45, duration=0.18, ease=ease_in_out)
                self.face.show("eat_shut")
                self.head.move(lift=0.6, duration=0.22, ease=ease_out)

        def do_home(self):
            debt_before = self.web.get("debt")
            was_sulking = self.sulking or self.sulk_shown
            s = self.today_summary()
            if s is not None and s.bright_minutes >= 5:   # nothing to eat on a dark day
                self.act_eat(s.bright_minutes)
            super().do_home()                      # the teammates' reaction, unchanged
            if s is None:
                return
            threading.Thread(target=self._after_home, args=(debt_before, was_sulking), daemon=True).start()

        def _after_home(self, debt_before, was_sulking):
            time.sleep(3.0)                        # the web page re-reads the day file within ~1.5 s
            s = self.fetch_web()
            if not s:
                return
            lines = promise_and_debt_lines(s, debt_before)
            if was_sulking and not s.get("sulking"):
                lines.insert(0, UNSULK_LINE)
                self.sulk_shown = False
            for line in lines:
                self.wait_voice()
                self.voice.say(line)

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

        def say_line(self, title, body, speech):
            from sunflower.logic import advice
            self.say(advice.Message(title, body, speech))

        def handle_command(self, line):
            parts = line.strip().lower().split()
            if parts == ["sulk"]:
                self.act_sulk()
            elif parts == ["talk"]:
                self.do_talk()
            elif parts == ["web"]:
                s = self.fetch_web()
                print("  [plus] " + (json.dumps({k: s.get(k) for k in (
                    "today_sun", "today_goal", "today_promised", "debt", "streak", "health", "sulking", "message")})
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
    print(f"[plus] using {path}; web flower at {args.web}")

    make_demo_class = demo.make_demo_class

    def make_class(app, tempo=1.0):
        install_faces()
        return make_plus_class(make_demo_class(app, tempo), args.web.rstrip("/"))

    demo.make_demo_class = make_class      # flower_demo.main() builds the class through this name
    demo.main(rest)


if __name__ == "__main__":
    main()
