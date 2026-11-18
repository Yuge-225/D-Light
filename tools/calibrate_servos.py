"""Find the servo angles for config.py (run on the Pi).

    python tools/calibrate_servos.py

Keys:  a/d = pan -/+ 2°   w/s = tilt +/- 2°   A/D/W/S = 10°   c = center pan
       p = print current angles   q = quit
Find: PAN_CENTER_DEG (head straight ahead), TILT_DOWN_DEG (fully drooped,
without hitting anything) and TILT_UP_DEG (fully lifted).
"""

import sys
import termios
import tty
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from sunflower import config as C  # noqa: E402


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
    for ch in (C.PAN_CHANNEL, C.TILT_CHANNEL):
        kit.servo[ch].set_pulse_width_range(*C.SERVO_PULSE_RANGE)
    pan, tilt = float(C.PAN_CENTER_DEG), float((C.TILT_DOWN_DEG + C.TILT_UP_DEG) / 2)
    print(__doc__)
    while True:
        pan, tilt = max(0, min(180, pan)), max(0, min(180, tilt))
        kit.servo[C.PAN_CHANNEL].angle = pan
        kit.servo[C.TILT_CHANNEL].angle = tilt
        print(f"\rpan={pan:5.1f}  tilt={tilt:5.1f}   ", end="", flush=True)
        k = getch()
        step = 10 if k.isupper() else 2
        k = k.lower()
        if k == "a": pan -= step
        elif k == "d": pan += step
        elif k == "w": tilt += step
        elif k == "s": tilt -= step
        elif k == "c": pan = C.PAN_CENTER_DEG
        elif k == "p": print(f"\nPAN={pan}  TILT={tilt}")
        elif k in ("q", "\x03"):
            break
    for ch in (C.PAN_CHANNEL, C.TILT_CHANNEL):
        kit.servo[ch].angle = None
    print()


if __name__ == "__main__":
    main()
