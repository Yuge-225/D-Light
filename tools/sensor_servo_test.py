"""Hand near a sensor -> servos wiggle 5 times.

    python tools/sensor_servo_test.py [--seconds 90] [--threshold 30]

    ch0 (center)  -> servo channel 0 wiggles
    ch1 (right)   -> servo channel 1 wiggles
    ch7 (left)    -> both servos wiggle together

Keep hands away for the first 2 seconds (baseline measurement).
"""

import argparse
import math
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from sunflower import config as C  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--seconds", type=float, default=90)
ap.add_argument("--threshold", type=float, default=15,
                help="counts above baseline that count as a hand")
ap.add_argument("--swing", type=float, default=25, help="degrees each side of 90")
args = ap.parse_args()

import adafruit_tca9548a  # noqa: E402
import adafruit_vcnl4040  # noqa: E402
import board  # noqa: E402
from adafruit_servokit import ServoKit  # noqa: E402

kit = ServoKit(channels=C.SERVO_CHANNELS)   # create first: turns off PCA9685 all-call 0x70
for ch in (0, 1):
    kit.servo[ch].set_pulse_width_range(*C.SERVO_PULSE_RANGE)
mux = adafruit_tca9548a.TCA9548A(board.I2C(), address=C.MUX_ADDRESS)
from sunflower.hw.proximity import make_sensitive  # noqa: E402

SENSORS = {ch: make_sensitive(adafruit_vcnl4040.VCNL4040(mux[ch])) for ch in (0, 1, 7)}
ACTION = {0: [0], 1: [1], 7: [0, 1]}        # sensor channel -> servo channels


def read(ch):
    try:
        return SENSORS[ch].proximity
    except OSError:
        return 0


def wiggle(servos, times=5, swing=25.0, period=0.7):
    """Smooth sine wiggle around 90 degrees, all given servos together."""
    steps = int(period * 50)
    for _ in range(times):
        for i in range(steps):
            a = 90 + swing * math.sin(2 * math.pi * i / steps)
            for s in servos:
                kit.servo[s].angle = a
            time.sleep(period / steps)
    for s in servos:
        kit.servo[s].angle = 90


try:
    for s in (0, 1):
        kit.servo[s].angle = 90
    print("Measuring baseline, keep hands away...", flush=True)
    samples = []
    for _ in range(20):
        samples.append({ch: read(ch) for ch in SENSORS})
        time.sleep(0.1)
    base = {ch: sum(s[ch] for s in samples) / len(samples) for ch in SENSORS}
    print("baseline: " + "  ".join(f"ch{ch}={base[ch]:.0f}" for ch in SENSORS), flush=True)
    print(f"Ready. Hand near ch0 -> servo 0, ch1 -> servo 1, ch7 -> both. "
          f"Threshold +{args.threshold:.0f}. Ctrl-C to stop.\n", flush=True)

    armed = {ch: True for ch in SENSORS}
    end = time.monotonic() + args.seconds
    last_print = 0.0
    while time.monotonic() < end:
        vals = {ch: read(ch) for ch in SENSORS}
        now = time.monotonic()
        if now - last_print > 0.5:
            print("  " + "  ".join(f"ch{ch}:{vals[ch]:5d}" for ch in SENSORS), flush=True)
            last_print = now
        for ch, v in vals.items():
            over = v - base[ch]
            if armed[ch] and over >= args.threshold:
                names = " + ".join(f"servo {s}" for s in ACTION[ch])
                print(f">>> ch{ch} sees your hand ({v}) -> {names} wiggle x5", flush=True)
                wiggle(ACTION[ch], swing=args.swing)
                armed[ch] = False
                break
            if not armed[ch] and over < args.threshold / 2:
                armed[ch] = True            # hand moved away: ready again
        time.sleep(0.05)
except KeyboardInterrupt:
    pass
finally:
    for s in (0, 1):
        kit.servo[s].angle = None
    print("done, servos released", flush=True)
