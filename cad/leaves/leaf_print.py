"""3D-printed arm leaves: the same outline and horn pocket as the laser-cut ones
(make_leaves.py, from the teammates' Interactive-Lab-Hub repo, copied here unchanged),
but much lighter: a thin blade held stiff by raised veins and a rim.

    cad/.venv-step/bin/python cad/leaves/leaf_print.py               # defaults below
    cad/.venv-step/bin/python cad/leaves/leaf_print.py --skin 0.6    # thinner blade
    cad/.venv-step/bin/python cad/leaves/leaf_print.py --clr 0.15    # looser horn pocket

Writes cad/stl/leaf_left.stl, leaf_right.stl (--windows: *_skeleton.stl; --step: also
cad/step/*.step, about 10 MB each) and prints the leaf's mass.

Shape (right leaf, seen from the front: shaft at the origin, tip at +x, curling up +y):
  stalk   STALK_T thick round the horn pocket (the horn's arm turns the leaf by its
          shape, as in the laser-cut version), then it ramps down into the midrib
  blade   SKIN thick, flat on the bed
  veins   the scored lines of the laser version, raised RIB_H above the blade
  rim     RIM_W wide round the blade edge, RIB_H high: stops the thin edge from waving
  --windows  a skeleton leaf: the blade is cut open between the veins (lightest)
Print flat, the plain side on the bed (veins up = they face out on the flower). The two
leaves are mirror images, so both show their veins in front. PLA or PETG, 0.2 mm
layers, 2 walls; the thin parts print solid anyway.
"""

import argparse
import math
import sys
from pathlib import Path

from build123d import (Align, Box, Plane, Polyline, Pos, export_step, export_stl, extrude,
                       make_face, mirror, offset)

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import make_leaves as L  # noqa: E402

OUT = HERE.parent / "stl"
STEP = HERE.parent / "step"

SKIN = 0.6        # blade thickness, mm (3 layers at 0.2)
RIB_H = 1.0       # veins and rim stand this much above the blade
MID_W = 2.4       # midrib width
VEIN_W = 1.2      # side vein width
RIM_W = 1.2       # rim width
STALK_T = 2.4     # stalk thickness round the horn pocket: covers the 2 mm horn (laser version: 3)
WINDOW_EDGE = 1.0  # --windows: blade left round each vein and the rim, mm
DENSITY = {"PLA": 1.24, "PETG": 1.27}


def flip(pts):
    """SVG (y down, the tip curls to -y) -> CAD (y up)."""
    return [(x, -y) for x, y in pts]


def strip(pts, width):
    """A polyline thickened to `width` (constant), as a closed outline."""
    left, right = [], []
    for i, (x, y) in enumerate(pts):
        a = pts[max(0, i - 1)]
        b = pts[min(len(pts) - 1, i + 1)]
        dx, dy = b[0] - a[0], b[1] - a[1]
        n = math.hypot(dx, dy) or 1.0
        nx, ny = -dy / n * width / 2, dx / n * width / 2
        left.append((x + nx, y + ny))
        right.append((x - nx, y - ny))
    return left + right[::-1]


def veins():
    """make_leaves.veins(), but every vein runs into the rim and the midrib to the tip, so
    the rim is held all round (the laser score lines stop short of the edge)."""
    lines = []
    x0, x1 = L.ROOT_LEN + 2, L.LENGTH - 2
    lines.append([(x, L.centre(x)) for x in [x0 + (x1 - x0) * i / 60 for i in range(61)]])
    for k, xs in enumerate((0.14, 0.30, 0.46, 0.62)):
        xb = L.ROOT_LEN + (L.LENGTH - L.ROOT_LEN) * xs
        for side in (+1, -1):
            pts = []
            for i in range(25):
                t = i / 24
                x = xb + t * 13 * (1 - 0.12 * k)
                reach = (L.half_width(x) - RIM_W / 2) * t ** 0.85
                a = L.centre_angle(x)
                nx, ny = -math.sin(a), math.cos(a)
                pts.append((x + side * reach * nx, L.centre(x) + side * reach * ny))
            lines.append(pts)
    return lines


