"""Gentle servo check: center both servos, then small slow sweeps around 90°.

    python tools/servo_test.py [--range 20]
"""

import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from sunflower import config as C  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--range", type=float, default=20, help="degrees each side of 90")
ap.add_argument("--center", action="store_true",
                help="move both to 90 and HOLD (for attaching horns), Ctrl-C to release")
args = ap.parse_args()

from adafruit_servokit import ServoKit  # noqa: E402

kit = ServoKit(channels=C.SERVO_CHANNELS)
for ch in (C.PAN_CHANNEL, C.TILT_CHANNEL):
    kit.servo[ch].set_pulse_width_range(*C.SERVO_PULSE_RANGE)


def sweep(ch, name, lo, hi, step=1.0, dt=0.04):
    print(f"{name} (channel {ch}): 90 -> {hi:.0f} -> {lo:.0f} -> 90", flush=True)
    path = [90 + i * step for i in range(int((hi - 90) / step) + 1)]
    path += [hi - i * step for i in range(int((hi - lo) / step) + 1)]
    path += [lo + i * step for i in range(int((90 - lo) / step) + 1)]
    for a in path:
        kit.servo[ch].angle = a
        time.sleep(dt)


try:
    print("centering both at 90", flush=True)
    kit.servo[C.PAN_CHANNEL].angle = 90
    kit.servo[C.TILT_CHANNEL].angle = 90
    time.sleep(1.0)
    if args.center:
        print("holding at 90. Attach the horns now. Ctrl-C to release.", flush=True)
        while True:
            time.sleep(1)
    r = args.range
    sweep(C.PAN_CHANNEL, "pan", 90 - r, 90 + r)
    time.sleep(2.0)
    sweep(C.TILT_CHANNEL, "tilt", 90 - r, 90 + r)
    time.sleep(1.0)
    print("done, both at 90", flush=True)
finally:
    for ch in (C.PAN_CHANNEL, C.TILT_CHANNEL):
        kit.servo[ch].angle = None   # stop pulses so they don't buzz
