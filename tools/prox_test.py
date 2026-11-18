"""Find the VCNL4040s behind the Qwiic mux and print live readings.

    python tools/prox_test.py [--seconds 30]

Bring your hand toward one sensor at a time (within ~10 cm) and watch which
bar grows. Use that to decide which channel is left / center / right and put
them in PROX_MUX_CHANNELS in sunflower/config.py.
"""

import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from sunflower import config as C  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--seconds", type=float, default=30)
args = ap.parse_args()

import adafruit_tca9548a  # noqa: E402
import adafruit_vcnl4040  # noqa: E402
import board  # noqa: E402

i2c = board.I2C()
mux = adafruit_tca9548a.TCA9548A(i2c, address=C.MUX_ADDRESS)

print(f"Mux at {hex(C.MUX_ADDRESS)}. Scanning its 8 channels...")
found = {}
for ch in range(8):
    if not mux[ch].try_lock():
        continue
    try:
        addrs = mux[ch].scan()
    finally:
        mux[ch].unlock()
    # devices on the main bus show up on every channel; only list extras
    print(f"  channel {ch}: {[hex(a) for a in addrs]}")
    if 0x60 in addrs:
        found[ch] = adafruit_vcnl4040.VCNL4040(mux[ch])

if not found:
    sys.exit("No VCNL4040 (0x60) found on any mux channel. Check the Qwiic cables.")
print(f"VCNL4040 on channels {sorted(found)}  (config now says {C.PROX_MUX_CHANNELS})")
print("Move your hand toward each sensor. Ctrl-C to stop.\n")

chs = sorted(found)
end = time.monotonic() + args.seconds
try:
    while time.monotonic() < end:
        parts = []
        for ch in chs:
            try:
                v = found[ch].proximity
            except OSError:
                v = -1
            bar = "#" * min(20, max(0, v) // 10)
            parts.append(f"ch{ch}:{v:5d} {bar:<20}")
        print("  ".join(parts), flush=True)
        time.sleep(0.25)
except KeyboardInterrupt:
    pass
