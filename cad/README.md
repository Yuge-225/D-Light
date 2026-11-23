# D-Light 3D printed parts

## Real parts (v1/v2): `cad/v1.py` (build123d)

Writes `stl/<part>.stl` (print) and `step/<part>.step` (open and edit in Fusion as a solid).

```bash
python3.11 -m venv cad/.venv-step && cad/.venv-step/bin/pip install build123d   # once
cad/.venv-step/bin/python cad/v1.py                    # all parts
cad/.venv-step/bin/python cad/v1.py base_v2 stem_v2    # some parts
```

| Part | What |
|---|---|
| `head_v1` | flower face: OLED window + pocket (Qwiic room), horizontal slot for the double-arm horn |
| `head_fit_test` | centre of the face only, to check OLED and horn fit fast |
| `stem_v1` | 23 cm stem, square foot glued to the bottom horn (wobbles; replaced by v2) |
| `base_v2` | bottom-servo mount: lips lock onto the pot floor, 2 zip ties, collar round the servo |
| `stem_v2` | 13 cm stem, round foot that turns inside the `base_v2` collar |

Pictures: `preview/v2_exploded.png` (re-render with `render_v2_exploded.py`), `v2_section.png`.

## Mock-up and calibration prints (Blender)

Everything is generated from code with Blender (already installed, nothing else
needed). Dimensions live in `params.py`; change a number and rebuild.

```bash
cd ~/Desktop/IDD_Final_Project
/Applications/Blender.app/Contents/MacOS/Blender -b --factory-startup --python cad/build.py -- tests
```

STL files land in `cad/stl/`, a preview picture in `cad/preview/`.

## Design rules

* No screws. Parts slide, press or twist together; double-sided tape as backup.
* Every fit uses `FIT` (slides by hand) or `PRESS` (stays put) from `params.py`,
  so one calibration print adapts all parts to our printer.
* Crush ribs (thin ribs that get squashed) where a part must hold firmly.
* Small parts first, test, then the big ones.

## Step 1: calibration prints (print these first, about 30 min total)

Bambu X1C, PLA, 0.2 mm layers, 15% infill, no supports. Print flat as exported.

| File | What it tests |
|---|---|
| `coupon_plate.stl` | 5 round holes and 5 board slots with clearance 0.1 to 0.5 mm, plus one crush-rib hole |
| `coupon_peg.stl` | 8.00 mm peg + a 1.6 mm "fake circuit board" tab |
| `servo_pocket_test.stl` | Two MG90S pockets, clearance 0.2 mm (1 dot) and 0.4 mm (2 dots) |

How to read the plate: the raised dots next to each hole count the clearance
(1 dot = 0.1 mm ... 5 dots = 0.5 mm). The hole marked with a bar has crush ribs.

What to write down:

1. **Peg in round holes**: the smallest dot count where the peg slides in and out
   by hand without wobbling → `FIT`. The smallest where it goes in only with a firm
   push and stays → `PRESS`.
2. **Peg in the crush-rib hole**: does it push in and hold firmly? (yes / too tight / loose)
3. **Board slots**: try a real VCNL4040 or mux board edge (or the fake tab). Smallest
   slot that the board slides into.
4. **Servo pockets**: does an MG90S drop into the 1-dot / 2-dot pocket, with its
   mounting tabs resting on top? Too tight, just right, or loose?

Send these four answers back and the numbers go into `params.py` for every other part.
