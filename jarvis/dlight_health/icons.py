"""Little food pictures for the health station, drawn with Pillow (no image files).

draw(d, key, cx, cy, s, fade=1.0): the icon for `key` centred on (cx, cy), about s pixels
wide. fade < 1 blends it toward the background (the carousel's side items).
"""

from __future__ import annotations

import math

from dlight_rhythm.render import BG, mix

WHITE = (250, 246, 236)
SALMON = (247, 140, 92)
SALMON_D = (222, 104, 64)
SILVER = (176, 190, 200)
SILVER_D = (120, 138, 150)
TROUT = (150, 176, 140)
PINK = (238, 128, 150)
BROWN = (160, 100, 60)
BROWN_D = (120, 72, 40)
CREAM = (240, 224, 190)
BLUE = (80, 140, 220)
GREEN = (100, 180, 90)
YELLOW = (250, 200, 60)
GOLD = (245, 184, 46)
GREY = (150, 150, 160)
INKD = (40, 30, 20)


def _c(col, fade):
    return mix(BG, col, fade)


def _fish(d, cx, cy, w, h, body, belly, fade, stripe=None):
    d.ellipse((cx - w / 2, cy - h / 2, cx + w * 0.3, cy + h / 2), fill=_c(body, fade))
    d.chord((cx - w / 2, cy - h / 2, cx + w * 0.3, cy + h / 2), 20, 160, fill=_c(belly, fade))
    d.polygon([(cx + w * 0.22, cy), (cx + w / 2, cy - h * 0.45), (cx + w / 2, cy + h * 0.45)], fill=_c(body, fade))
    if stripe:
        d.line((cx - w * 0.35, cy, cx + w * 0.2, cy), fill=_c(stripe, fade), width=max(1, int(h / 7)))
    e = max(1.5, h / 9)
    d.ellipse((cx - w * 0.36 - e, cy - h * 0.12 - e, cx - w * 0.36 + e, cy - h * 0.12 + e), fill=_c(INKD, fade))


def salmon(d, cx, cy, s, fade):
    w, h = s, s * 0.62
    pts = [(cx - w / 2, cy - h * 0.1), (cx - w * 0.2, cy - h / 2), (cx + w / 2, cy - h * 0.3),
           (cx + w * 0.4, cy + h / 2), (cx - w * 0.35, cy + h * 0.4)]
    d.polygon(pts, fill=_c(SALMON, fade))
    for k in (-0.25, 0.0, 0.25):                          # the white stripes of a fillet
        x = cx + k * w
        d.line((x - w * 0.08, cy - h * 0.35, x + w * 0.1, cy + h * 0.35), fill=_c(WHITE, fade * 0.8),
               width=max(1, int(s / 16)))
    d.line(pts + [pts[0]], fill=_c(SALMON_D, fade), width=max(1, int(s / 20)))


def trout(d, cx, cy, s, fade):
    _fish(d, cx, cy, s, s * 0.5, TROUT, SILVER, fade, stripe=PINK)


def sardines(d, cx, cy, s, fade):
    _fish(d, cx - s * 0.05, cy - s * 0.17, s * 0.8, s * 0.3, SILVER_D, SILVER, fade)
    _fish(d, cx + s * 0.08, cy + s * 0.17, s * 0.8, s * 0.3, SILVER_D, SILVER, fade)


def mushrooms(d, cx, cy, s, fade):
    d.rounded_rectangle((cx - s * 0.13, cy - s * 0.05, cx + s * 0.13, cy + s * 0.42), radius=s * 0.08,
                        fill=_c(CREAM, fade))
    d.pieslice((cx - s / 2, cy - s * 0.45, cx + s / 2, cy + s * 0.25), 180, 360, fill=_c(BROWN, fade))
    for dx, dy, r in ((-0.22, -0.18, 0.06), (0.05, -0.3, 0.05), (0.25, -0.15, 0.05)):
        d.ellipse((cx + (dx - r) * s, cy + (dy - r) * s, cx + (dx + r) * s, cy + (dy + r) * s),
                  fill=_c(CREAM, fade))
    for k in range(3):                                    # "UV": three little rays
        a = math.radians(-60 + 30 * k)
        x0, y0 = cx + s * 0.46 * math.cos(a), cy - s * 0.1 + s * 0.46 * math.sin(a)
        d.line((x0, y0, x0 + s * 0.12 * math.cos(a), y0 + s * 0.12 * math.sin(a)), fill=_c(GOLD, fade),
               width=max(1, int(s / 18)))


def _carton(d, cx, cy, s, band, fade, leaf=False):
    w, h = s * 0.5, s * 0.72
    x0, y0 = cx - w / 2, cy - h / 2 + s * 0.12
    d.polygon([(x0, y0), (cx, y0 - s * 0.2), (x0 + w, y0)], fill=_c(WHITE, fade))
    d.rectangle((cx - w * 0.15, y0 - s * 0.28, cx + w * 0.15, y0 - s * 0.18), fill=_c(WHITE, fade))
    d.rectangle((x0, y0, x0 + w, y0 + h), fill=_c(WHITE, fade))
    d.rectangle((x0, y0 + h * 0.35, x0 + w, y0 + h * 0.75), fill=_c(band, fade))
    if leaf:
        d.ellipse((cx - w * 0.22, y0 + h * 0.42, cx + w * 0.22, y0 + h * 0.68), fill=_c(WHITE, fade))
    else:
        d.ellipse((cx - w * 0.12, y0 + h * 0.46, cx + w * 0.12, y0 + h * 0.64), fill=_c(WHITE, fade))


