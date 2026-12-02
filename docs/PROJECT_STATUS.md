# D-Light: project status

*Last updated 2026-11-23. Sunflower part (servos, motion, mechanics, integration).*

## What it is

D-Light is a two-part system that helps a person get enough daylight in winter:

* **The badge** (built by teammates, code in `badge/`) is worn during the day and measures light
  (lux) and UV once a minute.
* **The sunflower** (this repo) sits on the desk. It receives the badge's data,
  works out how much bright light and vitamin-D-making UV the person got, and
  shows it with its body: a happy, lifted head on good days, a drooping, sad
  head on dark days. It talks (speaker), shows a face (OLED), turns to look at
  the person (3 proximity sensors), and has a knob to scroll back through the
  week.

## Why

In New York winters most people spend the day indoors. Too little bright light
affects mood and sleep, and winter UV is usually too weak to make vitamin D.
Numbers in an app are easy to ignore; a little plant on the desk that visibly
wilts is not. The flower turns the data into something you notice and care
about, and gives one simple suggestion (go outside at lunch, sunscreen,
or "ask a doctor to check vitamin D" after a low week). It estimates and
suggests only; it does not diagnose.

## How a day works

| Time | What the flower does |
|---|---|
| Morning | Greets you, reads the weather forecast (Open-Meteo, NYC), suggests the best time to go out |
| Day | Looks at you when you come near (head pans toward the sensor that sees you) |
| Badge sync | Badge POSTs the day's samples to `:8765/api/sync`; the flower updates its mood |
| Evening / night | Summary of the day, droops and goes to sleep |
| Any time | Turn the knob to scroll through the week (OLED bars), press to hear about that day |

Scoring (`sunflower/logic/exposure.py`): bright minutes (lux ≥ 1000, target
30 min) and an estimated UV dose → vitamin D (target 600 IU). Score = 0.7·light
+ 0.3·vitamin D. Head height follows the score.

## Hardware

