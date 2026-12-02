#!/usr/bin/env python3
"""D-Light demo wrapper for the sunflower (SUN-12).

Runs the teammates' sunflower program as it is and adds three things for the
show. No file of theirs is changed; this script is started in place of
`python -m sunflower.app`, from their repository folder, with the same options:

    cd ~/IDD_Final_Project
    .venv/bin/python ~/dlight_badge/flower_demo.py --no-tft --data ~/dlight_badge/demo_data

Added keyboard commands (the original ones still work):
    demo sunny     pretend today was a sunny day (their own "sunny" demo day)
    demo dark      pretend today had no bright light at all
    joy            the jubilant routine: a UV torch on the docked badge, or the
                   badge's two buttons held together

Both "demo" commands replace today's samples with generated ones, as their
`h <kind>` command does. Use a data folder of its own.

Added HTTP endpoint, for the dock bridge (badge_dock.py --loop --demo):
    POST http://127.0.0.1:8766/demo   {"cmd": "sunny" | "dark" | "joy"}
    GET  http://127.0.0.1:8766/demo/health
It listens on this computer only unless --demo-host 0.0.0.0 is given.
"""

import argparse
import json
import os
import random
import sys
import threading
import time
from datetime import date, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

DEMO_PORT = 8766
DEMO_CMDS = {"sunny": "demo sunny", "dark": "demo dark", "joy": "joy"}
JOY_GAP_S = 3.0  # a second "joy" this soon after the first is dropped


def dark_day(Sample, day=None):
    """A day indoors: 07:00 to 19:00, one sample a minute, office light, no UV.
    Same shape as the teammates' simdata.make_day, with no time outside."""
    rng = random.Random("dark")
    start = datetime.combine(day or date.today(), datetime.min.time()) + timedelta(hours=7)
    return [Sample((start + timedelta(minutes=m)).timestamp(), round(rng.uniform(150, 500), 1), 0.0)
            for m in range(12 * 60)]


def jubilant(head, face, eases, tempo=1.0):
    """Over the moon: spring up, shimmy, bounce, look round, finish tall.
    About 6 seconds at tempo 1.0. No step asks more speed of a servo than
    the teammates' own gestures do (their "worried" shake for pan, their
    "happy" spring for lift); test_demo.py checks that."""
    d = lambda seconds: seconds / tempo
    face.show("surprised")
    head.move(pan=0, lift=0.3, duration=d(0.35))                          # crouch
    head.move(lift=1.0, duration=d(1.0), ease=eases["out_back"])          # spring up
    face.show("happy")
    for a in (18, -18, 18, -18, 0):                                       # shimmy
        head.move(pan=a, duration=d(0.18), ease=eases["in_out"])
    for _ in range(3):                                                    # bounce
        head.move(lift=0.75, duration=d(0.22), ease=eases["in_out"])
        head.move(lift=1.0, duration=d(0.26), ease=eases["out"])
    head.move(pan=-30, lift=0.85, duration=d(0.4))                        # look round, delighted
    head.move(pan=30, lift=1.0, duration=d(0.6))
    head.move(pan=0, lift=0.8, duration=d(0.4))
    head.move(lift=1.0, duration=d(0.6), ease=eases["out_back"])          # finish tall
    for a in (10, -10, 0):
        head.move(pan=a, duration=d(0.2))


def make_demo_class(app, tempo=1.0):
    """The teammates' Sunflower class with the demo commands added."""
    from sunflower import simdata
    from sunflower.hw.servos import ease_in_out, ease_out, ease_out_back
    from sunflower.logic import advice
    from sunflower.logic.exposure import Sample

    eases = {"in_out": ease_in_out, "out": ease_out, "out_back": ease_out_back}

    class DemoSunflower(app.Sunflower):
        joy_done = float("-inf")

        def handle_command(self, line):
            parts = line.strip().lower().split()
            if len(parts) == 2 and parts[0] == "demo" and parts[1] in ("sunny", "dark"):
                self.demo_day(parts[1])
            elif parts == ["joy"]:
                self.do_joy()
            else:
                super().handle_command(line)

        def demo_day(self, kind):
            print(f"  [demo] pretend day: {kind}. Generated data, not from the badge.")
            samples = simdata.make_day("sunny") if kind == "sunny" else dark_day(Sample)
            self.mode, self.review_offset = "idle", 0
            self.store.clear_day(self.today())
            self.store.add_samples(samples)
            self.do_home()

        def do_joy(self):
            if time.monotonic() - self.joy_done < JOY_GAP_S:
                print("  [demo] joy asked again too soon; skipped")
                return
            print("  [demo] joy: the jubilant routine. Asked for by the badge or the bridge, not by the day's data.")
            self.mode, self.review_offset = "idle", 0
            self.say(advice.Message("SUNSHINE!!", "I can feel it\nright now!",
                                    "Woohoo! Sunshine! I can feel it right now!"))
            jubilant(self.head, self.face, eases, tempo)
            self.rest_lift = self.head.lift
            self.joy_done = time.monotonic()

    return DemoSunflower


