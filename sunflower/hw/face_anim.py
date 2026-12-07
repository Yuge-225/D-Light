"""Animated faces for the 128 x 32 OLED, in a dramatic anime-hero style ("chuunibyou").

render(face, t, look) draws one frame on a 1-bit PIL image. t = seconds since the face
was shown (each mood has its own little loop), look = -1 (left) .. 1 (right), where
the person is, or None (nobody: the eyes glance around now and then). Frames change
only a few times a second, so the OLED, which shares the I2C bus with the sensors and
servos, is written only when the picture really changes (Face.tick in face.py).

  neutral    brooding hero: sharp eyes, a sealed magic-circle eye that glints now and then
  happy      AWAKENED: star pupils, energy bursting out, a grin with a fang
  love       LIMIT BREAK: burning heart eyes, the words scroll past
  sad        waterfall tears
  sleepy     sealed... recharging (a battery fills, z z Z)
  worried    gloom over the eyes, a menacing aura, sweat
  surprised  lightning, shaking pin-prick pupils, !?
  sulky      one eye shut, one glaring away, a flame of anger, "hmph"
  eat_open / eat_shut   DEVOUR the sunlight: jagged jaws, sun motes sucked in, +1 SUN
  blink      eyes shut
"""

from __future__ import annotations

import math

W, H = 128, 32
EYE_DX = 21                 # eye centre distance from the middle
EYE_Y = 13
MOUTH_Y = 27

MOODS = ("neutral", "happy", "sad", "sleepy", "worried", "surprised", "blink",
         "sulky", "eat_open", "eat_shut", "love")


# ---- timing helpers --------------------------------------------------------------------

