#!/usr/bin/env python3
"""D-Light care controller on jarvis: water, change soil and pet the sunflower
with the Qwiic joystick and the Mini PiTFT. Plan: controller/PLAN.md.

    # on jarvis (stop the boot screen first: sudo systemctl stop piscreen.service)
    ~/venv/bin/python jarvis_care.py --url http://<sunflower-pi>:8000

    # step 1: log the joystick to check its range and which way is clockwise
    ~/venv/bin/python jarvis_care.py --calibrate

    # on a Mac, no hardware: frames go to a PNG, keys drive a fake joystick
    python3 jarvis_care.py --fake --url http://127.0.0.1:8000

Inputs: stick up/down picks Water / New soil / Pet, a press opens it.
On Water, circling the stick clockwise adds water (50 ml a turn), anticlockwise
takes it away; a press pours. The Mini PiTFT's top button goes back.
"""

import argparse
import math
import os
import queue
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from client import Client            # noqa: E402
from flow import Flow                # noqa: E402
from joystick import Axes, Edge, FakeJoystick, Joystick, Nav   # noqa: E402
import screen                        # noqa: E402

LOOP_HZ = 50
DRAW_HZ = 12
STATE_EVERY_S = 3.0


class TftButtons:
    """The Mini PiTFT's two buttons, GPIO 23 (top) and 24 (bottom), active low."""

    def __init__(self):
        import board
        import digitalio
        self.pins = []
        for p in (board.D23, board.D24):
            b = digitalio.DigitalInOut(p)
            b.switch_to_input(pull=digitalio.Pull.UP)
            self.pins.append(b)

    def read(self):
        return [not b.value for b in self.pins]


class NoButtons:
    def read(self):
        return [False, False]


def start_state_poller(client, inbox, stop):
    def loop():
        while not stop.is_set():
            inbox.put(("state", client.state()))
            stop.wait(STATE_EVERY_S)
    threading.Thread(target=loop, daemon=True).start()


def send_async(client, action, ml, inbox):
    threading.Thread(target=lambda: inbox.put(("reply", client.care(action, ml))), daemon=True).start()


def calibrate(joy, seconds):
    """Step 1: print the raw stick, so its centre, range and direction can be checked."""
    print("Move the stick to each edge, then circle it clockwise and anticlockwise. Ctrl-C to stop.")
    lo, hi = [1023, 1023], [0, 0]
    end = time.monotonic() + seconds
    last_angle, swept = None, 0.0
    try:
        while time.monotonic() < end:
            x, y, pressed = joy.read()
            lo, hi = [min(lo[0], x), min(lo[1], y)], [max(hi[0], x), max(hi[1], y)]
            dx, dy = x - 512, y - 512
            if math.hypot(dx, dy) > 200:
                a = math.atan2(dx, -dy)
                if last_angle is not None:
                    swept += (a - last_angle + math.pi) % math.tau - math.pi
                last_angle = a
            else:
                last_angle = None
            print(f"x={x:4d} y={y:4d} pressed={int(pressed)}  range x {lo[0]}-{hi[0]} y {lo[1]}-{hi[1]}"
                  f"  swept {math.degrees(swept):+7.0f} deg", flush=True)
            time.sleep(0.1)
    except KeyboardInterrupt:
        pass
    print(f"\nrange x {lo[0]}-{hi[0]}, y {lo[1]}-{hi[1]}; swept {math.degrees(swept):+.0f} deg "
          "(clockwise circles should come out positive; if not, pass --x-sign -1 or --y-sign -1)")


