"""Guided hardware self-test: no laptop needed while it runs.

    python tools/self_test.py [--sim] [--only left,knob,...]

The flower talks you through every step (speaker), shows the step on the OLED,
and reacts with its head and face when it sees what it expects. If nothing
happens within the timeout the step is marked FAIL and the test moves on.
At the end it reads the result out loud and leaves PASS/FAIL on the OLED.

Steps: speaker, oled, left, center, right, track, knob, lift
"""

import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from sunflower import config as C  # noqa: E402
from sunflower.hw.face import FACES, Face, draw_face  # noqa: E402
from sunflower.hw.knob import Knob  # noqa: E402
from sunflower.hw.servos import Head, ease_out_back  # noqa: E402
from sunflower.hw.voice import Voice  # noqa: E402
from sunflower.tracker import Tracker  # noqa: E402

STEPS = ["speaker", "oled", "left", "center", "right", "track", "knob", "lift"]
TIMEOUT = 20.0

ap = argparse.ArgumentParser()
ap.add_argument("--sim", action="store_true", help="no hardware: inputs pass by themselves")
ap.add_argument("--only", default="", help="comma list of steps to run")
args = ap.parse_args()
steps = [s for s in args.only.split(",") if s] or STEPS

voice = Voice(sim=args.sim)
face = Face(sim=args.sim)
head = Head(sim=args.sim)
knob = Knob(sim=args.sim)
if args.sim:
    from sunflower.hw.proximity import SimProximity as Prox
else:
    from sunflower.hw.proximity import RealProximity as Prox
prox = Prox()
t_start = time.monotonic()


# ---- feedback helpers ----------------------------------------------------------
def oled_text(line1: str, line2: str = "", with_face: str | None = None):
    """Two lines of text on the OLED (optionally a small face on the left)."""
    print(f"  [oled] {line1} | {line2}")
    face.current = None                          # so the next face.show() redraws
    if face.sim:                                 # --sim, or the OLED is not connected
        return
    from PIL import Image, ImageDraw
    img = Image.new("1", (C.OLED_WIDTH, C.OLED_HEIGHT))
    d = ImageDraw.Draw(img)
    x = 0
    if with_face:
        draw_face(d, 44, C.OLED_HEIGHT, with_face)
        x = 48
    d.text((x, 2), line1, fill=1)
    d.text((x, 18), line2, fill=1)
    face._push(img)


# The knob is read all the time (also while talking), so a turn or press made
# before the sentence ends is not lost.
pending = {"turn": 0, "press": 0}


def poll_knob():
    pending["turn"] += knob.delta()
    if knob.clicked():
        pending["press"] += 1


def reset_knob():
    poll_knob()
    pending["turn"] = pending["press"] = 0


def say(text: str):
    """Speak and wait until the sentence has finished playing (knob keeps being read)."""
    voice.say(text)
    if args.sim:
        time.sleep(0.2)
        return
    t0 = time.monotonic()
    while not voice.busy and time.monotonic() - t0 < 4:     # piper is still synthesizing
        poll_knob()
        time.sleep(0.02)
    while voice.busy and time.monotonic() - t0 < 20:
        poll_knob()
        time.sleep(0.02)


def ask_press(question: str, timeout=TIMEOUT) -> bool:
    """Ask a yes-question; a knob press (even during the question) = yes."""
    reset_knob()
    say(question)
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        poll_knob()
        if args.sim or pending["press"]:
            return True
        time.sleep(0.02)
    return False


def nod_yes():
    head.move(lift=0.75, duration=0.25)
    head.move(lift=0.5, duration=0.35, ease=ease_out_back)


# ---- proximity --------------------------------------------------------------------
baseline = [0.0, 0.0, 0.0]


