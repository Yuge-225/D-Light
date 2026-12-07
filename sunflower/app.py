"""D-Light sunflower main program.

    python -m sunflower.app            # on the Pi with all hardware
    python -m sunflower.app --sim      # on a laptop, no hardware needed

Keyboard commands (work in both modes, handy for demos):
    m              morning greeting + forecast, then the sun promise (knob)
    promise [N]    set today's promise (minutes of bright light); no N = ask with the knob
    t              replay today (head, face and OLED play the day back fast)
    b              sim only: dock / take the badge
    h <kind>       pretend the badge synced a day: winter | short | cloudy | sunny | beach
    n              night: advice for tomorrow, then sleep
    [  ]           knob: one day back / forward through the week
    r              knob press: hear about the day you're looking at
    p              toggle the simulated person (sim only)
    w              fill the past 6 days with a demo winter week
    s              print status
    q              quit
Pi buttons: A = replay today's reaction, B = night advice.
Knob: turn to scrub through the last 7 days (counter-clockwise = older), press to hear that day.
      Press while showing today = replay today. In the morning it sets the sun promise.
"""

from __future__ import annotations

import argparse
import glob
import os
import signal
import stat
import queue
import sys
import threading
import time
from datetime import date, datetime, timedelta

from . import config as C
from . import motions, simdata, sync_server
from .hw.face import Face
from .hw.knob import Knob
from .hw.proximity import RealProximity, SimProximity
from .hw.screen import Screen
from .hw.servos import Head
from .hw.voice import Voice
from .logic import advice, forecast, replay
from .logic.exposure import DaySummary, summarize
from .logic.store import Store
from .tracker import Tracker

LOOP_HZ = 20
HELP = "Commands: m | promise [N] | t | h <kind> | n | [ ] | r | p | b | w | s | q"