def key_reader(joy, inbox):
    """--fake: keys drive the fake joystick. w/s/a/d push, c = one clockwise turn,
    v = one anticlockwise turn, space = press, b = back."""
    def turn(sign):
        for i in range(37):
            a = sign * math.tau * i / 36
            joy.x, joy.y = 512 + round(400 * math.sin(a)), 512 - round(400 * math.cos(a))
            time.sleep(0.02)
        joy.x, joy.y = 512, 512

    def push(dx, dy):
        joy.x, joy.y = 512 + dx, 512 + dy
        time.sleep(0.15)
        joy.x, joy.y = 512, 512

    for line in sys.stdin:
        for ch in line.strip():
            if ch == "w": push(0, -450)
            elif ch == "s": push(0, 450)
            elif ch == "c": turn(1)
            elif ch == "v": turn(-1)
            elif ch == " ":
                joy.pressed = True; time.sleep(0.1); joy.pressed = False
            elif ch == "b": inbox.put(("back", None))
        if line.strip() == "":
            joy.pressed = True; time.sleep(0.1); joy.pressed = False


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--url", default=os.environ.get("DLIGHT_WEB_URL", "http://127.0.0.1:8000"),
                    help="the web flower on the sunflower Pi")
    ap.add_argument("--fake", action="store_true", help="no hardware: keys drive a fake joystick, frames go to --png")
    ap.add_argument("--png", default=os.path.join(HERE, "screen.png"))
    ap.add_argument("--rotation", type=int, default=0, choices=(0, 180), help="flip the screen")
    ap.add_argument("--words", action="store_true", help="show dry/moist/soaked instead of numbers")
    ap.add_argument("--x-sign", type=int, default=1, choices=(-1, 1))
    ap.add_argument("--y-sign", type=int, default=1, choices=(-1, 1))
    ap.add_argument("--ml-per-turn", type=int, default=50)
    ap.add_argument("--calibrate", type=float, nargs="?", const=60.0, metavar="SECONDS")
    args = ap.parse_args(argv)

    joy = FakeJoystick() if args.fake else Joystick()
    if args.calibrate:
        return calibrate(joy, args.calibrate)
    if not args.fake:
        print(f"joystick firmware v{joy.version()}")
    out = screen.PngScreen(args.png) if args.fake else screen.TftScreen(args.rotation)
    buttons = NoButtons() if args.fake else TftButtons()

    inbox = queue.Queue()
    stop = threading.Event()
    client = Client(args.url)
    flow = Flow(ml_per_turn=args.ml_per_turn)
    axes, nav, press = Axes(x_sign=args.x_sign, y_sign=args.y_sign), Nav(), Edge()
    back = Edge()
    start_state_poller(client, inbox, stop)
    if args.fake:
        threading.Thread(target=key_reader, args=(joy, inbox), daemon=True).start()
        print(f"fake mode: frames go to {args.png}. Keys + Enter: w/s up/down, c/v one turn "
              "clockwise/anticlockwise, space (or empty line) press, b back.")
    print(f"care controller: web flower at {args.url}")

    frame, last_draw, last_view = 0, 0.0, None
    try:
        while True:
            now = time.monotonic()
            x, y, pressed = joy.read()
            right, down = axes(x, y)
            flow.on_turn(right, down, now)
            if flow.screen != "water":
                d = nav.feed(right, down)
                if d:
                    flow.on_nav(d)
            if press.feed(pressed):
                flow.on_press(now)
            if back.feed(buttons.read()[0]):
                flow.on_back()
            while not inbox.empty():
                kind, data = inbox.get()
                if kind == "state":
                    flow.on_state(data)
                elif kind == "reply":
                    flow.on_reply(data, now)
                    r = flow.result or {}
                    print(f"  {r.get('action')}: {r.get('outcome')} - {r.get('line') or r.get('error')}")
                elif kind == "back":
                    flow.on_back()
            req = flow.take_request()
            if req:
                print(f"> {req[0]}" + (f" {req[1]} ml" if req[1] else ""))
                send_async(client, req[0], req[1], inbox)
            flow.tick(now)

            if now - last_draw >= 1 / DRAW_HZ:
                v = flow.view()
                animating = v["screen"] == "sending"
                if v != last_view or animating:
                    out.show(screen.render(v, frame, args.words))
                    last_view = v
                frame += 1
                last_draw = now
            time.sleep(1 / LOOP_HZ)
    except KeyboardInterrupt:
        pass
    finally:
        stop.set()
        out.off()


if __name__ == "__main__":
    main()