def calibrate():
    global baseline
    reads = [prox.read() for _ in range(15)]
    baseline = [sorted(r[i] for r in reads)[len(reads) // 2] for i in range(3)]
    print(f"  [prox] baseline {baseline}")


def above():
    return [v - b for v, b in zip(prox.read(), baseline)]


def wait_hand(idx: int, timeout=TIMEOUT) -> tuple[bool, list]:
    """Wait until sensor idx is clearly the one that sees the hand."""
    end = time.monotonic() + timeout
    if args.sim:
        time.sleep(0.3)
        return True, [0, 0, 0]
    hits = 0
    while time.monotonic() < end:
        a = above()
        if a[idx] > C.PROX_PRESENT_THRESHOLD and a[idx] == max(a):
            hits += 1
            if hits >= 4:                        # ~0.2 s steady, not a glitch
                return True, a
        else:
            hits = 0
        time.sleep(0.05)
    return False, above()


# ---- the steps ----------------------------------------------------------------------
def step_speaker():
    oled_text("TEST: speaker", "press knob = heard", "neutral")
    return ask_press("Hello! This is my self test. If you can hear me, press my knob.")


def step_oled():
    say("Now watch my face. I will show all my faces.")
    for f in FACES:
        oled_text(f"face: {f}", "", f)
        time.sleep(0.9)
    oled_text("TEST: OLED", "press knob = saw faces", "happy")
    return ask_press("If you saw my faces, press the knob.")


SIDE = {"left": (0, -C.PAN_LIMIT_DEG), "center": (1, 0.0), "right": (2, C.PAN_LIMIT_DEG)}


def step_side(name):
    idx, pan = SIDE[name]
    oled_text(f"TEST: {name} sensor", "hold hand ~5 cm", "neutral")
    say(f"Hold your hand in front of my {name} sensor.")
    ok, a = wait_hand(idx)
    print(f"  [prox] above baseline {['%.0f' % v for v in a]}")
    if ok:
        face.show("happy")
        head.move(pan=pan, duration=0.6)
        say(f"{name.capitalize()}. Got it.")
        head.move(pan=0, duration=0.6)
    else:
        face.show("sad")
        say(f"I could not see your hand on the {name}.")
    return ok


def step_track():
    oled_text("TEST: tracking", "move hand L <-> R", "surprised")
    say("Now slowly move your hand from my left to my right. I will follow you.")
    tr = Tracker()
    tr.calibrate([prox.read() for _ in range(10)])
    seen_l = seen_r = False
    end, last = time.monotonic() + 15, time.monotonic()
    while time.monotonic() < end and not (seen_l and seen_r):
        now = time.monotonic()
        pan = tr.update(prox.read(), now, now - last, head.pan)
        last = now
        if pan is not None:
            head.set(pan=pan)
        seen_l |= head.pan < -C.PAN_LIMIT_DEG * 0.5
        seen_r |= head.pan > C.PAN_LIMIT_DEG * 0.5
        time.sleep(1 / C.SERVO_UPDATE_HZ)
    if args.sim:
        seen_l = seen_r = True
    ok = seen_l and seen_r
    head.move(pan=0, duration=0.6)
    face.show("happy" if ok else "sad")
    say("Tracking works." if ok else "I did not follow you all the way.")
    return ok


def step_knob():
    oled_text("TEST: knob turn", "clockwise 3 clicks", "neutral")
    ok_cw = follow_knob(+3, "Turn my knob clockwise. I will turn with it.")
    oled_text("TEST: knob turn", "counter-clockwise 3", "neutral")
    ok_ccw = follow_knob(-3, "Now turn it the other way.")
    head.move(pan=0, duration=0.6)
    ok = ok_cw and ok_ccw
    face.show("happy" if ok else "sad")
    say("The knob works." if ok else "I did not feel the knob turn.")
    return ok


def follow_knob(target: int, prompt: str) -> bool:
    reset_knob()
    say(prompt)                                  # turns made while talking still count
    end = time.monotonic() + TIMEOUT
    while time.monotonic() < end:
        poll_knob()
        pos = target if args.sim else pending["turn"]
        print(f"\r  [knob] {pos:+d}   ", end="", flush=True)
        head.set(pan=max(-C.PAN_LIMIT_DEG, min(C.PAN_LIMIT_DEG, pos * 10)))
        if (target > 0 and pos >= target) or (target < 0 and pos <= target):
            print()
            return True
        time.sleep(0.02)
    return False


def step_lift():
    oled_text("TEST: lift", "watch me droop", "sleepy")
    say("Watch my head. Good night.")
    face.show("sleepy")
    head.move(lift=0.0, duration=2.0)
    time.sleep(0.5)
    face.show("happy")
    head.move(lift=1.0, duration=1.2, ease=ease_out_back)
    head.move(lift=0.5, duration=0.6)
    oled_text("TEST: lift", "press knob = moved", "happy")
    return ask_press("Good morning! Did my head go down and up? Press the knob if yes.")


RUN = {"speaker": step_speaker, "oled": step_oled, "track": step_track, "knob": step_knob,
       "lift": step_lift, "left": lambda: step_side("left"), "center": lambda: step_side("center"),
       "right": lambda: step_side("right")}

# ---- main --------------------------------------------------------------------------------
results = {}
try:
    face.show("neutral")
    head.move(pan=0, lift=0.5, duration=0.8)
    if any(s in steps for s in ("left", "center", "right", "track")):
        oled_text("SELF TEST", "hands away...", "neutral")
        calibrate()
    for i, name in enumerate(steps, 1):
        print(f"\n=== step {i}/{len(steps)}: {name}")
        try:
            results[name] = bool(RUN[name]())
        except Exception as e:                   # one broken part should not stop the test
            print(f"  [error] {name}: {e!r}")
            results[name] = False
        print(f"  -> {'PASS' if results[name] else 'FAIL'}")
        if results[name]:
            nod_yes()
        time.sleep(0.4)
except KeyboardInterrupt:
    print("\nstopped")

failed = [n for n, ok in results.items() if not ok]
print("\n===== RESULT =====")
for n, ok in results.items():
    print(f"  {'PASS' if ok else 'FAIL'}  {n}")
print(f"  ({time.monotonic() - t_start:.0f} s)")
if not failed and results:
    face.show("happy")
    say(f"All {len(results)} tests passed. I am ready.")
    oled_text("ALL PASS", f"{len(results)}/{len(results)} tests", "happy")
else:
    say(f"{len(results) - len(failed)} of {len(results)} passed. Failed: {', '.join(failed)}.")
    oled_text(f"PASS {len(results) - len(failed)}/{len(results)}", "FAIL: " + ",".join(failed)[:18], "worried")
head.move(pan=0, lift=0.5, duration=0.6)
time.sleep(0.3)
head.release()
