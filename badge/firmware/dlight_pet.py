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
#   level (live)      0..1 from the light right now (level_for(lux)): the sun grows, light
#                     beams reach the flower, it stands up and leans toward the sun, and a
#                     very strong light (a torch) makes it celebrate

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


def level_for(lux):
    """Live light as 0..1 on a log scale: 50 lux 0, 1,000 lux 0.5, 20,000 lux and up 1."""
    if lux <= 50:
        return 0.0
    return min(1.0, math.log(lux / 50.0) / math.log(400.0))


def pixels(progress, frame, bright_now=False, level=None):
    """{(x, y): colour} for one frame. progress = today's bright minutes / promise (0..);
    level = live light 0..1, or None when there is no live reading."""
    p = max(0.0, progress)
    live = level is not None
    full = p >= 1.0 or (live and level >= 0.85)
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
    if live:
        lift = max(lift, level)                        # bright light perks it up right now
    top = 27 - (6 + int(round(lift * 12))) - hop      # 9..21 cells above the pot
    bend = max(0.0, DROOP - lift) / DROOP              # 1 = fully drooped
    sway = 0
    if lift >= DROOP:
        amp = 2 if full else 1
        sway = int(round(amp * math.sin(frame * 0.6)))
    if live and level > 0.3:
        sway -= 1 + int(level > 0.7)                   # lean toward the sun (top left)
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
    # live light: a sun that grows with the light, and beams falling on the flower
    if live and level > 0.05:
        sx, sy = 4, 4
        sr = 1.0 + 1.6 * level
        _disc(out, sx, sy, sr, SUN)
        long_ = int(round(sr + 1.5 + 2 * level))      # longer rays in stronger light
        straight = ((0, -1), (1, 0), (0, 1), (-1, 0))
        diagonal = ((1, -1), (1, 1), (-1, 1), (-1, -1))
        for dirs, n in ((straight, long_), (diagonal, long_ - 1)) if frame % 2 == 0 else \
                ((diagonal, long_ - 1), (straight, long_ - 2)):
            for dx, dy in dirs:
                for k in range(int(sr) + 2, n + 1):
                    out[(sx + dx * k, sy + dy * k)] = SUN
        if level > 0.4:
            for t in range(3):
                f = ((frame + 3 * t) % 9) / 9.0
                bx = int(round(sx + (cx - sx) * f))
                by = int(round(sy + (cy - sy) * f))
                if (bx - cx) ** 2 + (by - cy) ** 2 > r * r:
                    out[(bx, by)] = LIGHT
    # sun in bright light now, rays turn every frame
    elif bright_now:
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


def draw(bitmap, progress, frame, bright_now=False, level=None):
    """Paint one frame into a W x H displayio.Bitmap (only the cells that changed)."""
    new = pixels(progress, frame, bright_now, level)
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


def _paint(bitmap, new):
    """Change-only drawing shared by every scene (redraws are slow on the badge)."""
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


