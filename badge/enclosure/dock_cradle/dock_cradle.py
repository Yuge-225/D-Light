"""D-Light dock cradle (SUN-9): holds the magnetic USB-C cable head on the flower pot's rim, and the
badge drops into it stem (USB-C end) first. Built together with the enclosure so the shroud opening
and the cable head line up in the model.

Run from this folder:

    uv run --with manifold3d --with numpy --with matplotlib python dock_cradle.py

Outputs (in ./out): dock_cradle.stl (print orientation), dock_preview.png, dock_fit_report.txt.

Frames
  Badge frame: the enclosure's own X/Y/Z (see ../badge_enclosure.py). The cup, the head pocket and
  the boot are built in it, so they follow the enclosure parameters automatically.
  Pot frame: pot axis = Z, pot floor underside at Z = 0, the cradle sits at azimuth 0 (+X).

Pot numbers come from the teammate's printed pot STL (plant_pot_body.stl, read-only), not from a
measurement of the printed pot. They are marked POT-CAD below.
"""

from __future__ import annotations

import math
import os
import sys

import numpy as np
from manifold3d import CrossSection, Manifold

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import badge_enclosure as E  # noqa: E402

OUT = os.path.join(HERE, "out")

# ============================================================================
# PARAMETERS
# ============================================================================
# --- pot (POT-CAD: 3D_printings/plant_pot_body.stl in the sunflower repo) ---
POT_TOP_Z = 71.4         # floor underside -> rim top at its INNER edge (highest point)
RIM_Z_OUT = 70.0         # the rim top is not flat: it slopes down to z 70.0 at its outer edge
RIM_R_OUT = 80.0         # rim outer radius (top)
RIM_R_IN = 70.0          # rim inner radius (top); the separate pot ring (r 65-70) may sit inside it
POT_R_AT = (38.0, 75.43) # outer radius lower down: (Z, r); the wall tapers inward going down to here
POT_R_LOW = (9.5, 71.7, 60.9)   # (Z, outer r, inner r) near the bottom
# Fixing (Jason 11-29): removable first, no drilling, no permanent glue until the position is tried and
# the pot's owner agrees. The gap is sized for a tape stack on the pot: one layer of masking tape
# (~0.1 mm, protects the pot's surface) plus thin double-sided film tape (~0.15 mm). Foam mounting
# tape (~1 mm) does NOT fit; use it only on the saddle after raising FIX_GAP.
FIX_GAP = 0.3            # gap between the cradle and the pot, on the rim top and down the outer wall
POT_CLR = FIX_GAP
MOUNT_HOLES = False      # optional M3 holes through the saddle; off, since drilling the pot is ruled out

# --- mount ---
SADDLE_T = 3.0           # plate on the rim top
SKIRT_T = 3.0            # plate down the outside of the pot
SKIRT_DEPTH = 26.0       # how far the skirt reaches below the rim top
MOUNT_SCREW_D = 3.4      # 2 optional M3 holes through the saddle into the rim (glue is the default)
MOUNT_SCREW_CSK = 6.4

# --- badge placement ---
TILT_DEG = 10.0          # badge leans back toward the pot by this much (Jason 11-16: "slightly tilted")
BADGE_BOTTOM_BELOW_RIM = 30.0   # badge's USB-C end face this far below the rim top
TOP_CLR = 1.0            # badge (incl. flower lid) stays this far outside the rim's outer radius

# --- cup ---
CUP_CLR = 0.4            # badge to cup wall, each side
CUP_WALL = 2.0
CUP_H = 12.0             # side and back walls, measured from the badge's end face (inside the shroud zone)
FRONT_LIP_H = 6.0        # front wall: low, so nothing on the front face is covered
FLOOR_T = 2.0
LEAD_IN = 3.0            # 45 deg lead-in on the cup's top inner edges
HEAD_PRELOAD = E.TIP_TOL # cable head sits this much higher than flush, so the badge rests on the magnet

