"""Flower v1: the real working parts. Writes both files for every part:

    cad/stl/<part>.stl     -> Bambu Studio (print)
    cad/step/<part>.step   -> Fusion (open and edit as a true solid)

Run:
    cad/.venv-step/bin/python cad/v1.py            # all parts
    cad/.venv-step/bin/python cad/v1.py head_v1    # one part

Uses build123d (OpenCascade). All sizes in mm; change a number, re-run, re-print.
"""

import sys
from pathlib import Path

from build123d import (Align, Box, Cylinder, Ellipse, Plane, Polyline, Pos, Rot,
                       export_step, export_stl, extrude, make_face)

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from params import FIT, OLED_BOARD, SERVO_BODY, SERVO_SHAFT_OFFSET, SERVO_TAB_Z  # noqa: E402

MIN = (Align.MIN, Align.MIN, Align.MIN)
CEN = (Align.CENTER, Align.CENTER, Align.MIN)

# --- Stem (assembled = print orientation: Z up, -Y = front) -----------------
STEM_H = 230             # total height, foot underside to top of the arm
STEM_W = 15              # square post
FOOT = 40                # foot is FOOT x FOOT
FOOT_T = 4
RIB_H = 12               # small 45-degree ribs where the post meets the foot
RIB_T = 3
ARM_W = 18               # arm + cup width (X)
ARM_L = 15               # post front face -> back of the cup
CUP_BACK = 3             # cup back wall
CUP_DEPTH = 5            # how far the servo base sits in the cup
CUP_WALL = 2
WIRE_NOTCH = 5           # gap in the cup's bottom wall for the servo cable

# --- Flower face (print orientation: front face on the bed, +Y = up on the face)
HEAD_R = 42              # seed disc radius
HEAD_T = 10              # disc thickness
FRONT_T = 1.6            # plastic in front of the OLED glass
OLED_Y = 20              # OLED centre above the disc centre
OLED_POCKET = (OLED_BOARD[0] + 0.6, OLED_BOARD[1] + 0.6)   # board drops in from the back
OLED_LEDGE = 1           # front window = board minus this on every side (board shows, can't fall out)
OLED_PCB_T = 1.6
QWIIC_OUT = 4.5          # Qwiic socket sticks out ~4 mm past the board's bottom edge (behind the board)
PETALS = 18
PETAL_T = 3
PETAL_RINGS = ((44, 19, 58, 0.0), (38, 17, 54, 0.5))      # length, width, centre radius, angle offset (steps)
# double-arm servo horn, measured 2026-11-19; lies HORIZONTAL in the face slot
HORN_LEN = 33            # tip to tip
HORN_W = 8               # arm width (widest, near the centre)
HORN_T = 2               # arm thickness
HORN_HUB_CLEAR = 8       # round clearance at the centre for the screw head
HORN_SCREW_EXTRA = 2     # extra depth there for the screw head

