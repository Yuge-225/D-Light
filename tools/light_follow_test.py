#!/usr/bin/env python3
"""Shine a phone flashlight at the flower: does it see where the light comes from?
(Run on the Pi with the flower stopped; no laptop needed while it runs.)

    systemctl --user stop sunflower
    .venv/bin/python tools/light_follow_test.py            # 90 s; --no-turn keeps the head still
    systemctl --user start sunflower

First it measures the room for 3 s (keep the flashlight off). Then, 5 times a second, it
compares each of the three VCNL4040s (left / center / right, the ones that see people)
with its own room level:
  OLED     three bars (how many times brighter than the room) and an arrow to the winner
  speaker  "Light on my left!" / "in front" / "on my right!" when the winner changes
  head     turns toward that side (unless --no-turn), back to the middle when it is gone
At the end it says and prints the strongest reading each sensor saw.
"""

import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from sunflower import config as C  # noqa: E402

NAMES = ("left", "center", "right")
WORDS = {"left": "Light on my left!", "center": "Light in front of me!", "right": "Light on my right!"}
PAN = {"left": C.PROX_SENSOR_ANGLES[0] * 0.7, "center": 0.0, "right": C.PROX_SENSOR_ANGLES[2] * 0.7}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seconds", type=float, default=90)
    ap.add_argument("--ratio", type=float, default=1.5, help="this many times the room level counts as a light")
    ap.add_argument("--no-turn", action="store_true", help="keep the head still")
    args = ap.parse_args()

    import board
    import adafruit_tca9548a
    import adafruit_vcnl4040 as v
    from PIL import Image, ImageDraw
    from sunflower.hw.face import Face
    from sunflower.hw.servos import Head
    from sunflower.hw.voice import Voice

    voice, face = Voice(), Face()
    head = None if args.no_turn else Head()
    mux = adafruit_tca9548a.TCA9548A(board.I2C(), address=C.MUX_ADDRESS)
    sensors = []
    for ch in C.PROX_MUX_CHANNELS:
        s = v.VCNL4040(mux[ch])
        s.light_integration_time = v.VCNL4040.ALS_80MS
        sensors.append(s)

    def read():
        out = []
        for s in sensors:
            try:
                out.append(max(1, int(s.light)))
            except OSError:
                out.append(1)
        return out

    def oled(lines=None, ratios=None, win=None):
        if face.sim:
            return
        img = Image.new("1", (C.OLED_WIDTH, C.OLED_HEIGHT))
        d = ImageDraw.Draw(img)
        if lines:
            for i, line in enumerate(lines[:3]):
                d.text((0, i * 10), line, fill=1)
        if ratios:
            for i, r in enumerate(ratios):
                x0 = 4 + i * 42
                d.text((x0, 0), f"{'LCR'[i]} x{r:.1f}", fill=1)
                h = min(18, round((r - 1) * 9)) if r > 1 else 0
                d.rectangle((x0, 30 - 18, x0 + 30, 30), outline=1)
                if h > 0:
                    d.rectangle((x0, 30 - h, x0 + 30, 30), fill=1)
                if win == NAMES[i]:
                    d.polygon([(x0 + 33, 21), (x0 + 38, 17), (x0 + 38, 25)], fill=1)
        face._push(img)

    if head:
        head.move(pan=0, lift=0.5, duration=0.6)
    voice.say("Light test. Keep the flashlight off for a moment.")
    oled(["LIGHT TEST", "flashlight OFF...", "measuring room"])
    time.sleep(1.5)
    rows = []
    for _ in range(15):
        rows.append(read())
        time.sleep(0.2)
    base = [sum(r[i] for r in rows) / len(rows) for i in range(3)]
    print(f"room level  L {base[0]:.0f}  C {base[1]:.0f}  R {base[2]:.0f}")
    voice.say("Now shine your flashlight at me, from the left, the front, or the right.")

    best = [1.0, 1.0, 1.0]
    said, shown, streak, last_win = None, None, 0, None
    end = time.monotonic() + args.seconds
    try:
        while time.monotonic() < end:
            vals = read()
            ratios = [vals[i] / base[i] for i in range(3)]
            best = [max(best[i], ratios[i]) for i in range(3)]
            i_max = max(range(3), key=lambda i: ratios[i])
            win = NAMES[i_max] if ratios[i_max] >= args.ratio else None
            streak = streak + 1 if win == last_win else 1
            last_win = win
            if streak >= 2 and win != shown:          # two readings in a row: not a flicker
                shown = win
                if win and win != said:
                    voice.say(WORDS[win])
                    said = win
                if head:
                    head.move(pan=PAN[win] if win else 0.0, duration=0.5)
                if not win:
                    said = None
            oled(ratios=ratios, win=shown)
            print(f"\r  L x{ratios[0]:5.1f}  C x{ratios[1]:5.1f}  R x{ratios[2]:5.1f}   -> {shown or '-':6s}",
                  end="", flush=True)
            time.sleep(0.2)
    except KeyboardInterrupt:
        pass
    print()
    summary = (f"Strongest light: left {best[0]:.1f} times, center {best[1]:.1f} times, "
               f"right {best[2]:.1f} times the room.")
    print(summary)
    oled(["TEST DONE  best:", f"L x{best[0]:.1f} C x{best[1]:.1f}", f"R x{best[2]:.1f}"])
    voice.say(summary)
    if head:
        head.move(pan=0, duration=0.6)
        head.release()
    time.sleep(6)                                     # let the voice finish


if __name__ == "__main__":
    main()