class Sunflower:
    def __init__(self, sim: bool, offline: bool = False, fast: bool = False, store: Store | None = None,
                 no_tft: bool = False):
        self.sim = sim
        self.offline = offline
        sleep = (lambda s: None) if fast else time.sleep
        self.head = Head(sim=sim, sleep=sleep)
        self.face = Face(sim=sim)
        self.screen = Screen(sim=sim or no_tft)   # no_tft: PiTFT not attached, print instead
        self.knob = Knob(sim=sim)
        self.voice = Voice(sim=sim)
        self.prox = SimProximity() if sim else RealProximity()
        self.tracker = Tracker()
        self.store = store or Store()
        self.events: queue.Queue = queue.Queue()

        self.mode = "idle"            # idle | review | promise | replay
        self.rest_lift = motions.NEUTRAL_LIFT
        self.review_offset = 0        # 0 = today, -1 = yesterday, ...
        self.review_touched = 0.0
        self.greeted_on = None        # date of last morning greeting
        self.running = True
        self._btn_prev = (False, False)
        self.promise_value = C.BRIGHT_TARGET_MIN    # shown while choosing the promise
        self.promise_touched = 0.0
        self.badge_docked: bool | None = None       # None = unknown (no USB check yet)
        self._badge_checked = 0.0
        self.replay_state: dict | None = None       # {index, n, clock} while replaying
        self.last_screen = ("D-Light", "Hello! I eat sunlight.")
        self.badge_info: dict = {}                  # battery, last sync (from the bridge's uploads)
        self.transfer: dict | None = None           # last upload, for the transfer animation (web too)
        self._transfer_id = 0
        self._card_next = time.monotonic() + C.OLED_CARD_EVERY_S
        self._card_face: str | None = None          # face to go back to after the info card

    # ---- helpers -------------------------------------------------------------
    def today(self) -> str:
        return date.today().isoformat()

    def show_text(self, title: str, body: str):
        self.last_screen = (title, body)
        self.screen.show(title, body)

    def say(self, msg: advice.Message):
        self.show_text(msg.title, msg.body)
        self.voice.say(msg.speech)

    def promise_for(self, day: str) -> int | None:
        return self.store.get_day(day).get("promise_min")

    def summary_for(self, day: str) -> DaySummary | None:
        samples = self.store.load_samples(day)
        return summarize(samples, target_min=self.promise_for(day)) if samples else None

    def today_summary(self) -> DaySummary | None:
        return self.summary_for(self.today())

    def week_records(self) -> list[dict]:
        """Last 7 days, each with its sunlight state (computed from samples when needed)."""
        out = []
        for i in range(C.WEEK_DAYS - 1, -1, -1):
            d = (date.today() - timedelta(days=i)).isoformat()
            s = self.summary_for(d)
            out.append(s.to_dict() if s else {})
        return out

    # ---- behaviours ----------------------------------------------------------
    def do_morning(self):
        """Weather for today, then ask for the sun promise (one sentence: a new say() cuts the old)."""
        self.greeted_on = date.today()
        f = forecast.get_forecast(offline=self.offline)
        motions.greet(self.head, self.face)
        self.rest_lift = self.head.lift
        weather = advice.morning(f)
        self.store.update_day(self.today(), best_hour=f.best_hour, max_uvi_forecast=f.max_uvi)
        ask = self.start_promise(speak=False)
        self.show_text(weather.title, weather.body)
        self.voice.say(weather.speech + " " + ask.speech)

    # ---- the sun promise -------------------------------------------------------
    def start_promise(self, speak: bool = True) -> advice.Message:
        """Knob mode: turn to choose minutes, press to promise (or wait PROMISE_IDLE_S)."""
        yesterday = (date.today() - timedelta(days=1)).isoformat()
        self.promise_value = int(self.promise_for(self.today()) or self.promise_for(yesterday)
                                 or C.BRIGHT_TARGET_MIN)
        self.mode = "promise"
        self.promise_touched = time.monotonic()
        self.face.show_promise(self.promise_value)
        msg = advice.promise_ask(self.promise_value)
        if speak:
            self.say(msg)
        return msg

    def promise_step(self, clicks: int):
        v = self.promise_value + clicks * C.PROMISE_STEP_MIN
        self.promise_value = max(C.PROMISE_MIN_MIN, min(C.PROMISE_MAX_MIN, v))
        self.promise_touched = time.monotonic()
        self.face.show_promise(self.promise_value)
        self.show_text("Sun promise?", f"{self.promise_value} min today")

    def make_promise(self, minutes: int, source: str = "knob"):
        minutes = max(C.PROMISE_MIN_MIN, min(C.PROMISE_MAX_MIN, int(minutes)))
        self.store.update_day(self.today(), promise_min=minutes)
        print(f"  [promise] {minutes} min today ({source})")
        self.mode = "idle"
        self.face.show("happy")
        motions.nod(self.head, times=2)
        self.rest_lift = self.head.lift
        self.say(advice.promise_made(minutes, self.badge_docked))

    def do_act(self, what: str):
        if what == "morning":
            self.do_morning()
        elif what == "home":
            self.do_home()
        elif what == "night":
            self.do_night()
        elif what == "reset":                       # start today's demo again; light data stays
            if self.store.restore_day(self.today()):
                print("  [demo] the real day is back (the generated day is gone)")
            self.store.clear_fields(self.today(), "promise_min", "night_advice", "demo")
            self.greeted_on = None
            self.face.show("neutral")
            self.head.move(pan=0, lift=motions.NEUTRAL_LIFT, duration=0.8)
            self.rest_lift = self.head.lift
            self.show_text("D-Light", "Ready for a new day")
            print("  [demo] today's promise and night summary cleared")

    def drink(self):
        """Badge data just arrived: the flower 'drinks' it. Head sips, the OLED fills up
        from 0 to today's minutes (about 3 s), then do_home() reacts as usual."""
        s = self.today_summary()
        got = s.bright_minutes if s else 0.0
        target = float(self.promise_for(self.today()) or C.BRIGHT_TARGET_MIN)
        demo = (self.transfer or {}).get("demo")
        self.show_text("Sunlight incoming!", "generated day (demo)" if demo else "from your badge")
        self.voice.say("Ooh, sunlight is coming in!")
        self.face.show("surprised")
        steps = 10
        for i in range(1, steps + 1):
            self.face.show_card("happy" if i > steps // 2 else "surprised", got * i / steps, target,
                                "drinking sun..." if i < steps else "yum!", title="SYNC", sun=i % 2 == 0)
            self.head.move(pan=0, lift=0.55 + (0.12 if i % 2 else 0.0) + 0.25 * i / steps, duration=0.28)
        self.face.current = None                    # do_home() draws the mood face

    # ---- badge on / off the dock --------------------------------------------------
    def check_badge(self, now: float):
        """Every 2 s: is the badge's USB port there? Taken off during the day = 'have a sunny day'."""
        if self.sim or now - self._badge_checked < 2:
            return
        self._badge_checked = now
        self.set_badge(bool(glob.glob(C.BADGE_PORT_GLOB)))

    def set_badge(self, docked: bool):
        was, self.badge_docked = self.badge_docked, docked
        if was and not docked:
            print("  [badge] taken off the dock")
            # daytime, or the morning was just played (demo controls) and the night has not come yet
            day = datetime.now().hour < C.NIGHT_START_H or (
                self.greeted_on == date.today() and "night_advice" not in self.store.get_day(self.today()))
            if day and self.mode == "idle":
                self.face.show("happy")
                self.say(advice.badge_taken(self.promise_for(self.today())))
        elif was is False and docked:
            print("  [badge] docked (its data arrives through the bridge)")

    # ---- replay today -------------------------------------------------------------
    def replay_today(self):
        """Play today back fast: the head follows the light (pan = time of day, lift = brightness),
        the OLED shows the clock and the bright minutes filling up toward the promise."""
        day = self.today()
        frames = replay.timeline(self.store.load_samples(day))
        if not frames:
            self.say(advice.Message("Nothing to replay", "Dock your badge",
                                    "I have no badge data for today yet, so there is nothing to replay."))
            return
        target = float(self.promise_for(day) or C.BRIGHT_TARGET_MIN)
        self.mode = "replay"
        self.show_text("Replay today", f"{frames[0]['clock']} - {frames[-1]['clock']}")
        self.voice.say("Let's replay today.")
        step = max(0.25, C.REPLAY_SECONDS / len(frames))
        n = len(frames)
        for i, fr in enumerate(frames):
            self.replay_state = {"index": i, "n": n, "clock": fr["clock"]}
            face = "happy" if fr["outside"] else ("neutral" if fr["level"] > 0.45 else "sleepy")
            self.face.show_replay(face, fr["clock"], fr["total_bright_min"], target, fr["outside"])
            pan = (-1 + 2 * i / max(1, n - 1)) * C.PAN_LIMIT_DEG * 0.8      # the sun crosses the sky
            self.head.move(pan=pan, lift=0.1 + 0.85 * fr["level"], duration=step * 0.9)
            if self.sim:
                continue
            time.sleep(step * 0.1)
        self.replay_state = None
        self.mode = "idle"
        self.head.move(pan=0, duration=0.6)
        self.do_home()

    def do_home(self):
        s = self.today_summary()
        if s is None:
            self.say(advice.Message("No sun data yet", "Sync your badge", "I haven't heard from your badge yet."))
            return
        self.store.update_day(self.today(), **s.to_dict())
        msg = advice.reaction(s, self.promise_for(self.today()))
        self.say(msg)
        if s.state == "too_much":
            motions.worried(self.head, self.face)
        else:
            motions.by_state(s.state)(self.head, self.face, s.score)
        self.rest_lift = self.head.lift

    # ---- knob: scrub through the week -----------------------------------------
    def review_step(self, d: int):
        """d > 0: toward today, d < 0: further into the past."""
        new = max(-(C.REVIEW_DAYS - 1), min(0, self.review_offset + d))
        self.review_touched = time.monotonic()
        if self.mode != "review":
            self.mode = "review"
        elif new == self.review_offset:
            return                                    # already at the end, nothing to show
        self.review_offset = new
        self._show_review()

    def _review_day(self) -> str:
        return (date.today() + timedelta(days=self.review_offset)).isoformat()

    def _show_review(self):
        day = self._review_day()
        s = self.summary_for(day)
        msg = advice.review(day, self.today(), s)
        self.show_text(msg.title, msg.body)
        week = [self.summary_for((date.today() - timedelta(days=i)).isoformat())
                for i in range(C.REVIEW_DAYS - 1, -1, -1)]
        self.face.show_review(
            motions.face_for(s), advice.day_label(day, self.today()),
            None if s is None else s.bright_minutes,
            [None if w is None else w.score for w in week],
            C.REVIEW_DAYS - 1 + self.review_offset)
        motions.show_day(self.head, self.face, s, draw_face=False)

    def review_speak(self):
        if self.mode != "review":
            self.review_step(0)
        self.review_touched = time.monotonic()
        day = self._review_day()
        self.voice.say(advice.review(day, self.today(), self.summary_for(day)).speech)

    def end_review(self):
        """Back to today's posture."""
        self.mode = "idle"
        self.review_offset = 0
        s = self.today_summary()
        self.show_text("D-Light", "Today" if s is None else f"Today\n{s.bright_minutes:.0f} min bright light")
        motions.show_day(self.head, self.face, s)
        self.rest_lift = self.head.lift

    # ---- night -------------------------------------------------------------------
    def do_night(self):
        self.mode = "idle"
        day = self.today()
        f = forecast.get_forecast(date.today() + timedelta(days=1), offline=self.offline)
        msg = advice.night(self.today_summary(), f, self.week_records(), day, self.promise_for(day))
        self.say(msg)
        self.store.update_day(day, night_advice=msg.title)
        time.sleep(0 if self.sim else 1.0)
        motions.sleep(self.head, self.face)
        self.rest_lift = self.head.lift

    def fake_week(self):
        """Badge samples for the previous 6 days (demo week), so the knob has something to show."""
        for day, samples in simdata.make_week().items():
            self.store.clear_day(day)
            self.store.add_samples(samples)
        print("  [week] filled 6 days: " + ", ".join(simdata.DEMO_WEEK))

    # ---- input ---------------------------------------------------------------
    def handle_command(self, line: str):
        parts = line.strip().lower().split()
        if not parts:
            return
        cmd, arg = parts[0], (parts[1] if len(parts) > 1 else "")
        if cmd == "m":
            self.do_morning()
        elif cmd == "promise":
            if arg.isdigit():
                self.make_promise(int(arg), "command")
            else:
                self.start_promise()
        elif cmd == "t":
            self.replay_today()
        elif cmd == "b" and self.sim:
            self.set_badge(not self.badge_docked)
        elif cmd == "h":
            kind = arg or "sunny"
            if kind not in simdata.PROFILES:
                print(f"  kinds: {', '.join(simdata.PROFILES)}")
                return
            self.store.clear_day(self.today())
            self.store.add_samples(simdata.make_day(kind))
            self.do_home()
        elif cmd == "n":
            self.do_night()
        elif cmd in ("[", "]"):
            self.review_step(-1 if cmd == "[" else 1)
        elif cmd == "r":
            self.review_speak()
        elif cmd == "p" and self.sim:
            self.prox.present = not self.prox.present
            print(f"  [sim] person {'arrives' if self.prox.present else 'leaves'}")
        elif cmd == "w":
            self.fake_week()
        elif cmd == "s":
            print(f"  badge_docked={self.badge_docked} promise={self.promise_for(self.today())}")
            print(f"  mode={self.mode} pan={self.head.pan:.0f} lift={self.head.lift:.2f} "
                  f"present={self.tracker.present} face={self.face.current}")
            print(f"  today={self.store.get_day(self.today())}")
        elif cmd == "q":
            self.running = False
        else:
            print("  " + HELP + f"   (kinds: {', '.join(simdata.PROFILES)})")

    def _stdin_reader(self):
        for line in sys.stdin:
            self.events.put(("cmd", line))
        # End of input = quit (Ctrl-D, or the badge team's stop_flower.sh closing its pipe), except
        # as a boot service: there stdin is /dev/null, which ends at once, so keep running.
        try:
            st = os.fstat(sys.stdin.fileno())
            is_devnull = stat.S_ISCHR(st.st_mode) and not sys.stdin.isatty()
        except (OSError, ValueError):
            is_devnull = False
        if not is_devnull:
            self.events.put(("cmd", "q"))

    # ---- main loop -----------------------------------------------------------
    def run(self):
        self.tracker.calibrate([self.prox.read() for _ in range(10)])
        self.face.show("neutral")
        self.head.move(pan=0, lift=self.rest_lift, duration=1.0)
        self.screen.show("D-Light", "Hello! I eat sunlight.")
        threading.Thread(target=self._stdin_reader, daemon=True).start()
        print(HELP)

        dt = 1 / LOOP_HZ
        last_blink = time.monotonic()
        while self.running:
            t0 = time.monotonic()
            # 1) queued events (keyboard, badge sync)
            try:
                while True:
                    kind, val = self.events.get_nowait()
                    if kind == "cmd":
                        self.handle_command(val)
                    elif kind == "sync":
                        print(f"  [sync] new badge data for {val}")
                        if val == self.today():
                            self.mode, self.review_offset = "idle", 0
                            self.drink()
                            self.do_home()
                    elif kind == "transfer":          # an upload arrived: the web page animates it too
                        self._transfer_id += 1
                        self.transfer = {**val, "id": self._transfer_id, "at": datetime.now().strftime("%H:%M:%S")}
                        if val.get("demo"):
                            print(f"  [demo] generated {val['demo']} day from the badge, over the cable. Not measured.")
                    elif kind == "promise":           # from the laptop app
                        self.make_promise(val, "app")
                    elif kind == "act":               # demo controls (web page), any time of day
                        self.mode, self.review_offset = "idle", 0
                        self.do_act(val)
                    elif kind == "badge_info":
                        self.badge_info.update(val)
                    elif kind == "promise_ask":       # from the laptop app: choose on the knob
                        self.mode, self.review_offset = "idle", 0
                        self.start_promise()
                    elif kind == "replay":            # from the laptop app
                        self.mode, self.review_offset = "idle", 0
                        self.replay_today()
            except queue.Empty:
                pass

            # 2) buttons and knob
            a, b = self.screen.buttons()
            if a and not self._btn_prev[0]:
                self.do_home()
            if b and not self._btn_prev[1]:
                self.do_night()
            self._btn_prev = (a, b)
            d = self.knob.delta()
            clicked = self.knob.clicked()
            if self.mode == "promise":
                if d:
                    self.promise_step(d)
                if clicked or time.monotonic() - self.promise_touched > C.PROMISE_IDLE_S:
                    self.make_promise(self.promise_value, "knob" if clicked else "timeout")
            else:
                if d:
                    self.review_step(1 if d > 0 else -1)
                if clicked:
                    if self.mode == "review" and self.review_offset != 0:
                        self.review_speak()
                    else:
                        self.mode, self.review_offset = "idle", 0
                        self.replay_today()
            if self.mode == "review" and time.monotonic() - self.review_touched > C.REVIEW_IDLE_S:
                self.end_review()
            self.check_badge(time.monotonic())

            # 3) follow the user + idle breathing (not while showing a past day)
            now = time.monotonic()
            was_present = self.tracker.present
            new_pan = self.tracker.update(self.prox.read(), now, dt, self.head.pan)
            if self.mode == "idle":
                self.head.set(pan=new_pan, lift=self.rest_lift + motions.breathe_offset(now))
            if self.tracker.present and not was_present and self.mode == "idle":
                print("  [track] someone is here")
                self._on_arrival()

            # 4) now and then the OLED shows today's minutes vs the promise, then the face again
            self.oled_card(now)

            # 5) the face lives: blinks, glances, its mood's little loop; the eyes go to the person
            if C.FACE_ANIMATE:
                look = None
                if self.tracker.present:
                    look = C.FACE_LOOK_SIGN * max(-1.0, min(1.0, (self.tracker.target - self.head.pan) / 30))
                    look = round(look * 2) / 2            # 5 positions: fewer OLED writes
                self.face.tick(now, look)
            elif self.mode == "idle" and now - last_blink > 5 and self.face.current == "neutral" and not self.sim:
                self.face.show("blink")
                time.sleep(0.12)
                self.face.show("neutral")
                last_blink = now

            time.sleep(max(0.0, dt - (time.monotonic() - t0)))
        self.shutdown()

    def _on_arrival(self):
        """Clock-based routine: greet in the morning, give advice at night."""
        h = datetime.now().hour
        if C.MORNING_START_H <= h < C.MORNING_END_H and self.greeted_on != date.today():
            self.do_morning()
        elif h >= C.NIGHT_START_H and "night_advice" not in self.store.get_day(self.today()):
            self.do_night()

    def oled_card(self, now: float):
        if self._card_face is not None:
            if self.mode != "idle" or now >= self._card_until:
                if self.face.current == "card":
                    self.face.show(self._card_face)
                self._card_face = None
            return
        if not C.OLED_CARD_EVERY_S or self.mode != "idle" or now < self._card_next:
            return
        self._card_next = now + C.OLED_CARD_EVERY_S
        if self.face.current in (None, "card", "blink") or self.face.current.startswith("review"):
            return
        s, promise = self.today_summary(), self.promise_for(self.today())
        target = float(promise or C.BRIGHT_TARGET_MIN)
        got = s.bright_minutes if s else 0.0
        if s is None:
            footer = "dock the badge"
        elif not promise:
            footer = "no promise yet"
        elif got >= promise:
            footer = "promise kept!"
        else:
            footer = f"{promise - got:.0f} min to go"
        self._card_face = self.face.current
        self._card_until = now + C.OLED_CARD_S
        self.face.show_card(self._card_face if self._card_face in ("happy", "sad", "neutral", "worried", "sleepy")
                            else "neutral", got, target, footer)

    # ---- for the laptop app (sync_server: /api/state, /api/today) --------------------------
    def api_state(self) -> dict:
        day = self.today()
        s = self.today_summary()
        week = []
        for i in range(C.REVIEW_DAYS - 1, -1, -1):
            d = (date.today() - timedelta(days=i)).isoformat()
            w = self.summary_for(d)
            week.append({"day": d, "label": advice.day_label(d, day),
                         "bright_minutes": None if w is None else w.bright_minutes,
                         "score": None if w is None else w.score,
                         "state": None if w is None else w.state,
                         "promise_min": self.promise_for(d)})
        return {"day": day, "time": datetime.now().strftime("%H:%M"), "mode": self.mode,
                "face": self.face.current, "screen": {"title": self.last_screen[0], "body": self.last_screen[1]},
                "promise_min": self.promise_for(day),
                "promise_choosing": self.promise_value if self.mode == "promise" else None,
                "target_min": s.target_min if s else float(self.promise_for(day) or C.BRIGHT_TARGET_MIN),
                "vitd_target_iu": C.VITD_TARGET_IU,
                "badge_docked": self.badge_docked, "badge": self.badge_info, "transfer": self.transfer,
                "demo_day": self.store.get_day(day).get("demo"),
                "today": s.to_dict() if s else None,
                "week": week, "replay": self.replay_state}

    def api_today(self) -> dict:
        day = self.today()
        return {"day": day, "promise_min": self.promise_for(day),
                "target_min": float(self.promise_for(day) or C.BRIGHT_TARGET_MIN),
                "replay_seconds": C.REPLAY_SECONDS,
                "timeline": replay.timeline(self.store.load_samples(day))}

    def shutdown(self):
        self.screen.show("Good night", "")
        motions.sleep(self.head, self.face)
        self.head.release()


