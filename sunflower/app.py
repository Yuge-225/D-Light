"""D-Light sunflower main program.

    python -m sunflower.app            # on the Pi with all hardware
    python -m sunflower.app --sim      # on a laptop, no hardware needed

Keyboard commands (work in both modes, handy for demos):
    m              morning greeting + forecast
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
"""

from __future__ import annotations

import argparse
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
from .logic import advice, forecast
from .logic.exposure import DaySummary, summarize
from .logic.store import Store
from .tracker import Tracker

LOOP_HZ = 20
HELP = "Commands: m | h <kind> | n | [ ] | r | p | w | s | q"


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

        self.mode = "idle"            # idle | review
        self.rest_lift = motions.NEUTRAL_LIFT
        self.review_offset = 0        # 0 = today, -1 = yesterday, ...
        self.review_touched = 0.0
        self.greeted_on = None        # date of last morning greeting
        self.running = True
        self._btn_prev = (False, False)

    # ---- helpers -------------------------------------------------------------
    def today(self) -> str:
        return date.today().isoformat()

    def say(self, msg: advice.Message):
        self.screen.show(msg.title, msg.body)
        self.voice.say(msg.speech)

    def summary_for(self, day: str) -> DaySummary | None:
        samples = self.store.load_samples(day)
        return summarize(samples) if samples else None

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
        self.greeted_on = date.today()
        f = forecast.get_forecast(offline=self.offline)
        motions.greet(self.head, self.face)
        self.rest_lift = self.head.lift
        self.say(advice.morning(f))
        self.store.update_day(self.today(), best_hour=f.best_hour, max_uvi_forecast=f.max_uvi)

    def do_home(self):
        s = self.today_summary()
        if s is None:
            self.say(advice.Message("No sun data yet", "Sync your badge", "I haven't heard from your badge yet."))
            return
        self.store.update_day(self.today(), **s.to_dict())
        msg = advice.reaction(s)
        self.screen.show(msg.title, msg.body)
        self.voice.say(msg.speech)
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
        self.screen.show(msg.title, msg.body)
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
        self.screen.show("D-Light", "Today" if s is None else f"Today\n{s.bright_minutes:.0f} min bright light")
        motions.show_day(self.head, self.face, s)
        self.rest_lift = self.head.lift

    # ---- night -------------------------------------------------------------------
    def do_night(self):
        self.mode = "idle"
        day = self.today()
        f = forecast.get_forecast(date.today() + timedelta(days=1), offline=self.offline)
        msg = advice.night(self.today_summary(), f, self.week_records(), day)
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
                            self.do_home()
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
            if d:
                self.review_step(1 if d > 0 else -1)
            if self.knob.clicked():
                self.review_speak()
            if self.mode == "review" and time.monotonic() - self.review_touched > C.REVIEW_IDLE_S:
                self.end_review()

            # 3) follow the user + idle breathing (not while showing a past day)
            now = time.monotonic()
            was_present = self.tracker.present
            new_pan = self.tracker.update(self.prox.read(), now, dt, self.head.pan)
            if self.mode == "idle":
                self.head.set(pan=new_pan, lift=self.rest_lift + motions.breathe_offset(now))
            if self.tracker.present and not was_present and self.mode == "idle":
                print("  [track] someone is here")
                self._on_arrival()

            # 4) blink now and then
            if self.mode == "idle" and now - last_blink > 5 and self.face.current == "neutral" and not self.sim:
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
    ap.add_argument("--demo-week", action="store_true", help="start with a demo week of badge data")
    args = ap.parse_args(argv)

    store = Store(args.data) if args.data else None
    flower = Sunflower(sim=args.sim, offline=args.offline, store=store, no_tft=args.no_tft)
    if args.demo_week:
        flower.fake_week()
        flower.store.clear_day(flower.today())
        flower.store.add_samples(simdata.make_day("winter"))
    if not args.no_server:
        try:
            sync_server.start(flower.store, lambda day: flower.events.put(("sync", day)))
            print(f"[sync] listening on port {C.SYNC_PORT}")
        except OSError as e:
            print(f"[sync] server not started: {e}")
    try:
        flower.run()
    except KeyboardInterrupt:
        flower.shutdown()


if __name__ == "__main__":
    main()
