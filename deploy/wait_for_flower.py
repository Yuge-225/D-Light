"""Wait (up to 60 s) until the sunflower's HTTP server answers. Used before the badge bridge
starts, so a badge that is already docked at boot is not read while nobody can take its data."""

import time
import urllib.request

for _ in range(60):
    try:
        urllib.request.urlopen("http://127.0.0.1:8765/api/health", timeout=1)
        print("flower is up")
        break
    except OSError:
        time.sleep(1)
else:
    print("flower did not answer in 60 s; starting the bridge anyway")