def milk(d, cx, cy, s, fade):
    _carton(d, cx, cy, s, BLUE, fade)


def plant_milk(d, cx, cy, s, fade):
    _carton(d, cx, cy, s, GREEN, fade, leaf=True)


def cereal(d, cx, cy, s, fade):
    for dx, dy in ((-0.2, -0.05), (0.0, -0.12), (0.2, -0.04), (-0.08, 0.02), (0.12, 0.0)):
        d.ellipse((cx + (dx - 0.1) * s, cy + (dy - 0.07) * s, cx + (dx + 0.1) * s, cy + (dy + 0.07) * s),
                  fill=_c(YELLOW, fade))
    d.chord((cx - s / 2, cy - s * 0.3, cx + s / 2, cy + s * 0.42), 0, 180, fill=_c(BLUE, fade))
    d.line((cx - s * 0.5, cy + s * 0.06, cx + s * 0.5, cy + s * 0.06), fill=_c(WHITE, fade), width=max(1, int(s / 16)))


def egg(d, cx, cy, s, fade):
    pts = []
    for k in range(18):                                   # a wobbly fried-egg white
        a = 2 * math.pi * k / 18
        r = s * (0.44 + 0.05 * math.sin(3 * a))
        pts.append((cx + r * math.cos(a), cy + r * 0.82 * math.sin(a)))
    d.polygon(pts, fill=_c(WHITE, fade))
    d.ellipse((cx - s * 0.17, cy - s * 0.17, cx + s * 0.17, cy + s * 0.17), fill=_c(YELLOW, fade))
    d.ellipse((cx - s * 0.08, cy - s * 0.12, cx - s * 0.01, cy - s * 0.05), fill=_c(WHITE, fade * 0.7))


def tuna(d, cx, cy, s, fade):
    w, h = s * 0.8, s * 0.5
    d.ellipse((cx - w / 2, cy - h / 2 - s * 0.08, cx + w / 2, cy - h / 2 + s * 0.08), fill=_c(GREY, fade))
    d.rectangle((cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2), fill=_c(BLUE, fade))
    d.ellipse((cx - w / 2, cy + h / 2 - s * 0.08, cx + w / 2, cy + h / 2 + s * 0.08), fill=_c(BLUE, fade))
    _fish(d, cx, cy, w * 0.6, h * 0.45, SILVER, WHITE, fade)


def supplement(d, cx, cy, s, fade, angle=-35):
    a = math.radians(angle)
    ux, uy = math.cos(a), math.sin(a)
    r, half = s * 0.2, s * 0.3
    for col, sign in ((YELLOW, -1), (WHITE, 1)):
        x1, y1 = cx + sign * ux * half, cy + sign * uy * half
        d.line((cx, cy, x1, y1), fill=_c(col, fade), width=int(2 * r))
        d.ellipse((x1 - r, y1 - r, x1 + r, y1 + r), fill=_c(col, fade))
    d.ellipse((cx - r * 0.5, cy - r * 0.5 - r * 0.3, cx - r * 0.1, cy - r * 0.3), fill=_c(WHITE, fade * 0.6))


def done(d, cx, cy, s, fade):
    d.ellipse((cx - s * 0.42, cy - s * 0.42, cx + s * 0.42, cy + s * 0.42), fill=_c(GREEN, fade))
    d.line((cx - s * 0.2, cy, cx - s * 0.05, cy + s * 0.16, cx + s * 0.22, cy - s * 0.15),
           fill=_c(WHITE, fade), width=max(2, int(s / 9)), joint="curve")


def undo(d, cx, cy, s, fade):
    r = s * 0.32
    d.arc((cx - r, cy - r, cx + r, cy + r), 200, 470, fill=_c(SALMON, fade), width=max(2, int(s / 9)))
    x, y = cx - r * 0.94, cy - r * 0.34
    d.polygon([(x - s * 0.14, y - s * 0.02), (x + s * 0.12, y - s * 0.05), (x, y + s * 0.18)], fill=_c(SALMON, fade))


def sun(d, cx, cy, s, fade, t=0.0):
    for k in range(10):
        a = 2 * math.pi * k / 10 + t * 0.6
        r0, r1 = s * 0.32, s * (0.47 + 0.04 * math.sin(t * 4 + k))
        d.line((cx + r0 * math.cos(a), cy + r0 * math.sin(a), cx + r1 * math.cos(a), cy + r1 * math.sin(a)),
               fill=_c(GOLD, fade), width=max(1, int(s / 14)))
    d.ellipse((cx - s * 0.26, cy - s * 0.26, cx + s * 0.26, cy + s * 0.26), fill=_c(YELLOW, fade))


ICONS = {"salmon": salmon, "trout": trout, "sardines": sardines, "mushrooms": mushrooms, "milk": milk,
         "plant_milk": plant_milk, "cereal": cereal, "egg": egg, "tuna": tuna, "supplement": supplement,
         "done": done, "undo": undo}


def draw(d, key, cx, cy, s, fade=1.0):
    ICONS.get(key, done)(d, cx, cy, s, max(0.0, min(1.0, fade)))