| Part | Connection | Code |
|---|---|---|
| Raspberry Pi 5 (official 27 W supply into the **Pi's own USB-C**) | | |
| Adafruit Servo pHAT (PCA9685, 0x40) | on the Pi header; servo power from its USB-C | `sunflower/hw/servos.py` |
| 2× MG90S servo: pan (bottom) + lift (top) | pHAT ch 0 = pan, ch 1 = lift | `servos.py`, `motions.py` |
| SparkFun Qwiic mux TCA9548A (0x70) | pHAT Qwiic → mux **Main** | |
| 3× VCNL4040 proximity (0x60) | mux ch **3** = left, **6** = center, **7** = right | `hw/proximity.py`, `tracker.py` |
| OLED 128×32 SSD1306 (0x3C) | mux ch **1** | `hw/face.py` |
| Adafruit I2C rotary encoder 4991 (seesaw, 0x36) | mux ch **5** | `hw/knob.py` |
| USB speaker (UACDemoV1.0) | any USB port; Piper voice, volume 80 % | `hw/voice.py` |
| Mini PiTFT 240×135 | not attached (header is taken by the pHAT) | `hw/screen.py` |

All channels and addresses live in `sunflower/config.py`.

Wiring lessons:

* Powering the whole Pi through the pHAT froze it when both servos moved: the Pi
  gets its own supply.
* Only the pHAT goes on the mux Main port. The OLED on Main added pull-ups that
  broke the VCNL4040 reads.
* The top servo's lead (~25 cm) is too short to reach the pHAT through the stem:
  use a 30 cm servo extension cable (or 3 male–female jumpers, colour to colour).

## Code

```
sunflower/
  app.py           main loop: modes (morning / idle / review / night), commands, tracking
  config.py        every pin, channel, angle and threshold
  motions.py       expressive moves (nod, droop, happy bounce)
  tracker.py       3 proximity readings -> head pan angle (smoothed, deadband)
  sync_server.py   HTTP endpoint the badge posts to
  simdata.py       fake days (winter, cloudy, sunny, ...) until the badge is ready
  logic/           exposure scoring, advice text, weather forecast, day store
  hw/              servos, proximity, face (OLED), knob, voice, screen (PiTFT)
tools/             one hardware test per part + calibrate_servos.py + self_test.py
tests/             pytest, no hardware needed
cad/               3D printed parts generated from code (see cad/README.md)
3D_printings/      teammates' / downloaded STLs and sliced plates
docs/              badge API, faces, wiring photos, this file
```

Run on a laptop: `python3 -m sunflower.app --sim`. Run on the Pi:
`.venv/bin/python -m sunflower.app --no-tft --data ~/dlight_demo --demo-week`.

## Testing done

| Date | Test | Result |
|---|---|---|
| ongoing | `pytest tests` (scoring, advice, tracker, store, review logic, promise, replay, app API) | 25 / 25 pass |
| 2026-11-18 | Bring-up of each part with its `tools/*_test.py` | all parts work; fixed Pi power (own supply) and OLED-on-Main bus problem; tuned VCNL4040 threshold (15 counts, sensitive mode) |
| 2026-11-19 | Integration run 1: reboot, power (`throttled=0x0`), I2C scan of every mux channel, speaker, full app with demo week | all devices found, morning greeting spoken and shown |
| 2026-11-21 | Rewired the mux (left 3, center 6, right 7, OLED 2, knob 5); I2C scan + `knob_test`, `prox_test`, `oled_test` | all found; knob turns both ways and presses; each sensor rises from ~1 to 20–190 with a hand in front; all 7 faces drawn |
| 2026-11-21 | Integration run 2: guided `tools/self_test.py` (the flower talks you through 8 steps, no laptop) | speaker, left / center / right sensor, hand tracking, lift/droop **pass**. OLED and knob were marked fail only because the first version of the script ignored presses/turns made while the flower was talking; fixed, re-run stopped early by us as the parts had already passed on their own |
| 2026-12-01 | Boot service (`deploy/`), reboot test; OLED not found on any channel, even with a known-good cable: replaced the OLED, now on mux ch 1 | app starts by itself after reboot; all devices found after the swap |
| 2026-12-01 | Real badge through the boot-time bridge (493 records, 45 min bright light); new day flow (promise, replay, laptop app) in sim + on the Pi API; 25/25 tests, badge team's 12 + 25 pass | flower reacted to real data; demo long press needs a charged badge; bridge now waits for the flower at boot |

Notes from testing:

* The right sensor (ch 7) also reads 20–30 when the hand is in front of the
  left or center sensor. Tracking still works; check its angle / reflections
  once it is mounted in the pot.

## Mechanical status

| Part | Status |
|---|---|
| Pot body + ring (teammate's design, split into 2 prints) | printed |
| Bottom servo mount `MG90_base_fit_v2` (yellow) | printed, **loose**: just sits on the pot floor |
| Stem v1 (23 cm, square foot glued to horn) | printed; **wobbles**: all side load on the servo shaft |
| Flower face `head_v1` (OLED window, horn slot) | designed, sliced for PLA on the X1C |
| **base_v2** (new bottom mount) | designed, not printed. Lips lock it onto the pot floor's centre plate, 2 zip ties hold it down (no drilling), a collar surrounds the servo |
| **stem_v2** (13 cm, round foot Ø52 that turns inside the collar) | designed, not printed. Collar takes the side load, the servo only turns. Bottom horn is **screwed** to the foot (2 counterbored slots over the horn arms, 4–6 mm screws), not glued (hot glue let go). Lowest petal ~12 mm above the pot rim. Print in green |

Pictures: `cad/preview/v2_exploded.png`, `stem_v2_foot.png`, `v2_section.png`, `base_v2.png`.

## Next steps

1. Measure: yellow mount plate top → top of the servo horn arm. Put it in
   `HORN_TOP_ABOVE_PLATE` (`cad/v1.py`, now an estimate of 35 mm), rebuild, then
   print `base_v2` (supports on build plate only, for the 2.5 mm lips) and `stem_v2`.
2. Assemble: centre both servos (`tools/servo_test.py --center`), screw the horn
   onto the bottom servo, then glue the stem foot to it.
3. Extension lead for the top servo; route it down the back of the stem with a
   slack loop at the bottom for the pan movement.
4. Re-run `tools/self_test.py` on the assembled flower.
5. Badge: merged (`badge/`), bridge runs at boot. Still to try on the hardware: a long press + dock with the boot services, the two-button `joy` (not flashed yet), a UV torch (threshold is a guess). See `badge/dock/demo/DEMO.md`.
6. Calibration print results (FIT / PRESS) into `cad/params.py`.