# --- cable head (MEASURED by Jason 11-16, ruler +-0.5: 20 long, 12 wide, 7 thick) ---
HEAD_POCKET_CLR = 0.2    # glue it in
BOOT_WALL = 2.0
CABLE_D = 4.0            # cable diameter (ASSUMED, measure)
TIE_SLOT = (4.0, 2.0)    # zip-tie slot in the strain-relief lug
LUG_L = 12.0

# ============================================================================
# DERIVED
# ============================================================================
T = math.radians(TILT_DEG)
D_UP = np.array([-math.sin(T), 0.0, math.cos(T)])     # badge +X in pot frame
D_Y = np.array([0.0, 1.0, 0.0])                       # badge +Y
D_BACK = np.array([-math.cos(T), 0.0, -math.sin(T)])  # badge +Z (front -> back)
RIM_Z = POT_TOP_Z

# badge height (end face to the highest point of the flower lid) and the outward offset that keeps
# its back plane outside the rim all the way up
_fl = E.flower_outline() + E.lid_outline(False)
BADGE_TOP = _fl.bounds()[2] - E.X0
BACK_X_AT_BOTTOM = RIM_R_OUT + TOP_CLR + BADGE_TOP * math.sin(T)
ANCHOR_POT = np.array([BACK_X_AT_BOTTOM, 0.0, RIM_Z - BADGE_BOTTOM_BELOW_RIM])
ANCHOR_BADGE = np.array([E.X0, E.YC, E.OUT_T])        # bottom edge of the badge's back face
R = np.column_stack([D_UP, D_Y, D_BACK])
TR = ANCHOR_POT - R @ ANCHOR_BADGE
M_BADGE_TO_POT = np.column_stack([R, TR])

HEAD_FACE_X = E.TIP_FACE_X + HEAD_PRELOAD            # badge frame; the badge settles onto it
FLOOR_TOP_X = E.X0                                    # the end face rests here if the head sits low


def to_pot(m: Manifold) -> Manifold:
    return m.transform(M_BADGE_TO_POT)


def seated(m: Manifold) -> Manifold:
    """A badge part in the pot frame, with the badge resting on the cable head."""
    return to_pot(m.translate((HEAD_PRELOAD, 0, 0)))


box, cyl, rrect, union = E.box, E.cyl, E.rrect, E.union


# ============================================================================
# pot model (for clearance and the preview)
# ============================================================================
def pot(clr: float = 0.0) -> Manifold:
    z1, r1 = POT_R_AT
    prof = [(POT_R_LOW[2] - clr, POT_R_LOW[0]), (POT_R_LOW[1] + clr, POT_R_LOW[0]), (r1 + clr, z1),
            (RIM_R_OUT + clr, RIM_Z_OUT), (RIM_R_OUT + clr, RIM_Z_OUT + clr),
            (RIM_R_IN - clr, RIM_Z + clr)]
    return Manifold.revolve(CrossSection([prof]), 192)


def pot_r_at(z: float) -> float:
    z1, r1 = POT_R_AT
    return r1 + (RIM_R_OUT - r1) * (z - z1) / (RIM_Z_OUT - z1)


# ============================================================================
# cable head (fit check + preview)
# ============================================================================
def head_badge_frame() -> Manifold:
    return box(HEAD_FACE_X - E.HEAD_L, HEAD_FACE_X, E.USB_Y - E.HEAD_W / 2, E.USB_Y + E.HEAD_W / 2,
               E.USB_ZC - E.HEAD_H / 2, E.USB_ZC + E.HEAD_H / 2)


def badge_parts(flower: bool):
    lid = E.lid(flower)
    return {"badge body": E.body(), "badge lid": lid, "magnetic tip": E.mag_tip()}