# --- v2 bottom: stem_v2 + base_v2 (2026-11-21) ------------------------------
# Measured from 3D_printings/plant_pot_body.stl and MG90_base_fit_v2.stl.
POT_FLOOR_T = 2.9        # pot body floor thickness
POT_RIM_Z = 71.4         # pot body height (floor underside -> rim)
FLOOR_PLATE_X = (18.0, 19.05)   # pot floor centre plate: straight edges at x = +18.0 / -19.05 (|y| < 12)
FLOOR_PLATE_Y = (27.5, 27.55)   #                          and y = +27.5 / -27.55 (|x| < 10)
HEAD_PETAL_R = 80        # head_v1 petal tips from the face centre
# THE ONE NUMBER TO MEASURE: yellow servo-mount plate top -> top of the horn arm (horn on the servo)
HORN_TOP_ABOVE_PLATE = 35.0
BASE_PLATE_T = 4
LIP_H, LIP_W = 2.5, 2.4  # lips drop into the floor openings (floor is 2.9 thick)
LIP_LEN_X, LIP_LEN_Y = 18, 14
POCKET = (23.25, 12.75)  # servo pocket inside (long, wide) = the yellow mount that fits
POCKET_WALL_SIDE, POCKET_WALL_END = 2.75, 6.5
POCKET_WALL_H = 18.5     # servo tabs rest on top of these walls
CABLE_SLOT = 5
EAR_HOLE_Y = 13.6        # tab screw hole from the body centre (shaft end)
FOOT2_R = 26             # stem_v2 round foot
FOOT2_T = 8
COLLAR_GAP = 0.4         # foot <-> collar, radial
COLLAR_R_IN = FOOT2_R + COLLAR_GAP
COLLAR_R_OUT = COLLAR_R_IN + 2.6
# collar reaches 0.5 mm past the foot top: still fits if the horn is up to ~3 mm higher than estimated
# (the ribs stop 1.4 mm inside the collar, so the foot may sink below the collar top)
COLLAR_TOP = BASE_PLATE_T + HORN_TOP_ABOVE_PLATE + FOOT2_T + 0.5
# stem_v2 foot <-> bottom horn: screwed, not glued (2026-12-01). Horn lies on the diagonals (between
# the ribs); a slot over each arm lets a screw go down from the top into whichever horn hole is under it.
HORN2_ANGLE = 45
SCREW_SLOT_W = 2.4       # screw shank (M2 / servo tab screw)
SCREW_HEAD_W = 5.0       # counterbore for the screw head
SCREW_SLOT_R = (11.0, 15.5)      # along the arm, from the axis (post corner is at 10.6 on the diagonal)
SCREW_GRIP = 2.0         # plastic left between the counterbore floor and the horn
TIE_X = 11.5             # zip ties run along Y at x = +/-11.5
TIE_W = 4.5              # slot width (fits ties up to ~4 mm)
TIE_Y_IN, TIE_Y_OUT = 28.2, 31.2   # slot just past the centre plate edge, over the floor opening
TIE_TUNNEL_H = 2.5
STEM2_H = 130            # foot underside -> top of the arm
# top-servo cup of stem_v2, screwed like base_v2 (2026-12-02)
CUP2_DEPTH = SERVO_TAB_Z - 0.3   # servo base -> just under the tabs: tabs rest on the rim
CUP2_TOP_WALL = 5        # shaft-end wall, thick enough for the tab screw (EAR_HOLE_Y from the body centre)
CUP2_PILOT_D = 1.8       # M2 self-tapping screw (the servo's own long screw)
CUP2_PILOT_DEPTH = 8


def box(x, y, z, dx, dy, dz):
    return Pos(x, y, z) * Box(dx, dy, dz, align=MIN)


def prism_yz(points, x0, width):
    """Polygon drawn in the Y-Z plane, extruded along +X from x0."""
    return extrude(make_face(Plane.YZ.offset(x0) * Polyline(*points, close=True)), amount=width)


def _post_and_cup(stem_h, deep=False):
    """Square post from z=0 to stem_h, with the top-servo arm + cup (opens to -Y) and its brace.
    deep=True (stem_v2, 2026-12-02): the cup is as deep as the servo's tabs, so the tabs rest on
    its rim and a screw holds the servo, like base_v2; the servo base stays where it was."""
    sx, sy = SERVO_BODY
    in_long, in_wide = sx + FIT, sy + FIT
    depth = CUP2_DEPTH if deep else CUP_DEPTH
    top_wall = CUP2_TOP_WALL if deep else CUP_WALL
    cup_h = in_long + CUP_WALL + top_wall
    cup_bot = stem_h - cup_h
    w = STEM_W / 2
    part = box(-w, -w, 0, STEM_W, STEM_W, stem_h)
    y_post = -w
    y_front = y_post - ARM_L - CUP_BACK - depth
    part += box(-ARM_W / 2, y_front, cup_bot, ARM_W, y_post - y_front + 1, cup_h)
    run = y_post - y_front
    part += prism_yz([(y_post + 1, cup_bot), (y_front, cup_bot), (y_post + 1, cup_bot - run - 1)],
                     -ARM_W / 2, ARM_W)
    part -= box(-in_wide / 2, y_front - 1, cup_bot + CUP_WALL, in_wide, depth + 1, in_long)
    part -= box(-WIRE_NOTCH / 2, y_front - 1, cup_bot - 1, WIRE_NOTCH, depth + 1, CUP_WALL + 2)
    if deep:   # the cable leaves near the servo base: cut the slot on down through the brace below the cup
        part -= box(-WIRE_NOTCH / 2, y_front - 1, cup_bot - run - 2, WIRE_NOTCH, depth + 2, run + CUP_WALL + 3)
    if deep:   # M2 self-tap pilot for the tab screw at the shaft end (top), into the rim, along the servo axis
        hole_z = cup_bot + CUP_WALL + in_long / 2 + EAR_HOLE_Y
        part -= Pos(0, y_front - 1, hole_z) * Rot(-90, 0, 0) * Cylinder(CUP2_PILOT_D / 2, CUP2_PILOT_DEPTH + 1,
                                                                     align=CEN)
        print(f"  top-servo cup {depth:.1f} mm deep (tabs on the rim), pilot hole Ø{CUP2_PILOT_D} x "
              f"{CUP2_PILOT_DEPTH} mm, {top_wall - (EAR_HOLE_Y - in_long / 2) - CUP2_PILOT_D / 2:.1f} mm wall beyond it")
    shaft_z = stem_h - top_wall - FIT / 2 - SERVO_SHAFT_OFFSET
    print(f"  top-servo shaft: {shaft_z:.1f} mm above the foot underside, {-y_front:.1f} mm in front of the post")
    return part, shaft_z


