"""Calibration prints. Print these first; they decide FIT / PRESS in params.py."""

import params as P
from lib import box, cyl, diff, union

CLEARANCES = [0.1, 0.2, 0.3, 0.4, 0.5]
PEG_D = 8.0


def coupon_plate():
    """Holes for the test peg (one per clearance), PCB slots, and a crush-rib hole.

    Labels are raised dots: 1 dot = 0.1 mm clearance ... 5 dots = 0.5 mm.
    The crush-rib hole (far right) is marked with a bar.
    """
    w, d, t = 112, 46, 4
    plate = box(0, 0, 0, w, d, t, "coupon_plate")
    cuts, adds = [], []
    for i, c in enumerate(CLEARANCES):
        x = 12 + i * 20
        cuts.append(cyl(x, 32, -1, (PEG_D + c) / 2, t + 2))
        for k in range(i + 1):                       # i+1 dots between hole and slot
            adds.append(cyl(x - 6 + k * 3, 22, t - 0.2, 0.9, 0.8, seg=20))
        # PCB slot: board thickness + clearance, 3 mm deep, 14 mm long
        sw = P.PCB_T + c
        cuts.append(box(x - sw / 2, 3, 1, sw, 14, t))
    # crush-rib hole: 0.6 mm oversize hole + 3 ribs reaching 0.25 mm into the peg
    hx, hy, hr = 104, 32, (PEG_D + 0.6) / 2
    cuts.append(cyl(hx, hy, -1, hr, t + 2))
    adds.append(box(hx - 4, 21.2, t - 0.2, 8, 1.6, 0.8))   # bar = rib hole
    diff(plate, *cuts)
    import math
    tip = PEG_D / 2 - 0.25
    rib_r = 0.6
    for k in range(3):
        a = math.radians(90 + k * 120)
        adds.append(cyl(hx + math.cos(a) * (tip + rib_r), hy + math.sin(a) * (tip + rib_r),
                        0, rib_r, t, seg=16))
    union(plate, *adds)
    return plate


def coupon_peg():
    """Peg (8.00 mm) on a flat handle, and a 1.6 mm 'fake PCB' tab for the slots."""
    handle = box(0, 0, 0, 30, 14, 3, "coupon_peg")
    peg = cyl(8, 7, 3, PEG_D / 2, 10)
    pcb = box(16, 1, 3, 12, P.PCB_T, 8)      # stands up like a board edge
    union(handle, peg, pcb)
    return handle


def servo_pocket_test():
    """Two MG90S pockets (clearance 0.2 and 0.4). The tabs rest on the top face."""
    bx, by = P.SERVO_BODY
    pockets = [0.2, 0.4]
    wall = 4
    depth = P.SERVO_TAB_Z
    cell = bx + 0.4 + 2 * wall
    blk = box(0, 0, 0, cell * 2 - wall, by + 0.4 + 2 * wall, depth, "servo_pocket_test")
    cuts, marks = [], []
    for i, c in enumerate(pockets):
        x0 = wall + i * (cell - wall) + (0.4 - c) / 2
        y0 = wall + (0.4 - c) / 2
        cuts.append(box(x0, y0, 2, bx + c, by + c, depth))           # 2 mm floor
        # wire slot on the outer short end, from 3 mm up to the top
        sx = x0 - wall - 0.5 if i == 0 else x0 + bx + c - 0.5
        cuts.append(box(sx, y0 + (by + c) / 2 - 2.5, 3, wall + 1, 5, depth))
        # 1 dot = 0.2 mm pocket, 2 dots = 0.4 mm pocket (on the front wall top)
        for k in range(i + 1):
            marks.append(cyl(x0 + 5 + k * 4, wall / 2, depth, 1.0, 0.6, seg=24))
    diff(blk, *cuts)
    union(blk, *marks)
    return blk