def _blinking(t: float, every: float = 3.7, length: float = 0.14) -> bool:
    """Closed for `length` s every `every` s, with a double blink now and then."""
    k = t % every
    if k < length:
        return True
    return int(t // every) % 3 == 2 and length + 0.12 < k < 2 * length + 0.12


def _glance(t: float) -> float:
    """When nobody is there: a look to one side every ~7 s for about a second."""
    k = t % 7.0
    if 4.0 < k < 5.1:
        return -0.7 if int(t // 7.0) % 2 else 0.7
    return 0.0


def _on(t: float, hz: float) -> bool:
    return int(t * hz * 2) % 2 == 0


# ---- parts -----------------------------------------------------------------------------

def _sharp_eye(d, cx, cy, side, open_=1.0):
    """An anime-hero eye: almond, slanted down toward the nose. side -1 = left eye, 1 = right."""
    s = side
    top = round(7 * open_)
    pts = [(cx - 11 * s, cy - top + 2), (cx - 2 * s, cy - top - 1), (cx + 11 * s, cy - top + 4),
           (cx + 9 * s, cy + 4), (cx - 8 * s, cy + 5)]
    d.polygon(pts, fill=1)
    return pts


def _brow(d, cx, cy, side, angle=3, lift=0):
    """Thick brow, low at the nose end (determined). angle < 0 raises the nose end (worried)."""
    s = side
    d.line((cx - 11 * s, cy - 10 - lift - angle, cx + 10 * s, cy - 10 - lift + angle), fill=1, width=2)


def _slit(d, cx, cy, dx=0):
    d.rectangle((cx + dx - 1, cy - 5, cx + dx + 1, cy + 4), fill=0)


def _magic_eye(d, cx, cy, t, dx=0):
    """The sealed eye: a rune ring with a spinning mark inside the white."""
    x = cx + dx
    d.ellipse((x - 5, cy - 5, x + 5, cy + 5), fill=0)
    d.ellipse((x - 3, cy - 3, x + 3, cy + 3), outline=1)
    a = t * 4.0
    for k in range(3):
        ang = a + k * 2 * math.pi / 3
        d.point((round(x + 4 * math.cos(ang)), round(cy + 4 * math.sin(ang))), fill=1)
    d.point((x, cy), fill=1)


def _star(d, cx, cy, r, fill=0):
    pts = []
    for k in range(10):
        rr = r if k % 2 == 0 else r * 0.45
        a = -math.pi / 2 + k * math.pi / 5
        pts.append((cx + rr * math.cos(a), cy + rr * math.sin(a)))
    d.polygon(pts, fill=fill)


def _glint(d, cx, cy, r):
    """A 4-point flash (the "kira-n" on a hero's eye)."""
    d.line((cx - r, cy, cx + r, cy), fill=1)
    d.line((cx, cy - r, cx, cy + r), fill=1)
    d.line((cx - r // 2, cy - r // 2, cx + r // 2, cy + r // 2), fill=1)
    d.line((cx - r // 2, cy + r // 2, cx + r // 2, cy - r // 2), fill=1)


def _heart(d, cx, cy, s, fill=1):
    r = s / 2
    d.ellipse((cx - s, cy - r - 1, cx, cy + r - 1), fill=fill)
    d.ellipse((cx, cy - r - 1, cx + s, cy + r - 1), fill=fill)
    d.polygon([(cx - s, cy), (cx + s, cy), (cx, cy + s + 1)], fill=fill)


def _flame(d, cx, base, h, t, seed=0.0):
    """A flickering flame tip, `h` px tall, standing on y=base."""
    wob = math.sin(t * 9 + seed) * 2
    d.polygon([(cx - 4, base), (cx - 3, base - h * 0.5), (cx + wob, base - h), (cx + 3, base - h * 0.55),
               (cx + 4, base)], fill=1)
    d.polygon([(cx - 1, base), (cx + wob * 0.5, base - h * 0.5), (cx + 1, base)], fill=0)


def _bolt(d, x, y, s=1):
    d.line([(x, y), (x - 4 * s, y + 7), (x + 1 * s, y + 7), (x - 3 * s, y + 15)], fill=1, width=2)


def _drop(d, x, y, s=2):
    d.polygon([(x, y - s - 2), (x - s, y), (x + s, y)], fill=1)
    d.ellipse((x - s, y - s, x + s, y + s), fill=1)


def _z(d, x, y, size):
    d.line((x, y, x + size, y), fill=1)
    d.line((x + size, y, x, y + size), fill=1)
    d.line((x, y + size, x + size, y + size), fill=1)


def _vein(d, x, y, r):
    """The anger mark: four bent strokes."""
    for dx, dy in ((-1, -1), (1, -1), (-1, 1), (1, 1)):
        d.line((x + dx * 1, y + dy * r, x + dx * r, y + dy * r, x + dx * r, y + dy * 1), fill=1)


def _text(d, xy, s, right=False):
    """Text in Pillow's built-in font (its size differs between versions); right=True ends it
    at the right edge, so it never runs off the screen."""
    x, y = xy
    if right:
        x = W - 1 - round(d.textlength(s))
    d.text((x, y), s, fill=1)


def _burst(d, t, inner=40):
    """Energy lines shooting out to the sides, moving outward."""
    ph = (t * 6) % 1
    cx, cy = W // 2, 15
    for k, ang in enumerate((-160, -175, 170, 155, -20, -5, 10, 25)):
        a = math.radians(ang)
        r0 = inner + ((ph + k * 0.37) % 1) * 18
        r1 = r0 + 6 + (k % 3) * 3
        d.line((cx + r0 * math.cos(a), cy + r0 * math.sin(a) * 0.45,
                cx + r1 * math.cos(a), cy + r1 * math.sin(a) * 0.45), fill=1)


# ---- the faces -------------------------------------------------------------------------

def render(face: str, t: float = 0.0, look: float | None = None, img=None):
    """One frame of `face` at time t (s since it was shown). look: -1..1 or None (nobody)."""
    from PIL import Image, ImageDraw
    if img is None:
        img = Image.new("1", (W, H))
    d = ImageDraw.Draw(img)
    d.rectangle((0, 0, W, H), fill=0)
    cx = W // 2
    gaze = look if look is not None else _glance(t)
    px = round(gaze * 4)                       # pupils move inside the eye
    lx, rx = cx - EYE_DX, cx + EYE_DX
    face = face if face in MOODS else "neutral"

    if face in ("neutral", "blink"):
        shut = face == "blink" or _blinking(t)
        for x, side in ((lx, -1), (rx, 1)):
            _brow(d, x, EYE_Y, side, angle=3)
            if shut:
                d.line((x - 11 * side, EYE_Y + 1, x + 10 * side, EYE_Y + 3), fill=1, width=2)
            else:
                _sharp_eye(d, x, EYE_Y, side)
                if side < 0:
                    _slit(d, x, EYE_Y, px)
                else:
                    _magic_eye(d, x, EYE_Y, t, px)
        d.line((cx - 5, MOUTH_Y, cx + 5, MOUTH_Y - 2), fill=1, width=2)          # smirk
        if face == "neutral" and not shut and (t % 6.0) < 0.5:                 # the sealed eye glints
            _glint(d, rx + 12, EYE_Y - 8, 4 if (t % 6.0) < 0.25 else 2)
        if face == "neutral" and 6.0 < (t % 12.0) < 7.5:                       # a dark murmur
            _text(d, (0, 20), "...", right=True)

    elif face == "happy":                      # AWAKENED
        bob = -1 if _on(t, 2.5) else 0
        for x, side in ((lx, -1), (rx, 1)):
            _brow(d, x, EYE_Y + bob, side, angle=4, lift=1)
            _sharp_eye(d, x, EYE_Y + bob, side)
            _star(d, x + px, EYE_Y + bob, 5 if _on(t, 3) else 4, fill=0)
        d.chord((cx - 10, MOUTH_Y - 8 + bob, cx + 10, MOUTH_Y + 4 + bob), 0, 180, fill=1)
        d.polygon([(cx + 4, MOUTH_Y - 2 + bob), (cx + 8, MOUTH_Y - 2 + bob), (cx + 6, MOUTH_Y + 1 + bob)], fill=0)  # fang
        _burst(d, t, inner=46)
        if (t % 3.0) < 1.6:
            _text(d, (1, 0), "SUN")
            _text(d, (0, 21), "POWER", right=True)

    elif face == "love":                       # LIMIT BREAK
        s = 8 if _on(t, 2) else 9
        for x in (lx, rx):
            _heart(d, x, EYE_Y - 2, s)
        for k, fx in enumerate((6, 14, W - 15, W - 7)):      # a burning aura
            _flame(d, fx, H - 1, 10 + 3 * ((k + int(t * 4)) % 2), t, seed=k)
        d.chord((cx - 8, MOUTH_Y - 8, cx + 8, MOUTH_Y + 3), 0, 180, fill=1)
        if (t % 3.0) < 1.8:
            _text(d, (1, 0), "LIMIT")
            _text(d, (0, 0), "BREAK!", right=True)

    elif face == "sad":                        # waterfall tears
        for x, side in ((lx, -1), (rx, 1)):
            d.line((x - 10 * side, EYE_Y - 9, x + 9 * side, EYE_Y - 6), fill=1, width=2)    # brow up at the nose
            if _blinking(t, every=4.5):
                d.line((x - 9, EYE_Y + 2, x + 9, EYE_Y + 2), fill=1, width=2)
            else:                              # squeezed > <
                d.line([(x - 8 * side, EYE_Y - 3), (x + 6 * side, EYE_Y + 1), (x - 8 * side, EYE_Y + 5)],
                       fill=1, width=2)
            sx = x + 7 * side                  # the stream
            d.line((sx, EYE_Y + 5, sx, H), fill=1, width=3)
            ph = int(t * 8) % 4
            for y in range(EYE_Y + 6 + ph, H, 4):
                d.point((sx, y), fill=0)
            d.point([(sx - 3, H - 2 - ph % 2), (sx + 3, H - 3 + ph % 2)], fill=1)    # splash
        jig = 1 if _on(t, 4) else 0
        d.line([(cx - 7, MOUTH_Y + 2), (cx - 3, MOUTH_Y - jig), (cx, MOUTH_Y + 1), (cx + 3, MOUTH_Y - 1 + jig),
                (cx + 7, MOUTH_Y + 2)], fill=1, width=2)

    elif face == "sleepy":                     # sealed... recharging
        for x, side in ((lx, -1), (rx, 1)):
            d.line((x - 10 * side, EYE_Y + 3, x + 9 * side, EYE_Y + 4), fill=1, width=2)
            d.line((x - 9 * side, EYE_Y - 6, x + 9 * side, EYE_Y - 5), fill=1)
        d.ellipse((cx - 2, MOUTH_Y - 3, cx + 2, MOUTH_Y + 1), outline=1)
        bx, by = 4, 10                         # battery
        d.rectangle((bx, by, bx + 16, by + 8), outline=1)
        d.rectangle((bx + 17, by + 2, bx + 18, by + 6), fill=1)
        lvl = int(t * 1.5) % 5
        for k in range(lvl):
            d.rectangle((bx + 2 + k * 3, by + 2, bx + 3 + k * 3, by + 6), fill=1)
        if (t % 4.0) < 2.0:
            _text(d, (1, 21), "CHARGE")
        for i in range(3):                     # z z Z
            k = ((t * 0.5) + i / 3) % 1
            size = 3 + i * 2
            _z(d, round(W - 28 + 12 * k + i * 2), round(26 - 24 * k - size), size)

    elif face == "worried":                    # gloom + menacing aura
        jit = 1 if _on(t, 3) else 0
        for x, side in ((lx, -1), (rx, 1)):
            _brow(d, x + jit, EYE_Y, side, angle=-3)
            if _blinking(t, every=2.9):
                d.line((x - 8, EYE_Y + 2, x + 8, EYE_Y + 2), fill=1, width=2)
            else:
                d.ellipse((x - 6 + jit, EYE_Y - 4, x + 6 + jit, EYE_Y + 6), outline=1, width=2)
                d.point((x + jit + px // 2, EYE_Y + 1), fill=1)
        for x in range(lx - 12, rx + 13, 3):   # the shadow over the eyes
            d.line((x, 0, x, 3 + (x // 3) % 2), fill=1)
        ph = int(t * 4) % 2
        d.line([(cx - 9 + i * 3, MOUTH_Y + (1 if (i + ph) % 2 else -1)) for i in range(7)], fill=1)
        for k, ax in enumerate((6, W - 10)):   # aura squiggles rising
            y = 28 - ((t * 14 + k * 9) % 22)
            d.line([(ax, y), (ax + 3, y - 2), (ax, y - 4), (ax + 3, y - 6)], fill=1)
        _drop(d, rx + 15, round(6 + 8 * ((t % 1.6) / 1.6)), 2)

    elif face == "surprised":                  # shock
        shake = (1 if _on(t, 6) else -1) if t < 1.5 else 0
        for x in (lx, rx):
            d.ellipse((x - 9 + shake, EYE_Y - 8, x + 9 + shake, EYE_Y + 8), fill=1)
            d.ellipse((x - 1 + shake, EYE_Y - 1, x + 1 + shake, EYE_Y + 1), fill=0)   # pin-prick pupils
        d.ellipse((cx - 3, MOUTH_Y - 4, cx + 3, MOUTH_Y + 4), outline=1, width=2)
        if _on(t, 3):
            _bolt(d, 14, 2)
            _bolt(d, W - 10, 2)
        _text(d, (0, 0), "!?", right=True)

    elif face == "sulky":                      # one eye shut, one glaring away, a flame of anger
        away = -6
        d.line((lx + away - 10, EYE_Y + 2, lx + away + 9, EYE_Y + 4), fill=1, width=2)   # shut
        _brow(d, lx + away, EYE_Y, -1, angle=4)
        _sharp_eye(d, rx + away, EYE_Y + 1, 1, open_=0.6)
        _slit(d, rx + away, EYE_Y + 1, -5)
        _brow(d, rx + away, EYE_Y, 1, angle=4)
        d.line((cx - 9 + away, MOUTH_Y + 1, cx + 1 + away, MOUTH_Y - 1), fill=1, width=2)
        _vein(d, W - 14, 7, 5 if _on(t, 1.5) else 4)
        _flame(d, W - 30, 14, 9, t)
        if (t % 3.0) < 1.5:
            _text(d, (0, 21), "hmph", right=True)

    elif face in ("eat_open", "eat_shut"):     # DEVOUR the sunlight
        for x, side in ((lx, -1), (rx, 1)):
            _brow(d, x, EYE_Y, side, angle=4)
            _sharp_eye(d, x, EYE_Y, side, open_=0.8)
            _star(d, x, EYE_Y, 4, fill=0)
        if face == "eat_open":
            d.rectangle((cx - 9, MOUTH_Y - 5, cx + 9, MOUTH_Y + 4), fill=1)
            teeth = [(cx - 8 + i * 4, MOUTH_Y - 4 + (i % 2) * 3) for i in range(5)]
            d.line(teeth, fill=0, width=1)
            for k in range(4):                 # sun motes spiral into the mouth
                ph = ((t * 1.2) + k / 4) % 1
                a = k * 1.6 + ph * 3
                r = 40 * (1 - ph)
                mx, my = cx + r * math.cos(a), MOUTH_Y - 2 + r * 0.4 * math.sin(a)
                d.ellipse((mx - 1, my - 1, mx + 1, my + 1), fill=1)
        else:
            d.line((cx - 8, MOUTH_Y - 1, cx + 8, MOUTH_Y - 3), fill=1, width=3)
            if (t % 1.0) < 0.7:
                _text(d, (0, 21), "+1 SUN", right=True)
    return img