def _ribs(foot_t, rib_h):
    w = STEM_W / 2
    rib = prism_yz([(-w, foot_t), (-w - rib_h, foot_t), (-w, foot_t + rib_h)], -RIB_T / 2, RIB_T)
    return [Rot(0, 0, a) * rib for a in (0, 90, 180, 270)]


def stem_v1():
    part, _ = _post_and_cup(STEM_H)
    part += box(-FOOT / 2, -FOOT / 2, 0, FOOT, FOOT, FOOT_T)
    for r in _ribs(FOOT_T, RIB_H):
        part += r
    part -= horn_recess(0, HORN_T + FIT, open_up=False)      # horn sits in the foot's underside
    return part


def stem_v2():
    """Shorter stem with a round foot that turns inside base_v2's collar (the collar takes the side load).
    Both servos are screwed: the bottom horn into the foot, the top servo's tab into the deep cup."""
    part, shaft_z = _post_and_cup(STEM2_H, deep=True)
    part += Cylinder(FOOT2_R, FOOT2_T, align=CEN)
    for r in _ribs(FOOT2_T, FOOT2_R - STEM_W / 2 - 1):
        part += r
    part -= Rot(0, 0, HORN2_ANGLE) * horn_recess(0, HORN_T + FIT, open_up=False)
    # screw slots: shank slot through the foot, head counterbore from the top
    r0, r1 = SCREW_SLOT_R
    floor = HORN_T + FIT + SCREW_GRIP
    for a in (HORN2_ANGLE, HORN2_ANGLE + 180):
        part -= Rot(0, 0, a) * box(r0, -SCREW_SLOT_W / 2, -1, r1 - r0, SCREW_SLOT_W, FOOT2_T + 2)
        part -= Rot(0, 0, a) * box(10.7, -SCREW_HEAD_W / 2, floor, r1 + 1.3 - 10.7, SCREW_HEAD_W, 40)
    print(f"  horn screws: {SCREW_GRIP + HORN_T:.0f}-{SCREW_GRIP + HORN_T + 2:.0f} mm long "
          f"(counterbore floor {floor:.1f} mm above the foot underside)")
    # where the flower face ends up, in pot coordinates (z = 0 on the pot floor)
    head_z = POT_FLOOR_T + BASE_PLATE_T + HORN_TOP_ABOVE_PLATE + shaft_z
    print(f"  face centre {head_z:.0f} mm above the pot floor; lowest petal "
          f"{head_z - HEAD_PETAL_R - POT_RIM_Z:.0f} mm above the pot rim (want > 5)")
    return part


