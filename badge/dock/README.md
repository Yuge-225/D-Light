# Dock bridge

[`badge_dock.py`](badge_dock.py) connects the badge to the sunflower. It runs on whichever computer the badge's magnetic cable is plugged into, normally the sunflower's Raspberry Pi.

The badge answers `DUMP` on its USB serial console. The sunflower ([Yuge-225/D-Light](https://github.com/Yuge-225/D-Light)) takes badge data only as an HTTP POST to `/api/sync` on port 8765, with `t`, `lux` and `uvi` per sample. The bridge reads one and sends the other, so neither side has to change.

It uses the Python standard library only. Nothing has to be installed on the Pi.

## Use

Start the sunflower **without** `--no-server` (that option switches the sync server off). Then, with the badge on the cable:

```bash
python3 badge_dock.py --loop
```

It waits for the badge, uploads the new records, and waits for the next dock. Other ways to run it:

| Command | What it does |
| --- | --- |
| `python3 badge_dock.py` | Read the badge once and upload. |
| `python3 badge_dock.py --dry-run` | Read and print a summary. Uploads nothing. |
| `python3 badge_dock.py --url http://HOST:8765` | Upload to a sunflower on another machine. |
| `python3 badge_dock.py --replay FILE --end-now` | Re-send a saved dump as if it had just ended. For demos. |
| `python3 badge_dock.py --clear` | Empty the badge after a successful upload. |
| `python3 badge_dock.py --loop --demo` | For the show: act on the badge's demo day and watch the docked badge for a UV torch. See [`demo/DEMO.md`](demo/DEMO.md). |

Every dump is saved to `~/dlight_badge/dumps/` before anything is uploaded.

## Demo mode (SUN-12)

Written November 30, 2026; tested on a computer only, not yet on the badge or the Pi. [`demo/DEMO.md`](demo/DEMO.md) has the steps and the list of what is not verified.

- A long press on the badge sets a demo day, "sunny" or "dark". With `--demo`, a dock of such a badge uploads nothing and leaves `state.json` alone. The bridge asks [`demo/flower_demo.py`](demo/flower_demo.py), a wrapper around the sunflower program, to act out that day.
- After that the port stays open and the badge reports its UV reading four times a second. Three readings in a row at or above `--uv-threshold` make the flower jump for joy.
- Without `--demo`, and with older badge firmware, the bridge behaves as before.

```bash
SUNFLOWER_REPO=/path/to/IDD_Final_Project python3 test_demo.py
```

runs the checks, the last one end to end with a simulated badge. Without `SUNFLOWER_REPO` the checks that need the teammates' program are skipped.

## What it decides

- **Time.** The badge has no clock. The newest record is taken to be from just before docking, and each earlier one is 60 s older.
- **Restarts.** If the badge was off for a while (flat battery, Reset button), nobody knows for how long. Records from before the last restart are not uploaded unless `--include-old` is given.
- **Sending once.** The sunflower drops duplicates by timestamp, but a second dock would give the same records new timestamps. So the bridge remembers the last sequence number it sent (`~/dlight_badge/state.json`) and sends only newer ones. The badge does not have to be cleared.
- **Sensor errors.** Records flagged with a sensor error are not uploaded. The sunflower would read them as darkness.

## Limits to know

- **Replay counts twice.** `--replay` sends every record with a new time. If the sunflower already has those records from a live dock, it stores them again. Replay into a fresh `--data` folder.
- **Docking just after midnight.** The sunflower reacts to the newest day only, so it judges the few minutes since midnight and ignores the day before.
- **Timestamps are good to about a minute.** Each dock places its newest record 60 s before the dock time. Across two docks the spacing at the join can be off by up to a minute.
- **The Pi's time zone decides where a day ends.** The sunflower files samples by the Pi's local date.

## Tested, November 29, 2026

On a Mac with the real badge on the magnetic cable, against the real sunflower program in its no-hardware mode (`--sim --offline`):

| Test | Result |
| --- | --- |
| Live dock | 30 records sent and stored; the sunflower reacted "droopy", correct for indoor light. |
| Second dock two minutes later | Only the 3 new records were sent. No double counting. |
| Synthetic sunny day (45 bright minutes), replayed | "happy", score 0.90. |
| Synthetic high-UV day, replayed | "too_much", 14.4 SED. |
| 1,700 records | All stored. Went out as three requests, so the sunflower reacted three times; the request size was then raised so a full badge (1,620 records) goes in one. |
| Sunflower stopped | Clear error, exit code 2, dump kept, upload state untouched. |

[`demo/synthetic_good_sun.txt`](demo/synthetic_good_sun.txt) is the synthetic sunny day from this test. It was generated, not worn. Replay it with `--replay demo/synthetic_good_sun.txt --end-now`.

## Tested on the sunflower's Raspberry Pi, November 29, 2026

On the teammates' Raspberry Pi 5, with the sunflower program unchanged (its 30 Python files match the GitHub repository) and a separate data folder. The Pi's own Python 3.11 ran the bridge; nothing was installed.

| Test | Result |
| --- | --- |
| Badge on the Mac, sunflower on the Pi in no-hardware mode | 307 records uploaded over the home network and stored; "droopy". |
| Bridge on the Pi, synthetic sunny day replayed, no-hardware mode | 240 records stored; "happy", 45 bright minutes. |
| Badge on the Pi's USB port, real sunflower (servo board, sensors, speaker), `--loop` | The badge appeared as `/dev/ttyACM0`. Read in 5 seconds; 312 records stored. The sunflower's log shows "So hungry... only 0 min bright light" and the droopy line spoken. |
| Synthetic sunny day replayed into the real sunflower, fresh data folder | Log shows "Yum, sunshine! 45 min bright light, ~407 IU vit D" and the happy line spoken. |

| Badge taken off for 4.5 minutes and put back, `--loop` still running | The bridge saw it leave and return. Of 331 usable records, 312 had been sent before; only the 19 new ones were uploaded and stored. |
| `--clear` | The 10 new records were uploaded first, then the badge answered `OK cleared next_seq=739`. Read again at once: 0 records, no error. Two minutes later it held records 739 and 740, and a dock sent just those two. Numbering carries on after a clear, so the bridge's memory of what it sent stays valid. |
| `demo/stop_flower.sh` | The sunflower quit by itself, showed "Good night" and released the servos. |

No errors in either sunflower log. The results above are read from logs over SSH. What the flower's head did was not seen by the person running the test.

[`demo/CHECKOFF.md`](demo/CHECKOFF.md) has the steps for the check-off. [`demo/start_flower.sh`](demo/start_flower.sh) and [`demo/stop_flower.sh`](demo/stop_flower.sh) are the scripts used on the Pi.

Not tested yet: a badge that has started overwriting old records (it holds 1,620 records, 27 hours; cleared at 22:47 on November 29, so it fills at about 01:45 on December 1); the sunflower and the bridge starting by themselves when the Pi boots.
