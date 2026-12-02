#!/usr/bin/env python3
"""Find the leaf angles for config.py (run on the Pi, with the flower stopped).

    systemctl --user stop sunflower
    .venv/bin/python tools/calibrate_leaves.py           # --right: start on the right leaf
    systemctl --user start sunflower

Keys:  1 / 2      choose the LEFT leaf (channel 2) or the RIGHT leaf (channel 3)
       w / s      move the chosen leaf +2 / -2 degrees   (W / S: 10 degrees)
       d  r  u    save the current angle as that leaf's DOWN (sad), REST or UP (happy)
       t          try it: both leaves go down, rest, up, rest with the saved angles
       q          quit and print the lines for sunflower/config.py

Move slowly near the ends: stop before a leaf presses against the body or the base.
Only the leaves move; the head is not touched.
"""

import sys
import termios
import time
import tty
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from sunflower import config as C  # noqa: E402

NAMES = {1: "LEFT", 2: "RIGHT"}


def getch():
    fd = sys.stdin.fileno()
    old = termios.tcgetattr(fd)
    try:
        tty.setraw(fd)
        return sys.stdin.read(1)
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, old)


def main():
    from adafruit_servokit import ServoKit
    kit = ServoKit(channels=C.SERVO_CHANNELS)
    pca = kit._pca
    pca.mode1_reg = pca.mode1_reg & ~0x01        # the mux shares 0x70 with the all-call address
    ch = {1: C.LEAF_LEFT_CHANNEL, 2: C.LEAF_RIGHT_CHANNEL}
    saved = {1: list(C.LEAF_LEFT_DEG), 2: list(C.LEAF_RIGHT_DEG)}   # down, rest, up
    angle = {1: float(saved[1][1]), 2: float(saved[2][1])}
    for i in (1, 2):
        kit.servo[ch[i]].set_pulse_width_range(*C.SERVO_PULSE_RANGE)
        kit.servo[ch[i]].actuation_range = 180
        kit.servo[ch[i]].angle = angle[i]
    leaf = 2 if "--right" in sys.argv else 1     # --right: start on the right leaf
    print(__doc__)

    def show(note=""):
        print(f"\r{NAMES[leaf]:5s} leaf  angle {angle[leaf]:5.1f}   "
              f"LEFT down/rest/up {saved[1]}   RIGHT {saved[2]}  {note}        ", end="", flush=True)

    def glide(i, a, b, sec=0.6):
        for k in range(1, 31):
            kit.servo[ch[i]].angle = a + (b - a) * k / 30
            time.sleep(sec / 30)

    show()
    try:
        while True:
            k = getch()
            if k in ("q", "\x03"):
                break
            if k in "12":
                leaf = int(k)
            elif k.lower() in "ws":
                step = 10 if k.isupper() else 2
                angle[leaf] = max(0.0, min(180.0, angle[leaf] + (step if k.lower() == "w" else -step)))
                kit.servo[ch[leaf]].angle = angle[leaf]
            elif k in "dru":
                saved[leaf]["dru".index(k)] = round(angle[leaf])
                show(f"saved {['DOWN', 'REST', 'UP'][('dru'.index(k))]}")
                continue
            elif k == "t":
                for pose in (1, 0, 1, 2, 1):            # rest, down, rest, up, rest
                    for i in (1, 2):
                        glide(i, angle[i], saved[i][pose])
                        angle[i] = float(saved[i][pose])
                    time.sleep(0.3)
            show()
    finally:
        for i in (1, 2):
            kit.servo[ch[i]].angle = None
    print("\n\nPut these in sunflower/config.py (or send them to Claude):")
    print(f"LEAF_LEFT_DEG = ({saved[1][0]}, {saved[1][1]}, {saved[1][2]})    # down, rest, up")
    print(f"LEAF_RIGHT_DEG = ({saved[2][0]}, {saved[2][1]}, {saved[2][2]})   # down, rest, up")


if __name__ == "__main__":
    main()
