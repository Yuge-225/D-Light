# Badge firmware

CircuitPython 10.3.x on the Adafruit ESP32-S3 Reverse TFT Feather.

| File | On the board as | What it is |
| --- | --- | --- |
| [`code.py`](code.py) | `code.py` | Logging firmware: wakes every 60 s, reads light and UV, stores one record, deep sleeps. D1/D2 show a status screen for 8 seconds. |
| [`boot.py`](boot.py) | `boot.py` | Turns the backlight off early, so the screen does not flash on every wake. |
| [`dlight_log.py`](dlight_log.py) | `dlight_log.py` | The record store in `microcontroller.nvm`. Layout in [`RECORD_LAYOUT.md`](RECORD_LAYOUT.md). |
| [`check_console.py`](check_console.py) | `check_console.py` | Temporary USB serial commands `STATUS`, `DUMP`, `CLEAR YES`, `SCREEN`, and the demo commands below. To be replaced by the docking protocol (SUN-6). |
| [`dlight_demo.py`](dlight_demo.py) | `dlight_demo.py` | Demo mode for the show (SUN-12): long-press logic and its constants. |
| [`sim/`](sim/) | not installed | Fake hardware and checks, to run this firmware on a computer. |
| [`bringup_test.py`](bringup_test.py) | not installed | The November 16 bring-up test. |

Libraries in `CIRCUITPY/lib`: `adafruit_ltr390`, `adafruit_max1704x`, `adafruit_bus_device`, `adafruit_register`, `adafruit_display_text` (with `adafruit_bitmap_font`, `adafruit_ticks`, which circup adds).

## Install

With the board mounted at `/Volumes/CIRCUITPY`, from this folder:

```bash
uvx circup --path /Volumes/CIRCUITPY install adafruit_ltr390 adafruit_max1704x adafruit_display_text
```

```bash
cp boot.py dlight_log.py dlight_demo.py check_console.py /Volumes/CIRCUITPY/ && cp code.py /Volumes/CIRCUITPY/
```

`code.py` goes last: the badge restarts when it changes, and by then the other files must be there.

`boot.py` takes effect at the next Reset or wake from deep sleep.

## Checking the records

Open the serial port in any terminal (for example `screen /dev/cu.usbmodem* 115200`). While a terminal is open the badge stays awake, keeps sampling every 60 s and answers `STATUS`, `DUMP` and `CLEAR YES`. It can take up to a minute after opening the port before it answers, because the badge only notices the terminal when it next wakes. Do not press Ctrl-C: that stops the firmware and drops into the REPL (Ctrl-D restarts it).

While USB is connected CircuitPython only pretends to deep sleep, and the screen does not flash. Power use and real sleep behaviour can only be seen on battery with the cable off.

## Status screen

The screen is off while the badge logs. Pressing D1 or D2 lights it for 8 seconds; no sample is taken for a press. It is drawn in portrait, for a badge worn with the USB-C end down (`WORN_ROTATION` in `code.py`). From the top:

| Line | Meaning |
| --- | --- |
| `bright` and a large `N min` | Stored records at 1,000 lux or more, counted since the last clear. The sunflower uses the same level and wants 30 such minutes in a day. |
| `N lux`, `UVI x.xx` | The newest record. |
| `rec N` | Records stored (`rec FULL` at 1,620). |
| `98% 4.17V` | Battery. |

`SCREEN` on the serial console lights the screen the same way, to check it without pressing a button. An error while drawing is caught and printed; it does not stop the logging.

Changed on November 29, 2026 and copied to the badge through the sunflower's Raspberry Pi. Checked on the badge: `SCREEN` answered `OK screen shown`, and records kept arriving once a minute afterwards. Jiesen pressed D1 with the USB-C end down and reports the text is upright. Not checked yet: whether every line fits the 135-pixel width, and the screen on battery.

## Demo mode (SUN-12)

**Written November 30, 2026 and run on fake hardware only. Not yet on the badge.** The steps for the show and the list of what is not verified are in [`../dock/demo/DEMO.md`](../dock/demo/DEMO.md).

- **Long press.** Holding D1 for 2 seconds asks for a "sunny" day, D2 for a "dark" one, and both together for "joy", the flower's jubilant routine (added December 1; the copy on the badge is still the November 30 one). Holding the same again cancels; another choice switches. A short press still shows the status screen. From sleep the hold is nearer 3 seconds: the press is counted from 0.5 seconds before the program starts (`WAKE_CREDIT_S`), and start-up takes about a second.
- **While a demo day is set** the screen shows `DEMO SUNNY` or `DEMO DARK` and the badge does not sleep, so the dock is noticed at once. Logging goes on once a minute. Not docked within 10 minutes, the day is dropped. It is kept in sleep memory, so a reset drops it too.
- **Records are not touched.** The badge only carries the wish; the bridge reads it from `STATUS` (`demo=sunny`) and tells the sunflower.

| Command | Answer |
| --- | --- |
| `DEMO` | `OK demo=sunny`, `OK demo=dark`, `OK demo=joy` or `OK demo=-` |
| `DEMO SUNNY`, `DEMO DARK`, `DEMO JOY`, `DEMO OFF` | Sets it without the buttons. |
| `DEMO DONE` | The bridge has passed the day on; clears it. |
| `WATCH ON` | Prints `UV <raw>` about four times a second, for a UV torch on the docked badge. Stops 30 seconds after the last `WATCH ON`. |
| `WATCH OFF` | Stops it. |

A long press while a terminal is open also prints `EVT demo=sunny` (or `dark`, or `-`).

### Checks on a computer

```bash
cd sim && python3 test_firmware.py
```

[`sim/fake_badge.py`](sim/fake_badge.py) stands in for the CircuitPython modules and runs the real `code.py` in virtual time. The 25 checks cover logging as before, short and long presses from real and simulated sleep, the 10-minute limit, the serial commands and the UV watch. They show the logic holds together. They do not show how the real board behaves.

## Two things found on November 29, 2026

- **The badge does not notice that the USB cable was pulled.** It had been running for 5 hours 50 minutes without a restart, across a cable swap between two computers and 4.5 minutes off the cable. A real deep sleep restarts CircuitPython, so in those minutes on battery it never really slept. This is the likely cause of the 5.7-hour battery life (SUN-10): once the badge has been on USB, it keeps the simulated sleep after the cable is gone. Not yet tested: whether pressing Reset after unplugging gives real deep sleep.
- **The `CIRCUITPY` drive was read-only on the second computer.** Moved from the Mac to the Pi without a restart, the badge reported its drive as write-protected. After `microcontroller.reset()` it was writable.

