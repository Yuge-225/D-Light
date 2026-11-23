"""Full-size look-alike sunflower (v0 mock-up).

Purpose: print the whole outer shape first, hold it, put the hardware next to /
inside it, and decide where to cut openings. No hardware features yet except a
hollow pot (so the Pi + speaker can be test-fitted inside) and simple peg joints.

Assembled height ~285 mm. 5 prints, all of which fit together on one X1C plate
(see PLATE):

    pot     hollow, printed upside down (top on the bed), no supports
    stem    round rod, printed standing up
    neck    block joining the vertical stem to the head's back
    head    seed disc + two rings of petals, printed back-down
    dowel   short pin, head <-> neck

Every function returns the part in PRINT orientation, sitting on z = 0.
`placements()` says where each part goes in the assembled flower.
"""

import math

import bmesh
import lib
from params import FIT

# --- Mock-up dimensions (mm) ------------------------------------------------
POT_H = 95             # Pi case 43 + speaker 33 stacked, plus room
POT_R_BOTTOM = 56      # inner floor still clears the Pi case diagonal (103)
POT_R_TOP = 63
POT_RIM_R = 67           # thicker band round the top edge
POT_RIM_H = 10
POT_WALL = 2.4

STEM_D = 20
STEM_L = 130
STEM_IN_POT = 22         # how deep the stem goes into the pot socket
STEM_IN_NECK = 20

NECK_D = 32
NECK_H = 45
NECK_PIN_Z = 28          # height of the head pin above the neck's bottom

PIN_D = 12
PIN_L = 24               # half in the head, half in the neck

HEAD_DISC_R = 42         # seed disc (OLED 45 mm wide fits inside)
HEAD_DISC_H = 14
HEAD_DOME_R = 33
HEAD_DOME_H = 6
PETALS = 18
PETAL_T = 3


def _flip_z(o):
    """Mirror a part upside down and set it back on z = 0 (for printing)."""
    for v in o.data.vertices:
        v.co.z = -v.co.z
    bm = bmesh.new()
    bm.from_mesh(o.data)
    bmesh.ops.reverse_faces(bm, faces=bm.faces)   # mirroring turns faces inside out
    bm.to_mesh(o.data)
    bm.free()
    zmin = min(v.co.z for v in o.data.vertices)
    return lib.move(o, dz=-zmin)


def _ellipse(cx, cy, z, length, width, h, angle_deg, name="petal"):
    """Flat elliptical slab, long axis pointing at angle_deg, centred at (cx, cy)."""
    o = lib.cyl(0, 0, z, 1.0, h, seg=40, name=name)
    for v in o.data.vertices:
        v.co.x *= length / 2
        v.co.y *= width / 2
    lib.rotate_z(o, angle_deg)
    return lib.move(o, dx=cx, dy=cy)


def pot():
    """Hollow tapered pot, open bottom. Modelled upright, exported upside down."""
    shell = lib.cyl(0, 0, 0, POT_R_BOTTOM, POT_H, seg=96, r2=POT_R_TOP, name="pot")
    rim = lib.cyl(0, 0, POT_H - POT_RIM_H, POT_RIM_R, POT_RIM_H, seg=96)
    lib.union(shell, rim)
    # hollow it: inner cone stops one wall below the top, so the top stays closed
    inner_h = POT_H - POT_WALL
    slope = (POT_R_TOP - POT_R_BOTTOM) / POT_H
    hollow = lib.cyl(0, 0, -1, POT_R_BOTTOM - POT_WALL - slope, inner_h + 1, seg=96,
                     r2=POT_R_BOTTOM - POT_WALL + slope * inner_h)
    lib.diff(shell, hollow)
    # stem socket: a tube hanging under the top, closed at its lower end
    sock_len = STEM_IN_POT + 2
    tube = lib.cyl(0, 0, POT_H - sock_len - 2, STEM_D / 2 + 5, sock_len + 2)
    lib.union(shell, tube)
    hole = lib.cyl(0, 0, POT_H - STEM_IN_POT, STEM_D / 2 + FIT / 2, STEM_IN_POT + 1)
    lib.diff(shell, hole)
    return _flip_z(shell)


