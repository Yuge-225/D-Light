"""Laser-cut arm leaves for the sunflower's two leaf servos, at true size.

Writes, next to this script:
    leaves_cut.svg        the cut file: left + right leaf and a horn-fit coupon
    leaves_preview.svg    the same with labels and dimensions, for people (do not cut)

Standard library only:

    python3 make_leaves.py                 # defaults below
    python3 make_leaves.py --length 100    # pivot -> leaf tip, mm
    python3 make_leaves.py --clr 0.1       # horn pocket clearance per side, after the coupon test

How a leaf goes on: the servo's single-arm horn stays screwed to the servo. The leaf has a
through-cut pocket shaped like that horn (hub + arm), so the leaf slides over the horn and
the horn's arm turns it by shape. A few dots of glue only stop it sliding off the shaft.
The horn's own centre screw stays reachable through the round part of the pocket.

Line colours follow the common laser-lab convention: red hairline = cut through,
blue hairline = score (vein lines). Check your lab's colour rules before sending.
"""
import argparse
import math
from pathlib import Path

HERE = Path(__file__).resolve().parent

# --- Servo horn (single-arm horn that comes with the MG90S / SG90) --------------------
# Teammates measured the double-arm horn on 2026-11-19 (cad/v1.py): 33 mm tip to tip,
# 8 mm wide at the centre, 2 mm thick. The single-arm values below are assumed from that.
# MEASURE the horn the leaf servos actually use, put the numbers here, re-run.
HUB_D = 8.0          # round hub around the screw, diameter
ARM_LEN = 16.5       # centre of the shaft -> end of the arm tip
ARM_W_ROOT = 6.0     # arm width where it leaves the hub
ARM_W_TIP = 4.0      # arm width at the tip (the tip is rounded)

# --- Leaf ---------------------------------------------------------------------------
LENGTH = 90.0        # pivot (servo shaft) -> leaf tip
WIDTH = 44.0         # widest part of the blade
ROOT_HALF = 7.5      # half-width of the stalk that carries the horn pocket (wall >= 3 mm)
ROOT_LEN = 24.0      # pivot -> where the blade starts to widen
BEND = 7.0           # how far the tip curls upward (mm), so the leaf reads as an arm
TEETH = 1.0          # depth of the small teeth on the blade edge (0 = smooth)
CLR = 0.1            # drawn clearance per side of the horn pocket (the beam adds ~0.05-0.1)

CUT = "#ff0000"
SCORE = "#0000ff"
HAIR = 0.025         # mm, 0.001 in: what most laser drivers read as a vector line


def fmt(pts):
    return " ".join(f"{x:.3f},{y:.3f}" for x, y in pts)


def path_d(pts, close=True):
    return "M " + " L ".join(f"{x:.3f},{y:.3f}" for x, y in pts) + (" Z" if close else "")


def centre(x):
    """Leaf midline: straight along the stalk, curling upward (-y in SVG) over the blade."""
    if x <= ROOT_LEN:
        return 0.0
    t = (x - ROOT_LEN) / (LENGTH - ROOT_LEN)
    return -BEND * t * t


def centre_angle(x):
    h = 0.01
    return math.atan2(centre(x + h) - centre(x - h), 2 * h)


def half_width(x):
    """Stalk, then an ovate blade widest about a third of the way out, then a point."""
    if x <= ROOT_LEN:
        return ROOT_HALF
    t = (x - ROOT_LEN) / (LENGTH - ROOT_LEN)
    shape = (t ** 0.6) * ((1 - t) ** 0.95)
    peak = (0.6 / 1.55) ** 0.6 * (0.95 / 1.55) ** 0.95       # max of t^0.6 (1-t)^0.95
    blade = (WIDTH / 2) * shape / peak
    blend = min(1.0, t / 0.18)                             # leave the stalk smoothly
    blend = blend * blend * (3 - 2 * blend)
    return ROOT_HALF * (1 - blend) + blade * blend


def teeth(x):
    """Small forward-pointing saw teeth on the blade edge, none on the stalk or tip."""
    if TEETH <= 0 or x <= ROOT_LEN + 6 or x >= LENGTH - 4:
        return 0.0
    period = 6.0
    phase = ((x - ROOT_LEN) % period) / period            # 0 -> 1 rising, then drops
    fade = min(1.0, (x - ROOT_LEN - 6) / 8, (LENGTH - 4 - x) / 8)
    return TEETH * phase * fade


def edge(x, side):
    """Point on the outline at station x; side +1 = lower edge, -1 = upper edge (SVG y down)."""
    a = centre_angle(x)
    nx, ny = -math.sin(a), math.cos(a)                    # normal pointing to +y (down)
    w = half_width(x) + teeth(x)
    return (x + side * w * nx, centre(x) + side * w * ny)


