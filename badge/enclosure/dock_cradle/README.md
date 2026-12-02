---
linear: SUN-9
---

# Dock cradle

A small printed piece that sits on the rim of the flower's pot and holds the magnetic USB-C cable's head. The badge drops in stem (USB-C end) first. Gravity seats it on the cable head; the magnet only aligns and connects. Modelled together with the badge enclosure (`../badge_enclosure.py`), so the cable head and the badge's shroud opening line up in the model. **Not printed or tested yet** (SUN-7).

![Badge docked on the pot rim](out/dock_preview.png)

## How it works

- **Mounting**:
  - A 3 mm **saddle** sits on the pot rim's top. The rim top is not flat: in the pot's CAD it slopes from z 71.4 at its inner edge (r 70) down to z 70.0 at its outer edge (r 80). The saddle's underside follows that slope with a constant 0.3 mm gap. It stops at r 70.3 mm, so it never reaches inside the rim, where the separate pot ring and the flower's stem are.
  - A 3 mm **skirt** runs 26 mm down the outside of the pot, also 0.3 mm off the wall.
  - **Fixing (Jason 11-29)**: removable at first, no drilling. The pot belongs to a teammate. Permanent glue only after the position has been tried and the teammate agrees. The 0.3 mm gap (`FIX_GAP`) is sized for:
    - **tape**: one layer of masking (painter's) tape on the pot, about 0.1 mm, so nothing sticks to the pot's own surface, plus thin double-sided film tape, about 0.15 mm, on the saddle underside and the inner face of the skirt;
    - or **a few dabs of hot glue** on the masking tape. Hot glue fills any gap and peels off the tape.
    - Foam mounting tape (about 1 mm) does **not** fit the 0.3 mm gap. To use it, raise `FIX_GAP` to 1.0 and re-export.
  - **Load path**: the badge hangs outside the rim, so the cradle tends to tip outward. The saddle's inner edge then lifts and the bottom of the skirt presses on the pot wall. The tape on the saddle takes that lift as peel; the skirt only bears. The badge and cradle together are about 65 g.
  - The model's optional M3 holes are switched off (`MOUNT_HOLES = False`), because drilling the pot is ruled out.
- **Badge pose**:
  - The badge leans **10°** back toward the pot, front facing out and slightly up.
  - Its end face is 30 mm below the rim top.
  - The cup is set out far enough that even the flower lid's top petal stays 1 mm outside the rim's outer edge, clear of the flower head. The badge top is about 55 mm above the rim.
- **Cup**:
  - It holds the bottom 12 mm of the badge (the shroud only), with 0.4 mm play per side and a 3 mm 45° lead-in at the top.
  - The front lip is only 6 mm high. The lowest front feature (the button tabs) starts 16.4 mm up, so the screen, buttons, reset hole and sensor stay uncovered. The sensor's 50° cone touches nothing while docked.
- **Cable head (20 × 12 × 7 mm)**:
  - It is glued into a pocket in the cup floor (0.2 mm play), and bottoms out on a seat, which fixes its height.
  - Its face stands **0.5 mm** higher than flush, so the badge rests on the magnet: if the head ends up 0.5 mm low, the badge sits on the cup floor and the faces still touch.
  - It enters the badge's 13.1 × 8.1 mm shroud opening 1 mm deep, with 0.36 mm to the opening walls.
  - The cup play plus the pocket play (0.6 mm worst case) is covered by the 0.55 mm margin per side plus the opening's 0.8 mm lead-in chamfer.
- **Cable**:
  - It leaves the bottom of the pocket through a slot open to the front, so the cable can be slid in sideways (its far plug will not pass through a hole).
  - **Strain relief**: a zip tie through the two slots in the lug below the pocket, round the cable.
  - Route the cable from there over the rim into the pot.
- **Lift-off**: one hand pulls the badge straight up; nothing is above it.

## Fitting it

1. Glue the cable head into its pocket. Push it down onto the seat and keep the cable in the slot. Zip-tie the cable to the lug. This glue is in the cradle only, not on the pot.
2. **Choose the position**:
   - On the **front side** of the pot, so the badge can be seen, but **not straight in front of a proximity sensor**.
   - The flower turns its head toward people it detects. A badge parked in a sensor's view may read as a person who never leaves.
   - Also keep it away from the speaker, and where the cable reaches the Pi.
3. **Dry-fit** on the pot without tape:
   - Check the saddle sits on the rim along its whole width, and that the badge docks and lifts off.
   - Run the flower for a few minutes with the badge docked and check it does not keep turning toward the badge.
4. Fix it removably: masking tape on the pot first, then thin double-sided tape or hot-glue dabs on top.
5. Check the Pi sees the badge over the cable (SUN-2/SUN-3 test).
6. Permanent glue only later, if the position works and the teammate agrees.

## Parameters and sources

**POT-CAD** = read from the teammate's pot STL `3D_printings/plant_pot_body.stl` (sunflower repo, read-only), not measured on the printed pot. **measured** = Jason, ruler, ±0.5 mm.

| Parameter | Value (mm) | Source |
| --- | --- | --- |
| `POT_TOP_Z`, `RIM_Z_OUT` | 71.4 at the rim's inner edge, 70.0 at its outer edge (floor underside to rim top; the top slopes 1.4 mm over its 10 mm width) | POT-CAD (sectioned 11-29) |
| `RIM_R_OUT`, `RIM_R_IN` | 80.0, 70.0 | POT-CAD; outer diameter about 160 **measured** (Jason, ruler, 11-29) |
| `POT_R_AT`, `POT_R_LOW` | r 75.4 at Z 38; r 71.7 / 60.9 at Z 9.5 (wall tapers inward going down) | POT-CAD |
| `FIX_GAP` (= `POT_CLR`) | 0.3 | assumed (masking tape + thin double-sided tape) |
| `MOUNT_HOLES` | off | Jason (11-29: no drilling) |
| `SADDLE_T`, `SKIRT_T`, `SKIRT_DEPTH` | 3, 3, 26 | assumed |
| `MOUNT_SCREW_D`, `MOUNT_SCREW_CSK` | 3.4, 6.4 (optional M3, only if `MOUNT_HOLES`) | assumed |
| `TILT_DEG` | 10° | Jason (11-16: "slightly tilted"); value assumed |
| `BADGE_BOTTOM_BELOW_RIM`, `TOP_CLR` | 30, 1.0 | assumed |
| `CUP_CLR`, `CUP_WALL`, `CUP_H`, `FRONT_LIP_H`, `FLOOR_T`, `LEAD_IN` | 0.4, 2, 12, 6, 2, 3 | assumed |
| Cable head 20 × 12 × 7 (`HEAD_*` in the enclosure) | | **measured** |
| `HEAD_PRELOAD` | 0.5 (= ruler tolerance) | assumed |
| `HEAD_POCKET_CLR`, `BOOT_WALL` | 0.2, 2 | assumed |
| `CABLE_D` | 4.0 | **assumed, measure** |
| `TIE_SLOT`, `LUG_L` | 4 × 2, 12 | assumed |

## Not verified / still to measure

1. **Pot rim on the printed pot**: the outer diameter is about 160 mm by ruler (Jason, 11-29), matching the CAD. Not measured: the rim face width (CAD 10 mm) and its slope (CAD 1.4 mm down toward the outside). The pot's decorative bumps lower down were kept clear in CAD only.
2. **Where the pot ring sits: settled by a photo (Jason, 11-29).** The ring is the base under the pot; the Pi sits inside it. The two steps Jason saw are the pot on top and the ring below. Nothing stands on the pot rim, so the saddle has the rim to itself. Servo and sensor wires hang over the rim at the back left in the photo; the cradle cannot sit on that stretch.
3. **Cable diameter** (`CABLE_D`, 4 mm assumed). It sets the slot and the zip-tie slots.
4. **Whether the magnet alone lifts the badge.** The design does not need it to; gravity seats the badge.
5. **Where on the rim to mount it**: front side, as first planned. Keep it out of the proximity sensors' view (they point at -60°, 0° and +60°), off the stretch where wires cross the rim, and within the cable's reach of the Pi's USB ports (front right of the base in the photo). The dry-fit decides.
6. **Whether the flower head clears the docked badge: expected to clear with the present stem; estimated from one photo, not measured.** How the flower moves (Jason, 11-29): the lower servo turns the whole stem left and right, 60° each way. The upper servo spins the flower disc in its own plane. The disc stays upright and does not tip toward the rim, so only the turning matters. The disc hangs in front of the stem, inside the rim's circle. It reaches past the rim only at its left and right ends, and there its edge is high. From the photo: disc about 195 mm across, lowest petal about 70 mm above the rim, disc plane about 40 mm in front of the stem. With those numbers the disc's edge passes about 100 mm above the rim where the badge stands, and the badge top is 55 mm above the rim: about 45 mm to spare. The photo numbers could each be off by 15 mm. **Corrected November 30:** the 195 mm was about 30% too large. Jason measured the head at about 135 mm across (ruler). That matches the CAD of the printed mock-up head: 134 mm across the front ring of petals, 148 mm across the longer back ring. So the other numbers scaled from the same photo are not reliable either. A smaller disc reaches less far over the rim, which helps, but these numbers no longer establish the clearance. The dry-fit decides. **A shorter stem removes the margin.** The teammates' notes plan one with the lowest petal about 12 mm above the rim. The same sum then gives the disc's edge about 45 to 65 mm above the rim against a 55 mm badge, anywhere from the front round to about 125° each side. If that stem is built, the cradle has to move behind the stem or hold the badge lower. Dry-fit before fixing: hold the badge at the chosen spot and turn the flower fully left and right.
7. Printing on its side: no supports per the slicer; the roof over the cup bridges about 17 mm.
8. **Whether the tape holds.** Thin tape on a 10 mm-wide saddle against a peel load is not tested. If it lets go, hot-glue dabs on masking tape are the fallback.