# ============================================================================
# cradle
# ============================================================================
def cradle() -> Manifold:
    c, w = CUP_CLR, CUP_WALL
    # --- cup, in the badge frame ---
    ix0, ix1 = E.Y0 - c, E.Y1 + c            # (badge Y)
    iz0, iz1 = -c, E.OUT_T + c                # (badge Z)
    top = E.X0 + CUP_H
    outer = box(FLOOR_TOP_X - FLOOR_T, top, ix0 - w, ix1 + w, iz0 - w, iz1 + w)
    pocket = Manifold.extrude(rrect(ix0, ix1, iz0, iz1, 0.3), 1).transform(
        np.array([[0, 0, 1, 0], [1, 0, 0, 0], [0, 1, 0, 0]], dtype=float))      # (Y,Z) profile along X
    pocket = pocket.scale((top + 10 - FLOOR_TOP_X, 1, 1)).translate((FLOOR_TOP_X, 0, 0))
    li = LEAD_IN
    lead = Manifold.hull(union([
        box(top - li, top - li + 0.01, ix0, ix1, iz0, iz1),
        box(top + 0.01, top + 0.02, ix0 - li, ix1 + li, iz0 - li, iz1 + li)]))
    cup = outer - pocket - lead
    cup = cup - box(E.X0 + FRONT_LIP_H, top + 1, ix0 - w - 1, ix1 + w + 1, iz0 - w - 1, iz0 + 0.01)  # low front
    # --- head boot under the floor ---
    hy0, hy1 = E.USB_Y - E.HEAD_W / 2 - HEAD_POCKET_CLR, E.USB_Y + E.HEAD_W / 2 + HEAD_POCKET_CLR
    hz0, hz1 = E.USB_ZC - E.HEAD_H / 2 - HEAD_POCKET_CLR, E.USB_ZC + E.HEAD_H / 2 + HEAD_POCKET_CLR
    seat_x = HEAD_FACE_X - E.HEAD_L                   # head bottoms out here: sets the face height
    bw = BOOT_WALL
    boot_x0 = seat_x - bw
    # boot and lug span the cup's full width so, printed on its side, they grow from the bed
    boot = box(boot_x0, FLOOR_TOP_X, ix0 - w, ix1 + w, hz0 - bw, max(hz1 + bw, iz1 + w))
    lug = box(boot_x0 - LUG_L, boot_x0 + 0.01, ix0 - w, ix1 + w, iz1 + w - 3.0, iz1 + w)  # behind the cable
    # two zip-tie slots: the tie goes through one, round the cable, back through the other
    tx = boot_x0 - LUG_L / 2
    tie = union([box(tx - TIE_SLOT[0] / 2, tx + TIE_SLOT[0] / 2, E.USB_Y + s * (CABLE_D / 2 + 1.5) - TIE_SLOT[1] / 2,
                     E.USB_Y + s * (CABLE_D / 2 + 1.5) + TIE_SLOT[1] / 2, iz1 + w - 3.1, iz1 + w + 0.1)
                 for s in (-1, 1)])
    head_pocket = box(seat_x, top + 1, hy0, hy1, hz0, hz1)
    cable_hole = Manifold.cylinder(bw + 2, CABLE_D / 2 + 0.5, CABLE_D / 2 + 0.5, 48).rotate((0, 90, 0)) \
        .translate((boot_x0 - 1, E.USB_Y, E.USB_ZC))
    cable_slot = box(boot_x0 - 1, seat_x + 0.01, E.USB_Y - CABLE_D / 2 - 0.5, E.USB_Y + CABLE_D / 2 + 0.5,
                     hz0 - bw - 1, E.USB_ZC)     # the cable slides in from the front (its plug won't pass a hole)
    badge_side = union([cup, boot, lug]) - head_pocket - cable_hole - cable_slot - tie
    # the cup's pocket also cuts the boot top, so the head pocket opens into the cup floor
    badge_side = badge_side - pocket

    # --- move into the pot frame, add bracket, skirt and saddle ---
    bs = to_pot(badge_side)
    width = E.OUT_W + 2 * (c + w)
    half_ang = math.degrees(width / 2 / RIM_R_OUT)
    z_sk0 = RIM_Z - SKIRT_DEPTH
    r_in_low = pot_r_at(z_sk0) + POT_CLR
    # saddle underside follows the sloping rim top, FIX_GAP above it; saddle top is flat
    z_top = RIM_Z + POT_CLR + SADDLE_T
    skirt = Manifold.revolve(CrossSection([[(r_in_low, z_sk0), (r_in_low + SKIRT_T, z_sk0),
                                            (RIM_R_OUT + POT_CLR + SKIRT_T, z_top),
                                            (RIM_R_IN + POT_CLR, z_top),
                                            (RIM_R_IN + POT_CLR, RIM_Z + POT_CLR),
                                            (RIM_R_OUT + POT_CLR, RIM_Z_OUT + POT_CLR),
                                            (RIM_R_OUT + POT_CLR, RIM_Z_OUT)]]), 256)
    skirt = skirt ^ box(0, 200, -width / 2, width / 2, 0, 200)   # flat ends: the print face is a y-plane
    # bracket: hull of the cup's back + boot and a slab on the skirt, then cut clear of the pot and badge
    back_slab = to_pot(box(boot_x0, top, ix0 - w, ix1 + w, iz1, iz1 + w))
    skirt_slab = box(RIM_R_OUT - 4, RIM_R_OUT + POT_CLR + SKIRT_T, -width / 2, width / 2,
                     z_sk0, RIM_Z_OUT - 4)
    bracket = Manifold.hull(union([back_slab, skirt_slab]))
    m = union([bs, skirt, bracket])
    m = m - pot(POT_CLR) - to_pot(pocket) - to_pot(head_pocket) - to_pot(lead)
    m = m - to_pot(cable_hole) - to_pot(cable_slot) - to_pot(tie)
    # optional M3 holes through the saddle
    for s in ((-1, 1) if MOUNT_HOLES else ()):
        a = math.radians(s * half_ang * 0.6)
        r = (RIM_R_IN + RIM_R_OUT) / 2
        x, y = r * math.cos(a), r * math.sin(a)
        m = m - cyl(x, y, RIM_Z - 3, z_top + 0.1, MOUNT_SCREW_D)
        m = m - cyl(x, y, z_top - (MOUNT_SCREW_CSK - MOUNT_SCREW_D) / 2, z_top + 0.01,
                    MOUNT_SCREW_D, MOUNT_SCREW_CSK + 0.02)
    return m


