---
linear: SUN-4, SUN-9
---

# Badge enclosure and dock cradle

The printed parts of the D-Light light badge:
- a **body** (front plate and walls);
- a **plain lid**, a **looser plain lid** for the first test print, and a **flower lid** (sunflower-shaped back plate);
- a **dock cradle** that holds the magnetic cable on the flower pot (SUN-9, in [`dock_cradle/`](dock_cradle/)).

The badge holds the ESP32-S3 Reverse TFT Feather, the LTR390 breakout and the 350 mAh LiPo. All parts come from one parametric model, so the cradle's cable head and the badge's shroud opening line up by construction. Modelled November 16–29, 2026. **Not printed or fit-tested yet** (that is SUN-7). Plan: model final by 12-03, printed and fitted by 12-06, show 12-07.

![Worn badge, plain and flower lid](out/badge_worn.png)

Outer size of the block: **71.9 × 50.1 × 15.6 mm**, plus a 10 mm slot tab at the top. With the flower lid: about 86 mm tall (stem end to top petal) × 84 mm wide.

## Decisions this follows

| Date | Decision (Jason) |
| --- | --- |
| 11-11 | Worn on the chest of the outer coat, sensor facing out, open hole over the sensor (no cover: most plastics block UV). |
| 11-16 | Compact block, not a bar. The magnetic tip stays in the port and stands 15 mm out, so the end wall became a shroud around it. |
| 11-29 | Flower lid: the disc is sized to the block **without** the shroud (57.8 mm); the shroud shows below as the stem. |
| 11-29 | Lid held by **two snap latches and two M2 screw bosses**. |
| 11-29 | Wearing: a **slot** at the top for an ID-badge strap clip or a lanyard, plus a flat **pad for a 28 mm bar pin** (a pin leaves holes in a down jacket, so the slot is the main way). |
| 11-29 | Model the dock cradle together with the enclosure and print both in one batch. |
| 11-29 (default) | Battery bay stays sized for the 350 mAh cell, as a parameter. Two print passes. The flower lid can be dropped if time runs out, because the plain lid is a complete, wearable lid. |
| 11-29 | Screen: the firmware rotates the display 90° so text reads upright when worn (firmware work, not part of this model). |
| 11-29 | Print pass 1 = body + plain lid + **looser plain lid** + dock cradle, together. The second plain lid has a 0.25 mm lip gap instead of 0.15 mm, because the printer's tolerance is untested and there is about one print slot before 12-06. |
| 11-29 | Cradle fixing: removable first (thin double-sided tape or a dab of hot glue), no drilling, permanent glue only after the position is tried and the pot's owner agrees. Position: on the front side of the pot, not straight in front of a proximity sensor; dry-fit first. |

## Files

| File | What it is |
| --- | --- |
| `badge_enclosure.py` | Parametric source for the body and the three lids, fit check, STL export, previews. |
| `out/badge_body.stl` | Body, in print orientation (front face on the bed). |
| `out/badge_lid_plain.stl` | Plain lid, 0.15 mm lip gap, in print orientation (back face on the bed). |
| `out/badge_lid_plain_loose.stl` | The same plain lid with a 0.25 mm lip gap (`LID_LIP_CLR_LOOSE`), for the first test print. |
| `out/badge_lid_flower.stl` | Flower lid, in print orientation (back face on the bed). |
| `out/badge_preview.png` | Dimensioned views: front, USB-C end, long section, two cross-sections. |
| `out/badge_worn.png` | The badge as worn, front and back, with each lid. |
| `out/fit_report.txt` | Fit check for the body and all three lids. |
| `dock_cradle/` | Dock cradle: source, STL, preview, fit check, README. |

## Re-export

```bash
uv run --with manifold3d --with numpy --with matplotlib python badge_enclosure.py
```

Run it from this folder; it rewrites `out/` and ends the fit check with `RESULT: PASS` or `FAIL`. Run `dock_cradle/dock_cradle.py` the same way afterwards, because the cradle reads the enclosure's numbers. The model uses [manifold3d](https://github.com/elalish/manifold), installed by `uv` on the fly; OpenSCAD was not used because its Homebrew cask is disabled on current macOS.

## How it is worn, and what holds the weight