def stem():
    return lib.cyl(0, 0, 0, STEM_D / 2, STEM_L, seg=64, name="stem")


def neck():
    """Upright block: stem goes into its bottom, the pin into its front (-Y) side."""
    o = lib.cyl(0, 0, 0, NECK_D / 2, NECK_H, seg=64, name="neck")
    stem_hole = lib.cyl(0, 0, -1, STEM_D / 2 + FIT / 2, STEM_IN_NECK + 1)
    lib.diff(o, stem_hole)
    # horizontal pin hole: a cylinder laid along Y
    depth = PIN_L / 2 + 2
    pin_hole = lib.cyl(0, 0, 0, PIN_D / 2 + FIT / 2, depth + 1, seg=48)
    for v in pin_hole.data.vertices:          # stand it on its side: Z -> -Y
        v.co.y, v.co.z = -v.co.z, v.co.y
    lib.move(pin_hole, dy=-NECK_D / 2 + depth, dz=NECK_PIN_Z)
    lib.diff(o, pin_hole)
    return o


def head():
    """Petals + seed disc, back face on the bed, face (+Z) up."""
    o = lib.cyl(0, 0, 0, HEAD_DISC_R, HEAD_DISC_H, seg=96, name="head")
    dome = lib.cyl(0, 0, HEAD_DISC_H, HEAD_DISC_R, HEAD_DOME_H, seg=96, r2=HEAD_DOME_R)
    lib.union(o, dome)
    # back ring of long petals, front ring of shorter ones offset by half a step
    step = 360 / PETALS
    for i in range(PETALS):
        for ring, (length, width, r_mid, z, off) in enumerate((
                (44, 19, 52, 0, 0.0),
                (38, 17, 48, PETAL_T - 1, step / 2))):
            a = i * step + off
            cx, cy = r_mid * math.cos(math.radians(a)), r_mid * math.sin(math.radians(a))
            lib.union(o, _ellipse(cx, cy, z, length, width, PETAL_T, a))
    pin_hole = lib.cyl(0, 0, -1, PIN_D / 2 + FIT / 2, PIN_L / 2 + 1)
    lib.diff(o, pin_hole)
    return o


def dowel():
    return lib.cyl(0, 0, 0, PIN_D / 2, PIN_L, seg=48, name="dowel")


# --- Assembly (for the preview picture only) ----------------------------------
def head_centre_z():
    stem_top = POT_H - STEM_IN_POT + STEM_L
    return stem_top - STEM_IN_NECK + NECK_PIN_Z


def place(name, o):
    """Move a print-orientation part into its assembled position."""
    if name == "pot":
        _flip_z(o)                              # back to upright
    elif name == "stem":
        lib.move(o, dz=POT_H - STEM_IN_POT)
    elif name == "neck":
        lib.move(o, dz=POT_H - STEM_IN_POT + STEM_L - STEM_IN_NECK)
    elif name in ("head", "dowel"):
        # stand the part up: its +Z (face / pin axis) turns to -Y (front)
        for v in o.data.vertices:
            v.co.y, v.co.z = -v.co.z, v.co.y
        y0 = -NECK_D / 2 if name == "head" else -NECK_D / 2 + PIN_L / 2
        lib.move(o, dy=y0, dz=head_centre_z())
    return o


# --- One-plate layout (X1C bed 256 x 256): part centre (x, y) ---------------
# pot and head sit in opposite corners, the small parts in the two free corners
PLATE = {
    "pot": (72, 72),
    "head": (178, 178),
    "stem": (28, 228),
    "neck": (222, 34),
    "dowel": (72, 228),
}