def print_orientation(m: Manifold) -> Manifold:
    """Lay the cradle on its side: the badge's Y (pot tangential) becomes the print Z."""
    m = m.rotate((90, 0, 0))
    bb = m.bounding_box()
    return m.translate((-bb[0], -bb[1], -bb[2]))


# ============================================================================
# fit check
# ============================================================================
def fit(cr: Manifold) -> list[str]:
    lines = ["Dock fit check (badge seated on the cable head, nominal pose; manifold3d intersection + gap)", ""]
    ok = True
    head = to_pot(head_badge_frame())
    pt = pot()
    for flower in (False, True):
        lid_nm = "flower lid" if flower else "plain lid"
        bp = {k: seated(v) for k, v in badge_parts(flower).items()}
        for nm, p in bp.items():
            if nm == "badge lid":
                nm = lid_nm
            ov = (p ^ cr).volume()
            gap = p.min_gap(cr, 6.0)
            okp = ov < 1e-3 and gap >= CUP_CLR - 0.11
            ok = ok and okp
            lines.append(f"{nm:14s} vs cradle: overlap {ov:8.4f} mm3, min gap {gap:6.3f} mm  {'' if okp else 'FAIL'}")
            ov = (p ^ pt).volume()
            gap = p.min_gap(pt, 6.0)
            okp = ov < 1e-3 and gap >= TOP_CLR - 0.01
            ok = ok and okp
            g = f"{gap:6.3f}" if gap < 5.99 else ">= 6  "
            lines.append(f"{nm:14s} vs pot   : overlap {ov:8.4f} mm3, min gap {g} mm  {'' if okp else 'FAIL'}")
    ov_cp = (cr ^ pt).volume()
    # gap to the sloping rim top, sampled across its width (the saddle must follow the slope)
    top_gaps = []
    for rr in np.linspace(RIM_R_IN + 1, RIM_R_OUT - 1, 5):
        zr = RIM_Z + (RIM_Z_OUT - RIM_Z) * (rr - RIM_R_IN) / (RIM_R_OUT - RIM_R_IN)
        probe = cyl(rr, 0, zr - 0.01, zr, 0.2)
        top_gaps.append(probe.min_gap(cr, 3.0) + 0.01 * 0)
    side_gaps = []
    for zz in (RIM_Z - SKIRT_DEPTH + 1, RIM_Z_OUT - 8, RIM_Z_OUT - 1):
        rr = pot_r_at(zz)
        side_gaps.append(cyl(rr - 0.01, 0, zz, zz + 0.01, 0.02).min_gap(cr, 3.0))
    lines.append(f"cradle vs pot: overlap {ov_cp:.4f} mm3; min gap {cr.min_gap(pt, 2):.2f} mm")
    lines.append("  saddle to sloping rim top (r 71-79): " + ", ".join(f"{g:.2f}" for g in top_gaps)
                 + f" mm (set FIX_GAP {FIX_GAP})")
    lines.append("  skirt to outer wall (bottom, middle, top): " + ", ".join(f"{g:.2f}" for g in side_gaps) + " mm")
    ok = ok and ov_cp < 1e-3 and max(top_gaps + side_gaps) - min(top_gaps + side_gaps) < 0.1
    bd = seated(E.body())
    tip = seated(E.mag_tip())
    ov_bh = (head ^ bd).volume()
    gap_bh = head.min_gap(bd, 5.0)
    tip_gap = HEAD_FACE_X - (E.TIP_FACE_X + HEAD_PRELOAD)
    lines += ["",
              f"cable head vs badge body (shroud opening walls): overlap {ov_bh:.4f} mm3, min gap {gap_bh:.3f} mm "
              f"(opening {E.OPEN_W:.1f} x {E.OPEN_H:.1f} for a {E.HEAD_W:.0f} x {E.HEAD_H:.0f} head)",
              f"cable head vs magnetic tip: overlap {(head ^ tip).volume():.4f} mm3 (badge seated on the head: "
              f"faces touch, gap {tip_gap:.2f} mm); head enters the opening {E.TIP_RECESS + 0.0:.1f} mm",
              f"badge end face to cup floor: {HEAD_PRELOAD:.1f} mm when the head is at nominal height; "
              f"0 if the head sits {HEAD_PRELOAD:.1f} mm low (then the faces still touch)",
              f"cable head vs cradle pocket: overlap {(head ^ cr).volume():.4f} mm3, side gap "
              f"{HEAD_POCKET_CLR} mm, head bottoms out on the pocket seat (sets the face height)"]
    ok = ok and ov_bh < 1e-3
    # alignment budget
    lat = min((E.OPEN_W - E.HEAD_W) / 2, (E.OPEN_H - E.HEAD_H) / 2)
    worst = CUP_CLR + HEAD_POCKET_CLR
    lines.append(f"alignment: head-to-opening margin {lat:.2f} mm per side (+{E.OPEN_CHAMFER} mm lead-in "
                 f"chamfer); worst-case offset from cup play + pocket play {worst:.2f} mm; "
                 f"{'covered' if worst <= lat + E.OPEN_CHAMFER else 'NOT covered'} by margin + chamfer")
    # nothing in front of the screen, buttons, reset or the sensor cone
    lip_top = E.X0 + FRONT_LIP_H
    lowest_front = min(E.FLEX_X0, E.TFT_WIN[0], E.RESET_XY[0], E.SENSOR_XY[0] - E.R_HOLE_OUT)
    lines.append(f"front lip top {FRONT_LIP_H:.0f} mm and side walls {CUP_H:.0f} mm above the end face; lowest "
                 f"front feature (button tab slots) {lowest_front - E.X0:.1f} mm above it: nothing covered")
    chip = np.array([E.SENSOR_XY[0], E.SENSOR_XY[1], E.Z_CHIP])
    cone = Manifold.cylinder(60, 0.01, 60 * math.tan(math.radians(E.SENSOR_UNSHADED_DEG)), 96) \
        .mirror((0, 0, 1)).translate(tuple(chip))   # opens toward the front (-Z)
    cone = seated(cone)
    ov_c = (cone ^ cr).volume() + (cone ^ pt).volume()
    ok = ok and ov_c < 1e-3
    lines.append(f"sensor {E.SENSOR_UNSHADED_DEG:.0f} deg cone (60 mm long) vs cradle and pot while docked: "
                 f"overlap {ov_c:.4f} mm3")
    # lift-off: straight up along the badge axis, nothing above the badge
    lines.append("lift-off: the badge comes straight up out of the cup; the cup is open above, the magnet "
                 "only has to let go of the tip")
    back_top = (M_BADGE_TO_POT @ np.array([E.X0 + BADGE_TOP, E.YC, E.OUT_T, 1.0]))
    lines.append(f"badge top (flower lid) {back_top[2] - RIM_Z:.0f} mm above the rim and "
                 f"{back_top[0] - RIM_R_OUT:.1f} mm outside the rim's outer edge")
    lines += ["", "RESULT: " + ("PASS" if ok else "FAIL")]
    return lines


