# 3D-printed arm leaves

Same size and horn pocket as the laser-cut leaves (`make_leaves.py`, copied unchanged from
the teammates' Interactive-Lab-Hub repo, `Final Project/D-Light/leaves/`), made to print
and to be light. `leaf_print.py` builds them with build123d from that same outline.

| Version | File | Mass (PLA) |
|---|---|---|
| laser, 3 mm plywood | (their `leaves_cut.svg`) | about 4.7 g |
| laser, 3 mm acrylic | (their `leaves_cut.svg`) | about 8.6 g |
| **printed, solid blade** | `cad/stl/leaf_left.stl`, `leaf_right.stl` | **3.3 g** |
| **printed, skeleton** | `cad/stl/leaf_left_skeleton.stl`, `leaf_right_skeleton.stl` | **2.7 g** |

Masses are the solid volume times 1.24 g/cm3. The parts are so thin that the slicer
prints them solid, so the real weight should be close.

| Solid | Skeleton |
|---|---|
| ![solid](leaf_solid.png) | ![skeleton](leaf_skeleton.png) |

Each picture shows the back (left) and the front with the veins (right).

## Shape

- 90 mm from the servo shaft to the tip, 44 mm wide, same teeth and upward curl.
- Blade 0.6 mm (3 layers at 0.2 mm). Veins and a 1.2 mm rim stand 1.0 mm higher and
  keep it stiff; in the 3D version every vein runs into the rim.
- Stalk 2.4 mm thick (covers the 2 mm horn), then a ramp down into the midrib.
- The horn pocket is the laser version's, with 0.15 mm clearance per side (printed holes
  come out a little small). The horn's arm turns the leaf by its shape; a few dots of glue
  only stop it sliding off.
- Left and right are mirror images, so both show their veins in front.

## Printing

Flat on the bed, plain side down, veins up. PLA or PETG, 0.2 mm layers, 2 walls. No
supports. Print one first and try it on the horn: if it is tight, re-run with
`--clr 0.2`; if it wobbles, `--clr 0.1`.

```bash
cad/.venv-step/bin/python cad/leaves/leaf_print.py              # solid
cad/.venv-step/bin/python cad/leaves/leaf_print.py --windows    # skeleton
cad/.venv-step/bin/python cad/leaves/leaf_print.py --skin 0.8   # thicker blade
```

The horn sizes at the top of `make_leaves.py` are still the teammates' assumed ones;
measure the real single-arm horn and change them there if the fit is off.