def leaf_outline():
    pts = []
    # round end of the stalk around the pivot: from the top (-y) round the back to the bottom
    for i in range(0, 37):
        a = math.radians(270 - i * 5)                      # 270 -> 90 deg via 180 (the back)
        pts.append((ROOT_HALF * math.cos(a), -ROOT_HALF * math.sin(a) * -1))
    # lower edge out to the tip
    n = 400
    for i in range(0, n + 1):
        x = LENGTH * i / n
        pts.append(edge(x, +1))
    for i in range(n - 1, -1, -1):                         # both edges meet at the tip
        x = LENGTH * i / n
        pts.append(edge(x, -1))
    return pts


def horn_pocket(clr):
    """Hub circle + tapered arm with a round tip, grown by clr on every side. Pivot at 0,0."""
    r_hub = HUB_D / 2 + clr
    w0 = ARM_W_ROOT / 2 + clr
    w1 = ARM_W_TIP / 2 + clr
    tip_c = ARM_LEN - ARM_W_TIP / 2                        # centre of the round tip
    pts = []
    a0 = math.asin(min(0.999, w0 / r_hub))
    # hub arc from where the arm's top edge meets it, round the back, to its bottom edge
    steps = 48
    for i in range(steps + 1):
        a = -a0 - (2 * math.pi - 2 * a0) * i / steps       # clockwise in math, SVG y down
        pts.append((r_hub * math.cos(a), -r_hub * math.sin(a)))
    x_root = r_hub * math.cos(a0)
    # the arc ended on the arm's upper edge: out along it, round the tip, back along the lower edge
    pts.append((x_root, -w0))
    pts.append((tip_c, -w1))
    for i in range(1, 18):
        a = -math.pi / 2 + math.pi * i / 18
        pts.append((tip_c + w1 * math.cos(a), w1 * math.sin(a)))
    pts.append((tip_c, w1))
    pts.append((x_root, w0))
    return pts


def veins():
    """Midrib from the blade base to near the tip, and paired side veins curving to the edge."""
    lines = []
    x0, x1 = ROOT_LEN + 2, LENGTH - 6
    mid = [(x, centre(x)) for x in [x0 + (x1 - x0) * i / 60 for i in range(61)]]
    lines.append(mid)
    for k, xs in enumerate((0.14, 0.30, 0.46, 0.62)):
        xb = ROOT_LEN + (LENGTH - ROOT_LEN) * xs
        for side in (+1, -1):
            pts = []
            for i in range(25):
                s = i / 24
                x = xb + s * 13 * (1 - 0.12 * k)
                reach = (half_width(x) - 3.2) * s ** 0.85
                a = centre_angle(x)
                nx, ny = -math.sin(a), math.cos(a)
                pts.append((x + side * reach * nx, centre(x) + side * reach * ny))
            lines.append(pts)
    return lines


def leaf_group(tx, ty, mirror, clr):
    """One leaf. mirror=True flips it left-right (the left leaf)."""
    sx = -1 if mirror else 1
    tf = f'translate({tx:.3f},{ty:.3f}) scale({sx},1)'
    out = [f'<g transform="{tf}">',
           f'<path d="{path_d(leaf_outline())}" fill="none" stroke="{CUT}" stroke-width="{HAIR}"/>',
           f'<path d="{path_d(horn_pocket(clr))}" fill="none" stroke="{CUT}" stroke-width="{HAIR}"/>']
    for v in veins():
        out.append(f'<polyline points="{fmt(v)}" fill="none" stroke="{SCORE}" stroke-width="{HAIR}"/>')
    out.append("</g>")
    return out


def coupon(tx, ty):
    """A strip with the horn pocket at three clearances; 1, 2, 3 small holes say which."""
    clrs = (CLR - 0.1, CLR, CLR + 0.1)
    pitch = ARM_LEN + 12
    w, h = pitch * 3 + 4, 2 * ROOT_HALF + 8
    out = [f'<g transform="translate({tx:.3f},{ty:.3f})">',
           f'<rect x="0" y="0" width="{w:.3f}" height="{h:.3f}" rx="3" fill="none" '
           f'stroke="{CUT}" stroke-width="{HAIR}"/>']
    for i, c in enumerate(clrs):
        cx, cy = 4 + HUB_D / 2 + 3 + i * pitch, h / 2 - 2
        out.append(f'<path transform="translate({cx:.3f},{cy:.3f})" d="{path_d(horn_pocket(max(0.0, c)))}" '
                   f'fill="none" stroke="{CUT}" stroke-width="{HAIR}"/>')
        for j in range(i + 1):
            out.append(f'<circle cx="{cx - 2 + j * 3:.3f}" cy="{h - 3:.3f}" r="0.6" fill="none" '
                       f'stroke="{CUT}" stroke-width="{HAIR}"/>')
    out.append("</g>")
    return out, w, h, clrs


