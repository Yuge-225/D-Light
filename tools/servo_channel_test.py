#!/usr/bin/env python3
"""Can the servo on one Servo pHAT channel move at all? (Default: channel 2, the third servo.)

Moves only that channel: to the middle (90 degrees), a small wiggle either side, back to the
middle, then lets go (no pulses, so it does not buzz). Channels 0 and 1 (the head) are not
touched. Stop the flower first, since it drives the same board:

    systemctl --user stop sunflower
    .venv/bin/python tools/servo_channel_test.py            # channel 2, +-20 degrees
    .venv/bin/python tools/servo_channel_test.py --swing 45 # wider, once you know it is free
    systemctl --user start sunflower

The mechanism the servo is mounted in may not allow every angle: start small.
"""

import argparse
import sys
import time

sys.path.insert(0, __file__.rsplit("/tools/", 1)[0])
from sunflower import config as C  # noqa: E402


def glide(servo, a, b, seconds):
    steps = max(1, int(seconds * 50))
    for i in range(1, steps + 1):
        servo.angle = a + (b - a) * i / steps
        time.sleep(seconds / steps)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--channel", type=int, default=2)
    ap.add_argument("--swing", type=float, default=20, help="degrees either side of the middle (max 80)")
    ap.add_argument("--center", type=float, default=90)
    ap.add_argument("--times", type=int, default=2)
    args = ap.parse_args()
    if args.channel in (C.PAN_CHANNEL, C.TILT_CHANNEL):
        sys.exit(f"channel {args.channel} is the head ({'pan' if args.channel == C.PAN_CHANNEL else 'tilt'}); "
                 "use tools/servo_test.py for it")
    swing = max(1.0, min(80.0, args.swing))
    lo, hi = max(0.0, args.center - swing), min(180.0, args.center + swing)

    from adafruit_servokit import ServoKit
    kit = ServoKit(channels=C.SERVO_CHANNELS)
    pca = kit._pca
    pca.mode1_reg = pca.mode1_reg & ~0x01      # the mux shares 0x70 with the PCA9685's all-call
    servo = kit.servo[args.channel]
    servo.set_pulse_width_range(*C.SERVO_PULSE_RANGE)
    servo.actuation_range = 180

    print(f"channel {args.channel}: middle {args.center:.0f}, then {lo:.0f} <-> {hi:.0f}, {args.times}x")
    try:
        servo.angle = args.center
        time.sleep(0.8)
        pos = args.center
        for n in range(args.times):
            for target in (lo, hi):
                print(f"  -> {target:.0f}")
                glide(servo, pos, target, 0.8)
                pos = target
                time.sleep(0.4)
        print(f"  -> {args.center:.0f}")
        glide(servo, pos, args.center, 0.6)
        time.sleep(0.5)
    finally:
        servo.angle = None                       # let go: no pulses, no buzzing
        print("released. Did it move? If not: check the plug (orange on SIG), and power on the pHAT USB-C.")


if __name__ == "__main__":
    main()