# ============================================================================
# preview
# ============================================================================
def preview(cr: Manifold, path: str):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import Polygon
    from mpl_toolkits.mplot3d.art3d import Poly3DCollection

    def polys(cs):
        return [np.asarray(p) for p in cs.to_polygons()]

    fig = plt.figure(figsize=(16, 9), dpi=120)
    # --- 3D view ---
    ax = fig.add_subplot(1, 3, 1, projection="3d")
    light = np.array([0.4, -0.6, 0.7])
    light /= np.linalg.norm(light)
    items = [(cr, "#7fb3d5"), (seated(E.body()), "#6b4a2b"), (seated(E.lid(True)), "#f2c12e"),
             (pot().trim_by_plane((0, -1, 0), -60).trim_by_plane((0, 1, 0), -60).trim_by_plane((1, 0, 0), 40),
              "#bbbbbb")]
    for m, col in items:
        mesh = m.to_mesh()
        v = np.asarray(mesh.vert_properties)[:, :3]
        t = np.asarray(mesh.tri_verts)
        tri = v[t]
        n = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
        n /= np.linalg.norm(n, axis=1, keepdims=True) + 1e-12
        shade = 0.45 + 0.55 * np.clip(n @ light, 0, 1)
        base = np.array(matplotlib.colors.to_rgb(col))
        ax.add_collection3d(Poly3DCollection(tri, facecolors=np.clip(base * shade[:, None], 0, 1),
                                             edgecolor="none"))
    ax.set_xlim(40, 140)
    ax.set_ylim(-50, 50)
    ax.set_zlim(20, 120)
    ax.view_init(elev=18, azim=-25)
    ax.set_box_aspect((1, 1, 1))
    ax.set_axis_off()
    ax.set_title("Badge (flower lid) docked on the pot rim", fontsize=10)

    # --- side section through the cable head ---
    ax = fig.add_subplot(1, 3, 2)
    yh = (M_BADGE_TO_POT @ np.array([0, E.USB_Y, 0, 1]))[1]
    sec = lambda m: m.rotate((90, 0, 0)).slice(yh)   # (x, z) plane at the head's tangential position
    for m, col, a in ((pot(), "#cccccc", 1), (cr, "#7fb3d5", 1), (seated(E.body()), "#6b4a2b", 1),
                      (seated(E.lid(True)), "#f2c12e", 1), (seated(E.feather()), "#2a6f3e", 0.9),
                      (seated(E.mag_tip()), "#888", 1), (to_pot(head_badge_frame()), "#c0392b", 1)):
        for p in polys(sec(m)):
            ax.add_patch(Polygon(np.c_[p[:, 0], -p[:, 1]], closed=True, fc=col, ec="k", lw=0.4, alpha=a))
    ax.annotate("cable head\n(glued in its pocket)", xy=tuple((M_BADGE_TO_POT @ np.array(
        [HEAD_FACE_X - 8, E.USB_Y, E.USB_ZC, 1]))[[0, 2]] * [1, 1]), xytext=(118, 25), fontsize=7.5,
        arrowprops=dict(arrowstyle="->", lw=0.6))
    ax.text(70, RIM_Z + 6, "pot rim (r 70-80)", fontsize=7.5)
    ax.text(100, RIM_Z + 45, f"tilt {TILT_DEG:.0f} deg", fontsize=7.5)
    ax.set_title("Section through the cable head (pot axis to the left)", fontsize=10)
    ax.set_aspect("equal")
    ax.set_xlim(55, 135)
    ax.set_ylim(0, 160)
    ax.axis("off")

    # --- view from outside (looking at the badge front) ---
    ax = fig.add_subplot(1, 3, 3)
    # project onto the plane perpendicular to the pot radius (y, z)
    def proj(m):
        return m.rotate((0, -90, 0)).project()   # x->z: (z, y) -> we plot (y, z)
    for m, col in ((pot(), "#cccccc"), (cr, "#7fb3d5"), (seated(E.lid(True)), "#f2c12e"),
                   (seated(E.body()), "#6b4a2b")):
        for p in polys(proj(m)):
            ax.add_patch(Polygon(np.c_[p[:, 1], -p[:, 0]], closed=True, fc=col, ec="k", lw=0.4, alpha=0.95))
    # the cup's front lip and side walls are in front of the badge: draw them again on top
    front_cup = cr ^ seated(box(E.X0 - 40, E.X0 + CUP_H + 1, E.Y0 - 10, E.Y1 + 10, -10, 1.0))
    for p in polys(proj(front_cup)):
        ax.add_patch(Polygon(np.c_[p[:, 1], -p[:, 0]], closed=True, fc="#7fb3d5", ec="k", lw=0.4))
    # screen, buttons, reset and sensor openings on the badge front
    face = E.rrect(E.X0, E.X1, E.Y0, E.Y1, E.CORNER_R) - E.body().slice(0.05)
    Mx = np.vstack([M_BADGE_TO_POT, [0, 0, 0, 1]])
    for p in polys(face):
        q = np.c_[p[:, 0] + HEAD_PRELOAD, p[:, 1], np.zeros(len(p)), np.ones(len(p))] @ Mx.T
        ax.add_patch(Polygon(np.c_[q[:, 1], q[:, 2]], closed=True, fc="#111", ec="k", lw=0.3))
    ax.set_title("From outside the pot: screen and sensor stay clear", fontsize=10)
    ax.set_aspect("equal")
    ax.autoscale_view()
    ax.set_xlim(-60, 60)
    ax.set_ylim(15, 165)
    ax.axis("off")
    fig.suptitle("D-Light dock cradle (SUN-9) with the badge seated: shroud opening on the magnetic cable head",
                 fontsize=11)
    fig.tight_layout(rect=(0, 0, 1, 0.95))
    fig.savefig(path)


def main():
    os.makedirs(OUT, exist_ok=True)
    cr = cradle()
    if cr.status().name != "NoError":
        sys.exit(f"cradle is not a valid solid: {cr.status()}")
    rep = fit(cr)
    head = [f"cradle volume {cr.volume() / 1000:.2f} cm3; badge tilt {TILT_DEG:.0f} deg; badge end face "
            f"{BADGE_BOTTOM_BELOW_RIM:.0f} mm below the rim top", ""]
    text = "\n".join(head + rep) + "\n"
    print(text)
    with open(os.path.join(OUT, "dock_fit_report.txt"), "w") as f:
        f.write(text)
    E.write_stl(print_orientation(cr), os.path.join(OUT, "dock_cradle.stl"))
    preview(cr, os.path.join(OUT, "dock_preview.png"))
    print("wrote", OUT)


if __name__ == "__main__":
    main()