def build(preview=False):
    margin = 6
    reach_back = ROOT_HALF
    leaf_w = LENGTH + reach_back + 1
    blade_top = max(half_width(x) - centre(x) for x in [LENGTH * i / 200 for i in range(201)]) + TEETH
    blade_bot = max(half_width(x) + centre(x) for x in [LENGTH * i / 200 for i in range(201)]) + TEETH
    row_h = blade_top + blade_bot
    gap = 8
    # laid out as seen from the front of the flower: the stem would be between the two pivots
    left_px = margin + leaf_w - reach_back                # leaf on your left, pointing left
    right_px = margin + leaf_w + gap + reach_back         # leaf on your right, pointing right
    py = margin + blade_top
    body = []
    body += leaf_group(left_px, py, True, CLR)
    body += leaf_group(right_px, py, False, CLR)
    c, cw, ch, clrs = coupon(margin, margin + row_h + gap)
    body += c
    W = max(margin * 2 + leaf_w * 2 + gap, margin * 2 + cw)
    H = margin + row_h + gap + ch + margin
    if preview:
        body += labels(right_px, left_px, py, margin + row_h + gap, ch, clrs, W, H)
    if preview:
        H += 20
    svg = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W:.2f}mm" height="{H:.2f}mm" '
           f'viewBox="0 0 {W:.3f} {H:.3f}">']
    if preview:
        svg.append(f'<rect width="{W:.3f}" height="{H:.3f}" fill="#ffffff"/>')
        body = [b.replace(f'stroke-width="{HAIR}"', 'stroke-width="0.3"') for b in body]
    svg += body
    svg.append("</svg>")
    return "\n".join(svg), W, H


def labels(right_px, left_px, py, cy, ch, clrs, W, H):
    t = 'font-family="Helvetica, Arial, sans-serif" fill="#333333"'
    out = []
    yl = py + WIDTH / 2 + 4
    out.append(f'<text x="{left_px - LENGTH * 0.75:.1f}" y="{yl:.1f}" font-size="3.4" {t}>'
               f'Leaf on YOUR LEFT, facing the flower</text>')
    out.append(f'<text x="{right_px + LENGTH * 0.2:.1f}" y="{yl:.1f}" font-size="3.4" {t}>'
               f'Leaf on YOUR RIGHT, facing the flower</text>')
    for px in (right_px, left_px):
        out.append(f'<circle cx="{px:.2f}" cy="{py:.2f}" r="0.7" fill="#00a000"/>')
    y0 = cy + ch + 6
    out.append(f'<text x="6" y="{y0:.1f}" font-size="3.2" {t}>Coupon: horn pocket at '
               + ", ".join(f"{i + 1} hole{'s' if i else ''} = {max(0.0, c):.2f} mm" for i, c in enumerate(clrs))
               + ' clearance per side (drawn; the beam adds a little).</text>')
    out.append(f'<text x="6" y="{y0 + 5:.1f}" font-size="3.2" {t}>Green dot = servo shaft. '
               f'Red = cut, blue = score (veins). Pivot to tip {LENGTH:.0f} mm, blade {WIDTH:.0f} mm wide. '
               f'Sheet {W:.0f} x {H:.0f} mm.</text>')
    out.append(f'<text x="6" y="{y0 + 10:.1f}" font-size="3.2" {t}>Preview only: cut leaves_cut.svg.</text>')
    return out


def main():
    global LENGTH, WIDTH, CLR, BEND
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--length", type=float, default=LENGTH, help="pivot -> tip, mm")
    ap.add_argument("--width", type=float, default=None, help="blade width, mm (default: scales with length)")
    ap.add_argument("--clr", type=float, default=CLR, help="horn pocket clearance per side, mm")
    a = ap.parse_args()
    k = a.length / LENGTH
    LENGTH, CLR = a.length, a.clr
    WIDTH = a.width if a.width else WIDTH * k
    BEND = BEND * k
    cut, W, H = build(preview=False)
    (HERE / "leaves_cut.svg").write_text(cut)
    prev, _, _ = build(preview=True)
    (HERE / "leaves_preview.svg").write_text(prev)
    print(f"leaves_cut.svg: {W:.1f} x {H:.1f} mm; pivot -> tip {LENGTH:.0f} mm, blade {WIDTH:.0f} mm, "
          f"pocket clearance {CLR:.2f} mm")


if __name__ == "__main__":
    main()
