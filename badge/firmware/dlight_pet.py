# D-Light badge: the little pixel sunflower on the status screen.
#
# Pure Python (runs in CircuitPython and in CPython for tests): pixels() says which
# grid cells get which palette colour for one animation frame; draw() puts them in a
# displayio Bitmap. The sunflower grows with today's bright minutes toward the promise.
#
#   progress < 0.35   drooping bud, dim petals, sad face, no sway
#   0.35 .. 1         standing taller, swaying, plain face
#   >= 1              full bloom, smile, little jumps and sparkles ("promise kept")
#   bright_now        a sun with turning rays in the corner (you are in bright light now)

import math

W, H = 27, 34  # grid cells; drawn at SCALE screen pixels each (27 x 5 = 135 = screen width)
SCALE = 5

# palette indices
BG, PETAL, PETAL_DIM, SEED, STEM, POT, SUN, LIGHT, SPARK = range(9)
COLOURS = (0x000000, 0xFFC928, 0x9C8A3C, 0x6B4A1F, 0x4F9A2C, 0x3B8FD1, 0xFF9D1C, 0xFFE9A8, 0xFFFFFF)

DROOP = 0.35


def _disc(out, cx, cy, r, c):
    for y in range(int(cy - r) - 1, int(cy + r) + 2):
        for x in range(int(cx - r) - 1, int(cx + r) + 2):
            if (x - cx) * (x - cx) + (y - cy) * (y - cy) <= r * r:
                out[(x, y)] = c


def pixels(progress, frame, bright_now=False):
    """{(x, y): colour} for one frame. progress = today's bright minutes / promise (0..)."""
    p = max(0.0, progress)
    full = p >= 1.0
    out = {}
    # pot (bottom)
    for y in range(29, 34):
        inset = (y - 29) // 2
        for x in range(7 + inset, 20 - inset):
            out[(x, y)] = POT
    for x in range(6, 21):
        out[(x, 28)] = POT
    # jump when the promise is kept: a little hop every 8 frames
    hop = 1 if full and frame % 8 in (1, 2) else 0
    # stem: taller with progress, bent over while drooping
    lift = min(1.0, p)
    top = 27 - (6 + int(round(lift * 12))) - hop      # 9..21 cells above the pot
    bend = max(0.0, DROOP - lift) / DROOP              # 1 = fully drooped
    sway = 0
    if lift >= DROOP:
        amp = 2 if full else 1
        sway = int(round(amp * math.sin(frame * 0.6)))
    hx, hy = 13, top
    for y in range(27, top - 1, -1):
        k = (27 - y) / max(1, 27 - top)
        x = 13 + int(round(bend * 5 * k * k + sway * k))
        out[(x, y)] = STEM
        hx, hy = x, y
    # leaves
    for (x, y) in ((12, 24), (11, 23), (14, 21), (15, 20)):
        if y >= top:
            out[(x, y)] = STEM
    # head
    r = 3.6 + 1.6 * lift
    cx = hx + int(round(bend * 2))
    cy = max(int(r) + 1, hy - int(r) + int(round(bend * 4)))   # never above the top edge
    _disc(out, cx, cy, r, PETAL if lift >= DROOP else PETAL_DIM)
    _disc(out, cx, cy, r * 0.55, SEED)
    # face
    blink = frame % 14 == 13
    if blink or bend >= 0.99:
        out[(cx - 1, cy - 1)] = LIGHT
        out[(cx + 1, cy - 1)] = LIGHT
    else:
        out[(cx - 1, cy - 1)] = SEED if full else LIGHT
        out[(cx + 1, cy - 1)] = SEED if full else LIGHT
        if full:                                   # ^ ^ eyes on a light patch
            out[(cx - 1, cy - 2)] = LIGHT
            out[(cx + 1, cy - 2)] = LIGHT
    if full:                                       # smile
        for dx in (-1, 0, 1):
            out[(cx + dx, cy + 1)] = LIGHT
        out[(cx - 2, cy)] = LIGHT
        out[(cx + 2, cy)] = LIGHT
    elif lift < DROOP:                             # frown
        out[(cx, cy + 1)] = LIGHT
        out[(cx - 1, cy + 2)] = LIGHT
        out[(cx + 1, cy + 2)] = LIGHT
    else:
        out[(cx, cy + 1)] = LIGHT
    # sparkles round a kept promise
    if full:
        for i, (sx, sy) in enumerate(((24, 4), (23, 13), (3, 14), (24, 22), (3, 23))):
            if (frame + i) % 3 == 0:
                out[(sx, sy)] = SPARK
                out[(sx - 1, sy)] = out[(sx + 1, sy)] = SPARK
                out[(sx, sy - 1)] = out[(sx, sy + 1)] = SPARK
    # sun in bright light now, rays turn every frame
    if bright_now:
        sx, sy = 4, 4                              # top left, clear of the head
        _disc(out, sx, sy, 1.8, SUN)
        rays = ((0, -4), (4, 0), (0, 4), (-4, 0)) if frame % 2 == 0 else ((3, -3), (3, 3), (-3, 3), (-3, -3))
        for dx, dy in rays:
            out[(sx + dx, sy + dy)] = SUN
    return {k: v for k, v in out.items() if 0 <= k[0] < W and 0 <= k[1] < H}


def mood(progress):
    """A short line under the flower (10 characters fit at scale 2)."""
    if progress >= 1.0:
        return "kept it!"
    if progress >= DROOP:
        return "growing..."
    return "need sun"


_last = [None, {}]  # [bitmap, cells drawn last frame]


def draw(bitmap, progress, frame, bright_now=False):
    """Paint one frame into a W x H displayio.Bitmap (only the cells that changed)."""
    new = pixels(progress, frame, bright_now)
    if _last[0] is not bitmap:
        bitmap.fill(BG)
        _last[0], _last[1] = bitmap, {}
    prev = _last[1]
    for k in prev:
        if k not in new:
            bitmap[k[0], k[1]] = BG
    for k, c in new.items():
        if prev.get(k) != c:
            bitmap[k[0], k[1]] = c
    _last[1] = new


def transfer_pixels(frame, progress):
    """'Sending sunlight': little suns fall toward the USB plug at the bottom of the
    screen (the badge hangs USB end down, into the flower's cable)."""
    out = {}
    # plug at the bottom centre
    for y in range(29, 34):
        for x in range(11, 16):
            out[(x, y)] = LIGHT if y >= 31 else SEED
    # cable fill: rises with progress
    for y in range(0, int(round(4 * min(1.0, progress)))):
        out[(13, 33 - y)] = SUN
    # falling suns, drifting to the plug
    for i, x0 in enumerate((4, 9, 17, 22, 13)):
        y = (frame * 2 + i * 7) % 28
        x = x0 + (13 - x0) * y / 28.0
        _disc(out, x, y, 1.3, SUN)
    return {k: v for k, v in out.items() if 0 <= k[0] < W and 0 <= k[1] < H}


def draw_transfer(bitmap, frame, progress):
    """Paint one 'sending' frame (same change-only drawing as draw())."""
    new = transfer_pixels(frame, progress)
    if _last[0] is not bitmap:
        bitmap.fill(BG)
        _last[0], _last[1] = bitmap, {}
    prev = _last[1]
    for k in prev:
        if k not in new:
            bitmap[k[0], k[1]] = BG
    for k, c in new.items():
        if prev.get(k) != c:
            bitmap[k[0], k[1]] = c
    _last[1] = new