def base_v2():
    """Bottom-servo mount that locks onto the pot body's centre floor plate.

    z = 0 is the top of the pot floor; the bottom servo shaft is on the pot axis.
    - 4 lips drop into the floor openings round the centre plate: no sliding, no turning
    - 2 zip ties (slots at the +/-Y ends) clamp it down to the floor, no drilling
    - a tall collar round the servo; stem_v2's round foot turns inside it
    """
    t = BASE_PLATE_T
    # plate: a disc under the collar + a strip reaching the zip-tie slots
    part = Cylinder(COLLAR_R_OUT + 1.5, t, align=CEN)
    part += box(-TIE_X - 3.5, -TIE_Y_OUT - 2, 0, 2 * (TIE_X + 3.5), 2 * (TIE_Y_OUT + 2), t)
    # lips under the plate, just outside the floor's centre plate edges
    for i, sgn in enumerate((1, -1)):
        lx0, ly0 = FLOOR_PLATE_X[i] + FIT, FLOOR_PLATE_Y[i] + FIT
        part += box(lx0 if sgn > 0 else -lx0 - LIP_W, -LIP_LEN_X / 2, -LIP_H, LIP_W, LIP_LEN_X, LIP_H + 0.01)
        part += box(-LIP_LEN_Y / 2, ly0 if sgn > 0 else -ly0 - LIP_W, -LIP_H, LIP_LEN_Y, LIP_W, LIP_H + 0.01)
    # servo pocket (same as the yellow MG90_base_fit_v2 that already fits), long axis along Y,
    # shaft end toward +Y, cable end toward -Y; shaft on the axis
    sx, sy = SERVO_BODY
    cy = -(sx / 2 - SERVO_SHAFT_OFFSET)              # body centre
    pin_x, pin_y = POCKET[1] / 2, POCKET[0] / 2
    part += box(-pin_x - POCKET_WALL_SIDE, cy - pin_y - POCKET_WALL_END, t,
                2 * (pin_x + POCKET_WALL_SIDE), 2 * (pin_y + POCKET_WALL_END), POCKET_WALL_H)
    part -= box(-pin_x, cy - pin_y, t, 2 * pin_x, 2 * pin_y, POCKET_WALL_H + 1)
    part -= box(-CABLE_SLOT / 2, cy - pin_y - POCKET_WALL_END - 1, t, CABLE_SLOT, POCKET_WALL_END + 2, POCKET_WALL_H + 1)
    part -= Pos(0, cy + EAR_HOLE_Y, t + POCKET_WALL_H - 8) * Cylinder(0.9, 9, align=CEN)   # M2 self-tap pilot
    # collar
    collar = Cylinder(COLLAR_R_OUT, COLLAR_TOP - t, align=CEN) - Cylinder(COLLAR_R_IN, COLLAR_TOP, align=CEN)
    part += Pos(0, 0, t) * collar
    # cable notch in the collar (-Y), zip-tie tunnels through the collar foot, tie slots through the plate
    part -= box(-CABLE_SLOT / 2 - 1, -COLLAR_R_OUT - 1, t, CABLE_SLOT + 2, 6, 8)
    xi = TIE_X - TIE_W / 2                              # tie edge nearest the axis
    y_in = (COLLAR_R_IN ** 2 - (TIE_X + TIE_W / 2) ** 2) ** 0.5 - 1
    y_out = (COLLAR_R_OUT ** 2 - xi ** 2) ** 0.5 + 1
    for sx_ in (1, -1):
        for sy_ in (1, -1):
            x = sx_ * TIE_X
            part -= box(x - TIE_W / 2, y_in if sy_ > 0 else -y_out, t - 0.01, TIE_W, y_out - y_in, TIE_TUNNEL_H)
            part -= box(x - TIE_W / 2, TIE_Y_IN if sy_ > 0 else -TIE_Y_OUT, -1,
                        TIE_W, TIE_Y_OUT - TIE_Y_IN, t + 2)
    print(f"  collar {2 * COLLAR_R_IN:.1f} mm inside, top {COLLAR_TOP:.1f} mm above the floor; "
          f"stem foot (dia {2 * FOOT2_R:.1f}) sits {COLLAR_TOP - (t + HORN_TOP_ABOVE_PLATE):.1f} mm inside it")
    return part


def horn_recess(z_open, depth, open_up):
    """Double-arm horn shape (+ screw-head hole), lying along X, centred on the axis.
    open_up=True: recess goes down from z_open; False: goes up from z_open."""
    L, W = HORN_LEN + 2 * FIT, HORN_W + FIT
    z0 = z_open - depth if open_up else z_open - 1
    cut = box(-L / 2, -W / 2, z0, L, W, depth + 1)
    hz = z0 - HORN_SCREW_EXTRA if open_up else z0
    cut += Pos(0, 0, hz) * Cylinder(HORN_HUB_CLEAR / 2, depth + 1 + HORN_SCREW_EXTRA, align=CEN)
    return cut


def _head_cuts(oled_y=OLED_Y):
    """Everything removed from the face: OLED window + pocket, horn slot."""
    OLED_Y = oled_y  # noqa: N806 (same names as the constants, so head_v1 is unchanged)
    pw, ph = OLED_POCKET
    bw, bh = OLED_BOARD[:2]
    ww, wh = bw - 2 * OLED_LEDGE, bh - 2 * OLED_LEDGE
    cuts = box(-ww / 2, OLED_Y - wh / 2, -1, ww, wh, HEAD_T + 2)                 # window, through
    cuts += box(-pw / 2, OLED_Y - ph / 2, FRONT_T, pw, ph, HEAD_T)               # board pocket, open at back
    behind = FRONT_T + OLED_PCB_T                                                # Qwiic socket room, behind the board
    cuts += box(-pw / 2, OLED_Y - ph / 2 - QWIIC_OUT, behind, pw, ph, HEAD_T)
    cuts += horn_recess(HEAD_T, HORN_T + FIT, open_up=True)
    return cuts