- **Orientation**: USB-C end (the stem) down, slot at the top. The screen is then portrait; the firmware rotates the display 90° (decided 11-29).
- **Slot**: 15 × 3.5 mm in a 3 mm-thick tab that sticks out 10 mm past the top end. It takes a common ID-badge strap clip or a lanyard hook. The clip hangs above the badge, so it covers nothing; the nearest front feature (the sensor hole's edge) is 9.1 mm below the top end.
- **Bar-pin pad**: the whole back is flat. The marked pad is 28 × 8 mm, centred 12 mm above the centre of mass, so the badge hangs straight on a pin. The centre of mass is about 41 mm above the USB-C end with the plain lid and 42 mm with the flower lid, at about 37 g and 40 g with 100% PLA (lighter with infill).
- **Load path**:
  - Both the slot and the pin pad are on the lid, while the boards, sensor and magnetic tip sit in the body (the battery is taped to the lid). So the lid fastening carries the body's weight.
  - **Sliding down**: the lid's lip sits inside the body walls and bears on the body's bottom end wall, so the body cannot slide down off the lid.
  - **Peeling forward**: what the fasteners must resist is the body tipping forward away from the lid, because the body's mass sits in front of the lid plane. That pulls hardest at the **top**. So the **two M2 screws are at the top end**, in bosses fused to the top wall, with 6.4 mm of thread each.
  - **Bottom**: the **two snap latches are at the bottom**, in the shroud, one on each long wall. They hold that end shut against knocks.
  - **If a latch breaks**: the two screws and the lip still hold the lid, so no reprint is needed.
  - **For the fit test**: the latches alone are enough, without screws.
- **Latches**: a hook on an 8 × 6 × 1 mm arm snaps 0.6 mm into a window through the wall. Bending strain while snapping in is 1.8%, below PLA's 2–3% yield. To release, push the hook in through the window with a paper clip.
- **Screws**: 2 × **M2 × 8 countersunk** (M2 × 10 also fits), self-tapping into a 1.6 mm pilot hole. The heads sit flush in countersinks inside the tab's width, so the back stays flat.

## The looser test lid

`out/badge_lid_plain_loose.stl` is the plain lid with `LID_LIP_CLR_LOOSE = 0.25` instead of `LID_LIP_CLR = 0.15`. Print both in pass 1 and keep whichever fits; if the loose one is the keeper, set `LID_LIP_CLR = 0.25` and re-export the flower lid before pass 2. Only the lid changes; the body is the same for both.

What changes with it:

| | 0.15 lid | 0.25 lid |
| --- | --- | --- |
| Lip and latch arms to the body wall | 0.15 mm | 0.25 mm |
| Latch hook depth into its window, lid centred | 0.6 mm | 0.6 mm (the hook is lengthened by the extra gap) |
| Latch hook depth, lid pushed fully to one side | 0.45 mm | 0.35 mm |
| Arm deflection while snapping in; bending strain | 0.75 mm; 1.8% | 0.85 mm; 2.0% (PLA yields at about 2–3%) |
| Lid play sideways and lengthwise | ±0.15 mm | ±0.25 mm; the countersunk screw heads pull it to centre at the top end |

Unchanged: the screw holes, the posts on the Feather, the battery fence, the slot and the outer shape.

What the pair does **not** test: the M2 pilot holes (1.6 mm) and the latch windows are in the body, so neither lid tells you whether they are right. A test strip of about 10 minutes would cover those too: three bosses with 1.4, 1.6 and 1.8 mm pilots, three latch windows, and lip rings at 0.10 to 0.30 mm. That would teach more than a second lid, but it is not modelled.

## Layout

- **Front, from the stem up**: the shroud (tip inside), the three buttons D0/D1/D2 as printed flexure tabs, the screen window and reset pin-hole, the sensor hole (open, 7.2 → 11.0 mm cone, nothing in its 50° cone).
- **Inside**:
  - The Feather sits display-forward on edge ledges and two pinned standoffs, pressed from behind by four lid posts.
  - The LTR390 sits beside it on four pinned standoffs.
  - The battery is behind the LTR390, taped to the lid inside a low fence. No screw or post touches it.
  - The 100 mm QT cable wraps round the Feather's long edge; its ~63 mm of slack, and the battery lead's, coil beside the shroud.
- **USB-C shroud**: the 15 mm magnetic tip sits fully inside, its face 1 mm behind the end face. The 13.1 × 8.1 mm opening now has a 0.8 mm lead-in chamfer so the dock's cable head self-centres.
- **Thickness 15.6 mm**: set by the stack behind the sensor (front 1.6, sockets 3.25, LTR board 1.6, gap 0.3, lead 1.0, battery 5.2, tape 1.0, lid 1.6).

## Battery bay

`BAT_L, BAT_W, BAT_T = 36.0, 19.6, 5.2` is the only line to change for another cell; the battery position, inner walls, LTR390 position, lid fence and outer size all follow. Measured battery life is about 5.7 h (SUN-10), so a bigger cell may come. What grows:

- **Longer than ~38 mm**: the badge gets longer by the difference. The cell lies along the side strip from the battery plug to the top wall.
- **Wider than ~19.6 mm**: the badge gets wider by the difference. The strip is as wide as the cell plus the lip.
- **Thicker**: the badge gets thicker one-for-one, because the battery stack sets the thickness.

Examples (vendor sizes, not checked here):

| Cell | Size (mm) | What changes |
| --- | --- | --- |
| Adafruit 500 mAh | 29 × 36 × 4.75 | Its 36 mm side runs along the strip; the strip widens by about 9.5 mm. |
| Adafruit 1200 mAh | 34 × 62 × 5 | About 24 mm longer and 14 mm wider; the flower disc would grow too. |

Run the script after the change; the fit check catches any clash.

## Fit check (last run: PASS)

Full table: `out/fit_report.txt` (enclosure) and `dock_cradle/out/dock_fit_report.txt` (dock).

- **Part overlaps**: no part (boards, plugs, cable route and slack zone, battery, magnetic tip) overlaps the body or either lid.
- **Gaps**: every gap that is not an intended contact is at least 0.3 mm.
- **Lid fit**: the plain and flower lids sit on the rim with 0.15 mm lip clearance, the looser plain lid with 0.25 mm. On all three the latch hooks sit in their windows without touching.
- **Screws**: each M2 screw passes its countersunk hole and is at least 1.37 mm from any part.
- **Dock mating**: the cable head enters the shroud opening with 0.36 mm to its walls, and its face meets the tip face. The badge's end face sits 0.5 mm above the cup floor. The sensor cone, screen and buttons are clear while docked.

The check is only as good as its keep-outs: parts are boxes, and cables and plugs are allowances.

## Print plan

Sliced with Bambu Studio's stock Bambu Lab X1 Carbon profile, to get times and material: 0.4 mm nozzle, 0.2 mm layers, 20% infill, PLA Basic, **no supports**. The slicer reported no warnings for any part. The MakerLab printer and its settings may differ, so treat these as rough.

| Pass | File | Orientation (as exported) | Supports | Time | PLA |
| --- | --- | --- | --- | --- | --- |
| 1 | `out/badge_body.stl` | front face on the bed | none | 21 min | 11 g |
| 1 | `out/badge_lid_plain.stl` | back face on the bed | none | 18 min | 9 g |
| 1 | `out/badge_lid_plain_loose.stl` | back face on the bed | none | 18 min | 9 g |
| 1 | `dock_cradle/out/dock_cradle.stl` | on its side | none | 45 min | 25 g |
| 2 | `out/badge_lid_flower.stl` | back face on the bed | none | 22 min | 11 g |

Pass 1 (about 1 h 45 min, one plate) checks fit, openings, latches, screws and docking, and tries both lip gaps. Pass 2 is only the flower lid, exported with the lip gap that won; if time runs out, the better plain lid from pass 1 is the wearable lid.

Hardware:
- 2 × M2 × 8 countersunk screws;
- foam tape for the battery;
- a 28 mm bar pin (optional);
- a strap clip or lanyard;
- glue for the cable head (into the cradle);
- for the cradle on the pot: masking tape plus thin double-sided film tape, or a hot-glue gun (removable fixing, see `dock_cradle/README.md`);
- 2 small zip ties.

Bridges and overhangs:
- **Body**: about 13 mm over the end opening and 7 mm over the latch windows. The 50° sensor cone overhangs on a small circle.
- **Lids**: the latch hooks overhang 0.6 mm.
- **Cradle**: the roof over the cup is about 17 mm.

## Parameters and sources

Source: **vendor** = Adafruit PCB file or 3D model, or a datasheet; **brief** = SUN-4/SUN-9 requirements; **measured** = Jason, ruler, November 16, 2026, about ±0.5 mm; **assumed** = not measured; **Jason** = his decision.

| Parameter | Value (mm unless noted) | Source |
| --- | --- | --- |
| `WALL`, `FRONT_T`, `LID_T`, `CLR` | 1.6, 1.6, 1.6, 0.3 | brief |
| Feather board, holes, components (`PCB_*`, `FEATHER_*`, `USB_*`, `BUTTONS`, `RESET_XY`) | 50.8 × 22.86 × 1.57, etc. | vendor (5691 `.brd` + 3D model) |
| `TFT_WIN` | 25.8 × 15.0 window | glass vendor; active-area position **assumed** |
| `STEMMA_PLUG_EXTRA` | 1.8 | **measured** (reading "plug + bend above the socket top" not confirmed) |
| `PH_PLUG_ROOM` | 10.0 | **measured** |
| `TIP_PROTRUSION`, `TIP_W` × `TIP_H` | 15.0; 12 × 7 | **measured** |
| `HEAD_L` × `HEAD_W` × `HEAD_H` | 20 × 12 × 7 | **measured** |
| `TIP_TOL`, `TIP_RECESS`, `OPENING_R`, `OPEN_CHAMFER` | 0.5, 1.0, 1.0, 0.8 | ruler tolerance / assumed design choices |
| LTR390 board, chip, holes (`LTR_*`) | 25.4 × 17.78 × 1.6 | vendor (4831 `.brd`, LTR-390UV datasheet) |
| `LTR_CONN_H` | 2.95 | **assumed** (JST SM04B-SRSS-TB datasheet, not checked on the board) |
| `QT_CABLE_L` | 100 | **measured** (shortest cable Jason has) |
| `QT_EDGE_WRAP`, `QT_SLACK_X1`, `LTR_QT_PLUG_L` | 2.3, 6.5, 4.0 | assumed |
| `SENSOR_UNSHADED_DEG`, `SENSOR_MIN_HOLE`, `SENSOR_ACTIVE_R` | 50°, 6.0, 0.5 | assumed / brief / assumed |
| `BAT_L` × `BAT_W` × `BAT_T` | 36 × 19.6 × 5.2 | vendor (2750); **measured** 4.0 thick, vendor kept because pouches swell |
| `BAT_LEAD_ALLOW`, `BAT_TAPE_T`, `BAT_PH_GAP`, `BAT_FENCE_*` | 1.0, 1.0, 0.5, 1.5/1.0/0.5 | assumed |
| `BOSS_R`, `SCREW_PILOT_D`, `SCREW_CLEAR_D`, `SCREW_CSK_D`, `SCREW_LEN` | 1.8, 1.6, 2.4, 4.0, 8 | assumed (M2 countersunk, self-tapping) |
| `LATCH_W`, `LATCH_L`, `LATCH_T`, `LATCH_HOOK`, `LATCH_HOOK_H`, `LATCH_SLOT`, `LATCH_WIN_CLR` | 6, 8, 1.0, 0.6, 1.2, 0.6, 0.2 | assumed |
| `TAB_L`, `TAB_W`, `TAB_T`, `TAB_R`, `SLOT_L` × `SLOT_W`, `SLOT_EDGE` | 10, 26, 3, 4, 15 × 3.5, 3 | assumed (slot size for common strap clips) |
| `BAR_PIN_L` × `BAR_PIN_H`, `PIN_ABOVE_COM` | 28 × 8, 12 | Jason (28 mm pin) / assumed |
| Flower: `PETAL_L`, `PETAL_W`, `N_PETALS`, `STEM_OPEN_DEG`; disc = block without shroud | 14, 12, 18, 70°; 57.8 | Jason (11-29) / assumed |
| Masses for the centre of mass | battery 8.2 g, tip 0.9 g; Feather 6 g, LTR390 1.2 g | vendor / **assumed** |
| `LID_LIP_CLR`, `LID_LIP_CLR_LOOSE` | 0.15, 0.25 | assumed / Jason (11-29: loose test lid) |
| Retention, flexure, lip, posts (`STANDOFF_D`, `FLEX_*`, `LID_LIP_H`, `LID_LIP_T`, ...) | see the script | assumed |

## Still resting on unmeasured values

1. STEMMA QT plug height: whether 1.8 mm is the plug + bend above the socket top (sets nothing critical now; the battery stack sets the thickness).
2. Thickness of the battery's taped lead (`BAT_LEAD_ALLOW`, 1.0).
3. Height of the LTR390's side-entry sockets (`LTR_CONN_H`, 2.95); sets how deep the sensor sits.
4. Where the TFT's active area sits in its glass (`TFT_WIN`).
5. Whether the magnetic tip is centred on the USB-C axis (the shroud opening has 0.55 mm of margin per side).
6. Board masses (Feather 6 g, LTR390 1.2 g); they only move the pin pad.
7. The strap clip or lanyard hook that will be used (slot 15 × 3.5 mm).
8. Printer tolerance: the lip (0.15 / 0.25 mm), latch hooks (0.6 mm) and screw pilot (1.6 mm) are untested on the MakerLab printer. The second lid covers only the lip.
9. For the cradle: see `dock_cradle/README.md` (pot rim and ring position, cable diameter, tape fit).

## Deviations from the briefs

- **Python + manifold3d instead of OpenSCAD or CadQuery**, for the reason under "Re-export".
- **Scope widened** (Jason, 11-16 and 11-29): the brief said "plain box, no decoration". The box stays plain; the sunflower is a separate lid that can be left out.
- **Dock cradle location**: SUN-9's brief says `badge/dock/`; it is in `enclosure/dock_cradle/` because `badge/dock/` now holds the dock bridge script (main thread, 11-29). The cradle also changed the enclosure: it added the lead-in chamfer on the shroud opening. The brief said not to edit the enclosure, but both are now modelled together, as Jason asked.
