"""Rotary encoder hardware test: prints every turn and press.

    python tools/knob_test.py [--seconds 40]

In the app, counter-clockwise = go back a day, clockwise = toward today,
press = the flower talks about that day.
"""

import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from sunflower import config as C  # noqa: E402
from sunflower.hw.knob import Knob  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--seconds", type=float, default=40)
args = ap.parse_args()

knob = Knob(sim=False)
print(f"Knob type {C.KNOB_TYPE} at {hex(C.KNOB_ADDRESS)}. Turn it both ways, then press it.", flush=True)

pos, presses = 0, 0
end = time.monotonic() + args.seconds
try:
    while time.monotonic() < end:
        d = knob.delta()
        if d:
            pos += d
            way = "clockwise (toward today)" if d > 0 else "counter-clockwise (back a day)"
            print(f"  turn {d:+d}  {way:32s} position {pos:+d}", flush=True)
        if knob.clicked():
            presses += 1
            print(f">>> PRESS #{presses}", flush=True)
        time.sleep(0.02)
except KeyboardInterrupt:
    pass
print(f"done: position {pos:+d}, {presses} presses")