def head_v1(petals=True):
    part = Cylinder(HEAD_R, HEAD_T, align=CEN)
    if petals:
        step = 360 / PETALS
        for length, width, r_mid, off in PETAL_RINGS:
            for i in range(PETALS):
                a = (i + off) * step
                part += extrude(Rot(0, 0, a) * Pos(r_mid, 0) * Ellipse(length / 2, width / 2), amount=PETAL_T)
    part -= _head_cuts()
    # sanity: the horn slot must not run into the OLED pocket
    gap = (OLED_Y - OLED_POCKET[1] / 2 - QWIIC_OUT) - (HORN_W + FIT) / 2
    print(f"  wall between horn slot and OLED/Qwiic pocket: {gap:.1f} mm")
    return part


def head_fit_test():
    """Centre of the face only (no petals): check OLED fit and horn fit in ~20 min."""
    y0 = -(HORN_W / 2) - 5
    crop = box(-27, y0, 0, 54, OLED_Y + OLED_POCKET[1] / 2 + 3 - y0, HEAD_T)
    return head_v1(petals=False) & crop


# --- head_v2 (2026-12-02): smaller and lighter; every hole the same size as head_v1 ----------
HEAD2_R = 35             # disc: smallest that keeps 2 mm round the 45 mm OLED (head_v1: 42)
HEAD2_OLED_Y = 17        # OLED 3 mm nearer the centre so it fits (head_v1: 20)
HEAD2_THIN = 4           # disc thickness away from the holes (full HEAD_T = 10 only round them)
HEAD2_HUB_MARGIN = 2.5   # full-thickness material round the OLED / Qwiic / horn cuts
HEAD2_PETAL_T = 2.4      # head_v1: 3
HEAD2_PETAL_RINGS = ((24, 12, 38, 0.0), (20, 10, 37, 0.5))   # tips at 50 / 47 mm (head_v1: 80)


def head_v2(petals=True):
    """head_v1, smaller and lighter: Ø100 over the petals (was 160), disc Ø70 (was 84), the disc
    only 4 mm thick except a hub round the holes; OLED window/pocket, Qwiic room and horn slot
    are the same size as head_v1. Print face down, like head_v1."""
    pw, ph = OLED_POCKET
    m = HEAD2_HUB_MARGIN
    hub_y0 = -(HORN_W + FIT) / 2 - HORN_SCREW_EXTRA - m        # below the horn slot
    hub_y1 = HEAD2_OLED_Y + ph / 2 + m                          # above the OLED pocket
    hub_x = max(pw / 2, (HORN_LEN + 2 * FIT) / 2) + m
    part = Cylinder(HEAD2_R, HEAD2_THIN, align=CEN)
    part += Cylinder(HEAD2_R, HEAD_T, align=CEN) & box(-hub_x, hub_y0, 0, 2 * hub_x, hub_y1 - hub_y0, HEAD_T)
    if petals:
        step = 360 / PETALS
        for length, width, r_mid, off in HEAD2_PETAL_RINGS:
            for i in range(PETALS):
                a = (i + off) * step
                part += extrude(Rot(0, 0, a) * Pos(r_mid, 0) * Ellipse(length / 2, width / 2), amount=HEAD2_PETAL_T)
    part -= _head_cuts(HEAD2_OLED_Y)
    corner = ((pw / 2) ** 2 + (HEAD2_OLED_Y + ph / 2) ** 2) ** 0.5
    gap = (HEAD2_OLED_Y - ph / 2 - QWIIC_OUT) - (HORN_W + FIT) / 2
    tips = max(r + l / 2 for l, w, r, o in HEAD2_PETAL_RINGS)
    print(f"  disc wall at the OLED corners: {HEAD2_R - corner:.1f} mm; horn slot <-> Qwiic room: {gap:.1f} mm; "
          f"petal tips at {tips:.0f} mm")
    return part


PARTS = {"stem_v1": stem_v1, "head_v1": head_v1, "head_fit_test": head_fit_test,
         "stem_v2": stem_v2, "base_v2": base_v2, "head_v2": head_v2}

if __name__ == "__main__":
    names = sys.argv[1:] or list(PARTS)
    (HERE / "step").mkdir(exist_ok=True)
    for name in names:
        print(f"[v1] {name}")
        part = PARTS[name]()
        bb = part.bounding_box()
        print(f"  {bb.size.X:.1f} x {bb.size.Y:.1f} x {bb.size.Z:.1f} mm, {len(part.solids())} solid, "
              f"valid={part.is_valid}, volume={part.volume:.0f} mm3")
        export_step(part, str(HERE / "step" / f"{name}.step"))
        export_stl(part, str(HERE / "stl" / f"{name}.stl"), tolerance=0.01, angular_tolerance=0.1)