def main(argv=None):
    # SSH sessions on the Pi may default to latin-1; the screen boxes need UTF-8.
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    ap = argparse.ArgumentParser(description="D-Light sunflower")
    ap.add_argument("--sim", action="store_true", help="run without hardware")
    ap.add_argument("--offline", action="store_true", help="don't call the weather API")
    ap.add_argument("--no-server", action="store_true", help="don't start the badge sync server")
    ap.add_argument("--no-tft", action="store_true", help="PiTFT not attached: print screen text instead")
    ap.add_argument("--data", help="data folder (default: data/); use a separate one for demos")
    ap.add_argument("--demo-week", action="store_true", help="fill the 6 days before today with demo badge data")
    args = ap.parse_args(argv)

    store = Store(args.data) if args.data else None
    flower = Sunflower(sim=args.sim, offline=args.offline, store=store, no_tft=args.no_tft)
    if args.demo_week:
        flower.fake_week()        # the 6 days before today; today comes from the badge (or 'h')
    if not args.no_server:
        try:
            sync_server.start(flower.store, lambda day: flower.events.put(("sync", day)),
                              state=flower.api_state, today=flower.api_today,
                              command=lambda kind, val=None: flower.events.put((kind, val)))
            print(f"[sync] listening on port {C.SYNC_PORT}")
        except OSError as e:
            print(f"[sync] server not started: {e}")
    def _stop(*_):                    # systemd stop / reboot: shut down like Ctrl-C (servos released)
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, _stop)
    try:
        flower.run()
    except KeyboardInterrupt:
        flower.shutdown()


if __name__ == "__main__":
    main()