def absorb_pixels(frame, level=1.0, charge=0.0):
    """'Soaking up sunlight': a big sun at the top pours light drops into a wide-open,
    happy flower. level = live light 0..1 (a brighter light, a bigger sun and faster drops).
    charge = today's sun minutes / the goal: the bar on the left, filled by how much light
    was really taken in (brighter light fills it faster); sparkles once the goal is met."""
    out = {}
    lv = max(0.0, min(1.0, level))
    # pot and stem
    for y in range(29, 34):
        inset = (y - 29) // 2
        for x in range(8 + inset, 19 - inset):
            out[(x, y)] = POT
    for x in range(7, 20):
        out[(x, 28)] = POT
    for y in range(24, 28):
        out[(13, y)] = STEM
    wig = 1 if frame % 4 < 2 else 0                      # the leaves flap: it is delighted
    for (x, y) in ((11, 26 - wig), (10, 25 - wig), (15, 26 - wig), (16, 25 - wig)):
        out[(x, y)] = STEM
    # the flower, petals pulsing as it drinks
    cx, cy = 13, 19
    r = 4.4 + (0.7 if frame % 4 < 2 else 0.0)
    _disc(out, cx, cy, r, PETAL)
    _disc(out, cx, cy, r * 0.55, SEED)
    out[(cx - 1, cy - 1)] = out[(cx + 1, cy - 1)] = LIGHT   # ^ ^
    out[(cx - 2, cy)] = out[(cx + 2, cy)] = LIGHT
    out[(cx, cy + 1)] = LIGHT                               # an "o": slurp
    # the sun, rays turning
    sx, sy = 13, 4
    sr = 2.2 + 1.0 * lv
    _disc(out, sx, sy, sr, SUN)
    n = int(round(sr + 2 + lv))
    dirs = ((1, 0), (-1, 0), (1, 1), (-1, 1)) if frame % 2 == 0 else ((2, 1), (-2, 1), (0, 1), (1, -1))
    for dx, dy in dirs:
        for k in range(int(sr) + 1, n + 1):
            out[(sx + dx * k, sy + dy * k // max(1, abs(dx) if dx else 1))] = SUN
    # drops of light falling from the sun into the flower
    speed = 1 + int(lv > 0.6)
    for i, x0 in enumerate((7, 10, 16, 19)):
        f = ((frame * speed + i * 3) % 10) / 10.0
        x = int(round(x0 + (cx - x0) * f))
        y = int(round(sy + sr + 1 + (cy - r - sy - sr - 1) * f))
        out[(x, y)] = LIGHT
        if f > 0.15:
            out[(x, y - 1)] = SUN
    # the progress bar on the left (two cells wide), the top cell blinking as it fills
    c = max(0.0, min(1.0, charge))
    top = 30 - int(c * 22)
    for y in range(8, 31):
        col = SUN if y > top or (y == top and (c >= 1.0 or frame % 2 == 0)) else PETAL_DIM
        if c >= 1.0:
            col = LIGHT if (y + frame) % 6 == 0 else SUN
        out[(0, y)] = out[(1, y)] = col
    if c >= 1.0 and frame % 4 < 2:
        for (px, py) in ((5, 12), (22, 11), (21, 24), (5, 23)):
            out[(px, py)] = SPARK
            out[(px - 1, py)] = out[(px + 1, py)] = out[(px, py - 1)] = out[(px, py + 1)] = SPARK
    return {k: v for k, v in out.items() if 0 <= k[0] < W and 0 <= k[1] < H}


def draw_absorb(bitmap, frame, level=1.0, charge=0.0):
    _paint(bitmap, absorb_pixels(frame, level, charge))


def transfer_pixels(frame, progress):
    """'Sending sunlight': little suns fall toward the USB plug at the bottom of the
    screen (the badge hangs USB end down, into the flower's cable); a bar fills."""
    out = {}
    # progress bar across the top
    done = int(round(25 * max(0.0, min(1.0, progress))))
    for x in range(1, 26):
        out[(x, 0)] = out[(x, 1)] = SUN if x <= done else PETAL_DIM
    # plug at the bottom centre
    for y in range(29, 34):
        for x in range(11, 16):
            out[(x, y)] = LIGHT if y >= 31 else SEED
    # cable fill: rises with progress
    for y in range(0, int(round(4 * min(1.0, progress)))):
        out[(13, 33 - y)] = SUN
    # falling suns, drifting to the plug
    for i, x0 in enumerate((4, 9, 17, 22, 13)):
        y = 3 + (frame * 2 + i * 7) % 25
        x = x0 + (13 - x0) * y / 28.0
        _disc(out, x, y, 1.3, SUN)
    return {k: v for k, v in out.items() if 0 <= k[0] < W and 0 <= k[1] < H}


def draw_transfer(bitmap, frame, progress):
    """Paint one 'sending' frame (same change-only drawing as draw())."""
    _paint(bitmap, transfer_pixels(frame, progress))
