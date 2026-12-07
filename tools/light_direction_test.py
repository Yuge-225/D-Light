#!/usr/bin/env python3
"""Can the three VCNL4040s tell where the light comes from? (Run on the Pi, flower stopped.)

    systemctl --user stop sunflower
    .venv/bin/python tools/light_direction_test.py          # about 50 s, guided
    systemctl --user start sunflower

It reads the ambient light (raw counts) of the left / center / right sensor 5 times a
second. First 6 s of the room as it is (which side is the window?), then it asks for a
phone flashlight from the LEFT, the FRONT and the RIGHT, 8 s each, about 50 cm away,
then closer. At the end: the average of each step and the side that won.
"""

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from sunflower import config as C  # noqa: E402

NAMES = ("left", "center", "right")
STEPS = [("room as it is (no flashlight)", 6),
         ("flashlight from the LEFT, ~50 cm", 8),
         ("flashlight from the FRONT, ~50 cm", 8),
         ("flashlight from the RIGHT, ~50 cm", 8),
         ("flashlight from the LEFT, ~1.5 m", 8),
         ("flashlight from the RIGHT, ~1.5 m", 8),
         ("room again (flashlight off)", 5)]


def main():
    import board
    import adafruit_tca9548a
    import adafruit_vcnl4040 as v
    mux = adafruit_tca9548a.TCA9548A(board.I2C(), address=C.MUX_ADDRESS)
    sensors = []
    for ch in C.PROX_MUX_CHANNELS:
        s = v.VCNL4040(mux[ch])
        s.light_integration_time = v.VCNL4040.ALS_80MS      # widest range before it saturates
        sensors.append(s)
    time.sleep(0.3)

    results = []
    for title, secs in STEPS:
        for n in (3, 2, 1):
            print(f"\r>>> next: {title}  in {n}   ", end="", flush=True)
            time.sleep(1)
        print(f"\r>>> NOW: {title}{' ' * 20}")
        rows = []
        end = time.monotonic() + secs
        while time.monotonic() < end:
            vals = []
            for s in sensors:
                try:
                    vals.append(int(s.light))
                except OSError:
                    vals.append(-1)
            rows.append(vals)
            bars = "  ".join(f"{NAMES[i][0].upper()} {vals[i]:6d} {'#' * min(20, max(0, vals[i]) // 200):20s}"
                             for i in range(3))
            print(f"\r    {bars}", end="", flush=True)
            time.sleep(0.2)
        avg = [sum(r[i] for r in rows) / len(rows) for i in range(3)]
        results.append((title, avg))
        print()

    print("\n=== averages (raw ambient-light counts) ===")
    base = results[0][1]
    for title, avg in results:
        win = NAMES[max(range(3), key=lambda i: avg[i] - base[i])]
        print(f"{title:38s} L {avg[0]:7.0f}  C {avg[1]:7.0f}  R {avg[2]:7.0f}   brightest vs room: {win}")


if __name__ == "__main__":
    main()
