---
linear: SUN-12
---

# Demo mode for the show

Three things a visitor can do in a minute, without waiting for a real day of sunlight.

| Action | What happens |
| --- | --- |
| Hold **D1** until the badge says `DEMO SUNNY`, then dock | The flower acts out a sunny day: "Yum, sunshine!" |
| Hold **D2** until the badge says `DEMO DARK`, then dock | The flower acts out a day without bright light: "So hungry..." |
| Hold **D1 and D2 together** until the badge says `DEMO JOY`, then dock | The flower jumps for joy. Added December 1, for showing the routine without a UV torch. **In the code and tested on a computer; not on the badge yet.** |
| Shine a UV torch on the docked badge | The flower jumps for joy. Off the dock, the torch does nothing. |

**Installed on the badge and the Pi on November 30, 2026 and partly tested there**, see [Tested on the real badge and flower](#tested-on-the-real-badge-and-flower). The buttons, a UV torch and the badge off its cable are not tested yet, see [Not verified](#not-verified).

## What is real and what is not

Say this when showing it.

- **The buttons choose the outcome**, joy included when it comes from the two buttons. No sensor is involved. The badge's screen says `DEMO` the whole time, the bridge prints `DEMO`, and the flower's log says "Generated data, not from the badge".
- **The UV torch is live.** The badge's UV sensor reads the light and the flower reacts to that reading.
- **Stored records are never changed.** A demo dock uploads nothing and leaves the upload memory alone, so the real records go up at the next dock without a demo day.

## How it works

```
badge (long press) --demo=sunny--> bridge (badge_dock.py --loop --demo) --POST /demo--> flower_demo.py --> sunflower
badge (docked)     --UV 0..n----->  bridge decides "torch"              --POST /demo--> jubilant routine
```

- **Badge.** A 2-second hold on D1 or D2 sets a demo day. It is kept in sleep memory, so a reset drops it. While it is set, the badge stays awake with `DEMO` on the screen, so the dock is noticed at once. Both buttons held together set "joy". Holding the same again cancels; another choice switches. Not docked within 10 minutes, it is dropped. From sleep the hold is nearer 3 seconds, because the badge has to start up first: hold until the screen changes.
- **Bridge.** On a dock it reads `demo=` from the badge's `STATUS` line. With a demo day it asks the wrapper for that day and sends `DEMO DONE`. Then it keeps the port open, sends `WATCH ON` every 10 seconds, and reads `UV <raw>` lines, four a second. Three readings in a row at or above `--uv-threshold` count as a torch. It reacts once per pass of the torch, at most every 10 seconds.
- **Wrapper.** [`flower_demo.py`](flower_demo.py) starts the teammates' program unchanged and adds the commands `demo sunny`, `demo dark` and `joy`, plus a small HTTP endpoint on port 8766 for the bridge (this computer only). None of their files is edited. "Sunny" is their own demo day. "Dark" is a day of office light made here, because their darkest demo day still has 12 bright minutes.

## Install (after the check-off)

Badge, mounted at `/Volumes/CIRCUITPY`, from `badge/firmware/`. `code.py` goes last, because the badge restarts when it changes:

```bash
cp dlight_demo.py check_console.py /Volumes/CIRCUITPY/ && cp code.py /Volumes/CIRCUITPY/
```

Stored records survive this; the record layout is unchanged.

Pi, into `~/dlight_badge/`: `badge_dock.py`, `demo/flower_demo.py`, `demo/start_demo.sh`, `demo/stop_flower.sh`.

## Run

Start the flower through the wrapper. It uses its own data folder, `~/dlight_badge/demo_data`:

```bash
~/dlight_badge/start_demo.sh
```

Start the bridge:

```bash
python3 ~/dlight_badge/badge_dock.py --loop --demo
```

Stop the flower afterwards:

```bash
~/dlight_badge/stop_flower.sh
```

## Set the UV threshold when the torch arrives

The default is 150 raw counts (575 counts are one UV index). It is a guess. To measure:

```bash
python3 ~/dlight_badge/badge_dock.py --loop --demo --uv-log
```

This prints the highest reading of every second. Note the reading with the torch at the distance you will use, and the reading without it under the room's lights. Pick a threshold about a third of the torch reading and well above the room reading, and pass it as `--uv-threshold N`. Nothing on the badge has to change.

Buy a 365 nm torch. From memory of the sensor's data sheet, its UV channel responds weakly at 395 nm, the wavelength of most cheap "UV" torches; this is not measured. Do not point it at eyes.

## Limits

- **A demo day replaces the flower's samples for today.** Do not run the wrapper on the folder that holds a real day. After demo days, real records from a dock are added on top of the generated day.
- **The torch can end up in a real record.** The docked badge keeps logging once a minute. If the torch is on at that moment, the record holds its UV reading.
- **`joy` does not change the day's data.** After it the flower stands tall even on a dark day, until the next reaction.
- **Without `--demo` the bridge ignores a demo day** and uploads the real records, as before. Older badge firmware works with the new bridge; it has no demo days and no UV watch.

## Tested on the real badge and flower

November 30, 2026, over SSH, badge on the Pi's USB port, real sunflower hardware. Results are read from logs and serial replies; nobody watched the screen or the flower for this.

| Test | Result |
| --- | --- |
| Install | The badge's drive was write-protected on the Pi, as on November 29; a reset from the serial console made it writable. The 497 stored records survived. The reset is on the badge's restart list (record 1234), so the bridge now leaves out the 495 earlier records unless `--include-old` is given. A dump from before the reset is kept on the Pi in `~/dlight_badge/backup-1130/`, with the old firmware files. |
| `DEMO`, `DEMO SUNNY`, `DEMO DARK`, `DEMO OFF`, bad arguments | Answered as designed, each within 0.1 s. `STATUS` shows `demo=` and `watch=`. |
| `SCREEN` with a demo day set | `OK screen shown` after 8 s, no screen error. |
| `WATCH ON` for 8 s | 31 `UV` lines (3.9 a second), all 0 under room light. `WATCH OFF` stopped them. |
| Sunny demo day set over serial, then `badge_dock.py --loop --demo` | The bridge read `demo=sunny`, uploaded nothing, wrote no upload state. The flower's log: "pretend day: sunny. Generated data, not from the badge", "Yum, sunshine! 65 min bright light", the happy line spoken. The badge then reported `demo=-`. |
| Dark demo day, same way, straight after | "So hungry... only 0 min bright light", the droopy line spoken. |
| `joy` sent to the wrapper directly, `--joy-tempo 0.7` | "SUNSHINE!!" and its line in the log, no error. The bridge's UV path was not what triggered it. |
| `stop_flower.sh` | "flower stopped (clean quit)". |
| **Real long press** on D1 by Jason with the badge off the Pi, then docked while `--loop --demo` was waiting (16:52) | The bridge got its answer in the same second it opened the port: `demo=sunny`, no restart added to the list. Nothing uploaded. The flower's log: "pretend day: sunny", "Yum, sunshine!", the happy line spoken. |
| **Real long press on D2**, badge taken off and docked again, one minute after the sunny dock (16:53) and once more the next morning (December 1, 08:20) | Both times the bridge logged "badge removed", then read `demo=dark` in the second it opened the port and uploaded nothing. The flower's log: "pretend day: dark", "So hungry...". Sunny then dark on the same flower works. |
| Left running overnight, about 15 hours | The wrapper and the bridge were still running and reacted to the morning dock. The badge kept logging on the cable (1,438 records by 08:20). |

One thing seen: 36 seconds after the bridge was stopped, `STATUS` still said `watch=1`. The badge had not left its docked loop when the port was closed. It fits the November 29 finding, and item 3 below.

## Not verified

Checked on a computer: the real firmware on fake hardware (25 checks), the bridge's trigger and the wrapper (11 checks), and one end-to-end run with a simulated badge on a pseudo-terminal, the real bridge and the sunflower in its no-hardware mode. See [`../../firmware/sim/`](../../firmware/sim/) and [`../test_demo.py`](../test_demo.py).

Not checked anywhere yet:

1. The long press worked on D1 and D2; not tried yet: the two-button press for joy (the firmware on the badge is the November 30 one, without it), cancelling, switching, the 10-minute limit, and how long the hold feels. Also the `DEMO` screens fitting the 135-pixel width (nobody looked), and the 10-minute limit.
2. Whether the badge notices the dock at once while it is awake on battery: it did, three times (table above).
3. Whether the badge notices being pulled off the cable while the bridge holds the port open, which is new with `--demo`. If it does not, it stays awake on battery. The November 29 finding in the firmware README (the badge kept its simulated sleep after the cable was gone) makes this worth checking first.
4. The UV watch on the real sensor, and any torch. The threshold is a guess.
5. How the jubilant routine looks on the real servos; it ran once at tempo 0.7 with nobody watching. Its commanded speeds stay within the teammates' own gestures, but it is about 6 seconds of fast moves: run it first with a hand near the flower. `--joy-tempo 0.7` slows it down.
6. Battery use while a demo day is set (screen on, no sleep, up to 10 minutes).