def face(pts):
    return make_face(Polyline(*pts, close=True))


def leaf(clr, windows=False):
    outline = face(flip(L.leaf_outline()))
    blade = extrude(outline, amount=SKIN)

    # rim: the outline minus itself shrunk by RIM_W, on top of the blade
    inner = offset(outline, amount=-RIM_W)
    rim = extrude(outline, amount=SKIN + RIB_H) - extrude(inner, amount=SKIN + RIB_H)

    # veins (the laser version's score lines), midrib wider
    ribs = None
    for k, v in enumerate(veins()):
        r = extrude(face(strip(flip(v), MID_W if k == 0 else VEIN_W)), amount=SKIN + RIB_H)
        ribs = r if ribs is None else ribs + r

    # stalk: full thickness to the start of the blade, then a ramp down to the rib height
    x_end = L.ROOT_LEN + 2
    stalk = extrude(outline, amount=STALK_T) & Pos(-20, 0, 0) * Box(
        x_end + 20, 60, STALK_T, align=(Align.MIN, Align.CENTER, Align.MIN))
    ramp_len = 8.0
    ramp_pts = [(x_end, 0), (x_end + ramp_len, 0), (x_end + ramp_len, SKIN + RIB_H), (x_end, STALK_T)]
    ramp = extrude(make_face(Plane.XZ * Polyline(*ramp_pts, close=True)), amount=-MID_W * 2,
                   both=False)
    ramp = Pos(0, -MID_W, 0) * ramp
    ramp = ramp & extrude(outline, amount=STALK_T)

    part = blade + rim + ribs + stalk + ramp
    if windows:                          # a skeleton leaf: open the blade between the veins
        keep = None
        for k, v in enumerate(veins()):
            w = (MID_W if k == 0 else VEIN_W) + 2 * WINDOW_EDGE
            f = face(strip(flip(v), w))
            keep = f if keep is None else keep + f
        keep = keep + Pos(-20, -30) * make_face(Polyline((0, 0), (x_end + ramp_len + 22, 0),
                                                         (x_end + ramp_len + 22, 60), (0, 60), close=True))
        hole = offset(outline, amount=-(RIM_W + WINDOW_EDGE)) - keep
        part = part - Pos(0, 0, -1) * extrude(hole, amount=SKIN + 2)
    part = part - Pos(0, 0, -1) * extrude(face(flip(L.horn_pocket(clr))), amount=10)
    return part


def main():
    global SKIN, RIB_H
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--skin", type=float, default=SKIN, help="blade thickness, mm")
    ap.add_argument("--rib", type=float, default=RIB_H, help="vein/rim height above the blade, mm")
    ap.add_argument("--step", action="store_true", help="also write STEP (about 10 MB each)")
    ap.add_argument("--windows", action="store_true", help="skeleton leaf: open between the veins")
    ap.add_argument("--clr", type=float, default=0.15, help="horn pocket clearance per side, mm "
                    "(printed holes come out a little small, so a bit more than the laser's 0.1)")
    a = ap.parse_args()
    SKIN, RIB_H = a.skin, a.rib
    right = leaf(a.clr, a.windows)
    left = mirror(right, about=Plane.YZ)
    OUT.mkdir(exist_ok=True)
    STEP.mkdir(exist_ok=True)
    tag = "_skeleton" if a.windows else ""
    for name, p in ((f"leaf_right{tag}", right), (f"leaf_left{tag}", left)):
        export_stl(p, str(OUT / f"{name}.stl"), tolerance=0.02, angular_tolerance=0.1)
        if a.step:
            export_step(p, str(STEP / f"{name}.step"))
    vol = right.volume / 1000.0          # cm3
    bb = right.bounding_box()
    print(f"leaf: {bb.size.X:.1f} x {bb.size.Y:.1f} x {bb.size.Z:.1f} mm, {vol:.2f} cm3 = "
          + ", ".join(f"{vol * d:.1f} g {m}" for m, d in DENSITY.items())
          + f"  (skin {SKIN} mm, ribs +{RIB_H} mm, pocket clr {a.clr} mm)")


if __name__ == "__main__":
    main()
