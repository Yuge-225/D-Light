"""Pretend to be the badge: POST a fake day of samples to the sunflower.

    python tools/fake_badge.py --day sunny [--url http://raspberrypi.local:8765]
"""

import argparse
import json
import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from sunflower.simdata import PROFILES, make_day  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--day", choices=PROFILES, default="sunny")
ap.add_argument("--url", default="http://localhost:8765")
args = ap.parse_args()

body = {"badge_id": "fake", "samples": [s.__dict__ for s in make_day(args.day)]}
req = urllib.request.Request(args.url + "/api/sync", json.dumps(body).encode(),
                             {"Content-Type": "application/json"})
with urllib.request.urlopen(req, timeout=5) as r:
    print(r.read().decode())
