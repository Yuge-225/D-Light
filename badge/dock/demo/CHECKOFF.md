# Check-off steps, November 30, 2026

What to do so the badge feeds the sunflower in front of the teaching team. Every command below was run on the sunflower's Raspberry Pi on November 29 (see [`../README.md`](../README.md)).

On the Pi, the bridge and these scripts are in `~/dlight_badge/`. The sunflower program is in `~/IDD_Final_Project/`.

## Before the check-off

1. Keep the badge on its cable until you leave. It runs about 5.7 hours on a full battery.
2. Wear it outdoors for 40 minutes or more, on the chest of the coat, sensor uncovered. The sunflower counts minutes at 1,000 lux or more and wants 30 of them. Do this in daylight; sunset is about 4:30 pm.
3. Do not press Reset, and do not let the battery run flat. The badge has no clock. After a restart nobody knows how long it was off, so the bridge leaves out everything recorded before it.
4. Dock within about 5 hours of taking it off the cable.

The badge was cleared at 22:47 on November 29. It holds 27 hours of records, so it will not start overwriting before about 01:45 on December 1. No clear is needed on the morning of the check-off.

## At the Pi

Start the sunflower with its sync server on and its own data folder:

```bash
~/dlight_badge/start_flower.sh ~/dlight_badge/checkoff ~/dlight_badge/logs/checkoff.log
```

Start the bridge:

```bash
python3 ~/dlight_badge/badge_dock.py --loop
```

Snap the badge onto the magnetic cable. The bridge reads it in about 5 seconds and the sunflower reacts: face, screen text, voice and head movement.

Stop the sunflower afterwards:

```bash
~/dlight_badge/stop_flower.sh
```

[`start_flower.sh`](start_flower.sh) runs the teammates' usual command without `--no-server` (that option switches badge intake off) and without `--demo-week` (that one clears day files). To type the sunflower's own commands (`m`, `h`, `s`, `q`), start it by hand instead:

```bash
cd ~/IDD_Final_Project && .venv/bin/python -m sunflower.app --no-tft --data ~/dlight_badge/checkoff
```

## If the real data does not make the flower happy

Replay the generated sunny day. Say out loud that it is generated data, not worn data.

```bash
cd ~/dlight_badge && python3 badge_dock.py --replay synthetic_good_sun.txt --end-now
```

Use a fresh data folder for this (start the sunflower again with another folder name). Otherwise the replay is added on top of the real records of the day.

## What can go wrong

| What you see | Likely cause | What to do |
| --- | --- | --- |
| `no badge found` | The magnetic tip is not seated, or the cable is in a charge-only port. | Re-seat the tip. `ls /dev/ttyACM*` should list a port. |
| `URLError` or connection refused | The sunflower is not running, or was started with `--no-server`. | Start it with `start_flower.sh`. |
| "droopy" after a sunny walk | The badge restarted during the day, so the walk was left out. | Read the bridge's summary: it says how many records were left out. `--include-old` sends them with guessed times. |
| Flower does not react at all | The upload was for an earlier day. The sunflower reacts to today only. | Check the Pi's clock with `date`. |