def tolerate_missing_parts(app):
    """Let the flower start when the knob or the proximity sensors do not
    answer (a loose cable): that part is replaced by the program's own
    no-hardware stand-in and a warning is printed. The head, face, screen and
    voice are not covered; without them there is nothing to show."""
    real_knob, real_prox, sim_prox = app.Knob, app.RealProximity, app.SimProximity

    def knob(sim=False):
        try:
            return real_knob(sim=sim)
        except (ValueError, OSError, RuntimeError) as e:
            print(f"[demo] WARNING: the knob does not answer ({e}); running without it")
            return real_knob(sim=True)

    def prox():
        try:
            return real_prox()
        except (ValueError, OSError, RuntimeError) as e:
            print(f"[demo] WARNING: the proximity sensors do not answer ({e}); the flower will not follow people")
            return sim_prox()

    app.Knob, app.RealProximity = knob, prox


def start_demo_server(put_command, host, port):
    """Tiny HTTP server for the dock bridge. put_command(text) queues a
    keyboard command for the sunflower's main loop."""

    class Handler(BaseHTTPRequestHandler):
        def _reply(self, code, obj):
            data = json.dumps(obj).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            if self.path == "/demo/health":
                self._reply(200, {"ok": True, "demo": True})
            else:
                self._reply(404, {"ok": False, "error": "not found"})

        def do_POST(self):
            if self.path != "/demo":
                return self._reply(404, {"ok": False, "error": "not found"})
            try:
                n = int(self.headers.get("Content-Length", 0))
                cmd = json.loads(self.rfile.read(n)).get("cmd")
            except (ValueError, AttributeError) as e:
                return self._reply(400, {"ok": False, "error": str(e)})
            if cmd not in DEMO_CMDS:
                return self._reply(400, {"ok": False, "error": "cmd must be one of " + ", ".join(DEMO_CMDS)})
            put_command(DEMO_CMDS[cmd])
            self._reply(200, {"ok": True, "cmd": cmd, "demo": True})

        def log_message(self, *args):
            pass

    srv = ThreadingHTTPServer((host, port), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def main(argv=None):
    ap = argparse.ArgumentParser(description="D-Light sunflower with the demo commands", add_help=False)
    ap.add_argument("--repo", default=os.getcwd(), help="the sunflower repository (default: current folder)")
    ap.add_argument("--demo-host", default="127.0.0.1")
    ap.add_argument("--demo-port", type=int, default=DEMO_PORT)
    ap.add_argument("--joy-tempo", type=float, default=1.0, help="below 1 slows the jubilant routine down")
    args, rest = ap.parse_known_args(argv)

    sys.path.insert(0, args.repo)
    try:
        from sunflower import app
    except ImportError as e:
        sys.exit(f"flower_demo: cannot import the sunflower program from {args.repo} ({e}); "
                 "run this from the sunflower repository or give --repo")

    Demo = make_demo_class(app, args.joy_tempo)
    tolerate_missing_parts(app)

    class Served(Demo):
        def run(self):
            try:
                start_demo_server(lambda text: self.events.put(("cmd", text)), args.demo_host, args.demo_port)
                print(f"[demo] DEMO WRAPPER: commands 'demo sunny', 'demo dark', 'joy'; "
                      f"listening on {args.demo_host}:{args.demo_port}")
            except OSError as e:
                print(f"[demo] demo endpoint not started: {e}")
            super().run()

    app.Sunflower = Served  # app.main() builds whatever class this name holds
    app.main(rest)


if __name__ == "__main__":
    main()
