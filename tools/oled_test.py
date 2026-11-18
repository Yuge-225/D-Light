"""Show every sunflower face on the OLED, one after another.

    python tools/oled_test.py [--hold 2.5] [--loops 2]
"""

import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from sunflower import config as C  # noqa: E402
from sunflower.hw.face import FACES, Face  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--hold", type=float, default=2.5, help="seconds per face")
ap.add_argument("--loops", type=int, default=2)
args = ap.parse_args()

face = Face(sim=False)
print(f"OLED {C.OLED_WIDTH}x{C.OLED_HEIGHT} at {hex(C.OLED_ADDRESS)}", flush=True)
try:
    for _ in range(args.loops):
        for name in FACES:
            print(f"  showing: {name}", flush=True)
            face.show(name)
            time.sleep(args.hold)
            face.current = None   # force redraw next time
finally:
    face.oled.fill(0)
    face.oled.show()
    print("done, screen cleared", flush=True)
