"""Animated faces for the 128 x 32 OLED: big round emoji eyes that look around, like a
giant cartoon emoji (the everyday moods), plus a few wilder ones for the flashlight,
the rhythm game and eating sunlight.

render(face, t, look) draws one frame on a 1-bit PIL image. t = seconds since the face
was shown (each mood has its own little loop), look = -1 (left) .. 1 (right), where
the person is, or None (nobody: the eyes glance around now and then). Frames change
only a few times a second, so the OLED, which shares the I2C bus with the sensors and
servos, is written only when the picture really changes (Face.tick in face.py).

  neutral    round eyes looking at you (rolling around when nobody is there), a small smile
  happy      ^ ^ eyes, a big open smile, rosy cheeks, sparkles (now and then wide-eyed)
  love       heart eyes beating, little hearts floating up
  sad        eyes looking down, brows up, a tear rolling down, a frown
  sleepy     heavy lids drooping, a small "o", z z Z
  worried    small darting pupils, brows up, a wobbly mouth, sweat
  surprised  huge eyes with tiny pupils, an "O"
  sulky      unimpressed: half-shut eyes to the side, a pout, "hmph"
  eat_open / eat_shut   eating sunlight: shiny eyes on the food, sun motes into the mouth, +1 SUN
  blink      eyes shut
  dazzled    a flashlight in the eyes: squeezed >_< eyes, rays from the side of the light
  dizzy      the light went away: spiral eyes, little stars going round
  whistle    idle: relaxed ^ ^ eyes, puckered lips to one side, notes drifting out
  smug       idle: half-lidded eyes glancing sideways, a lopsided grin, one brow up
  wink       idle: one round eye, one shut, a grin, a little sparkle
  groove     the rhythm game: ^ ^ eyes and a grin bouncing on the beat, notes flying
  lightmeter the flashlight measured: a spinning sun, "x14" (times the room), about how
             many lux, and three bars (left / center / right) with an arrow at the brightest

breath (0..1, the head's breathing phase) moves the whole face 1 px with the head; beat
(beats since the song started) times the groove face and the flashlight rays.
"""

from __future__ import annotations

import math

W, H = 128, 32
EYE_DX = 21                 # eye centre distance from the middle
EYE_Y = 13
MOUTH_Y = 27

MOODS = ("neutral", "happy", "sad", "sleepy", "worried", "surprised", "blink",
         "sulky", "eat_open", "eat_shut", "love", "dazzled", "dizzy", "groove", "lightmeter", "whistle", "smug", "wink")
BREATHES = ("neutral", "sad", "sleepy", "worried", "sulky", "blink")   # the rest have their own bounce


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


def _brow(d, cx, cy, side, angle=3, lift=0):
    """Thick brow, low at the nose end (determined). angle < 0 raises the nose end (worried)."""
    s = side
    d.line((cx - 11 * s, cy - 10 - lift - angle, cx + 10 * s, cy - 10 - lift + angle), fill=1, width=2)


EMO_Y = 11                  # the round emoji eyes' centre


def _eye(d, x, y, gx=0.0, gy=0.0, w=6, h=9, lid=0.0, small=False, sparkle=False):
    """A big emoji eye. Normally a solid oval with a little shine that moves as a whole to
    look (gx, gy: -1..1); small=True: a white oval with a tiny pupil (surprised, worried).
    lid 0..1 closes it from the top (sleepy, unimpressed)."""
    gx, gy = max(-1.0, min(1.0, gx)), max(-1.0, min(1.0, gy))
    if small:
        d.ellipse((x - w, y - h, x + w, y + h), fill=1)
        px, py = round(x + gx * (w - 3)), round(y + gy * (h - 4))
        d.ellipse((px - 2, py - 3, px + 2, py + 3), fill=0)
    else:
        x, y = round(x + gx * 5), round(y + gy * 2)
        d.ellipse((x - w, y - h, x + w, y + h), fill=1)
        d.ellipse((x - 3, y - 6, x - 1, y - 3), fill=0)          # the shine
        if sparkle:
            d.point([(x + 2, y + 4), (x + 3, y + 3)], fill=0)
    if lid > 0:
        edge = round(y - h + 2 * h * lid)
        d.rectangle((x - w - 1, y - h - 1, x + w + 1, edge), fill=0)
        d.line((x - w, edge, x + w, edge), fill=1, width=2)


def _shut(d, x, y, w=7):
    """A closed emoji eye: a soft curve."""
    d.arc((x - w, y - 3, x + w, y + 5), 20, 160, fill=1, width=2)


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


def _drop(d, x, y, s=2):
    d.polygon([(x, y - s - 2), (x - s, y), (x + s, y)], fill=1)
    d.ellipse((x - s, y - s, x + s, y + s), fill=1)


def _z(d, x, y, size):
    d.line((x, y, x + size, y), fill=1)
    d.line((x + size, y, x, y + size), fill=1)
    d.line((x, y + size, x + size, y + size), fill=1)


def _text(d, xy, s, right=False):
    """Text in Pillow's built-in font (its size differs between versions); right=True ends it
    at the right edge, so it never runs off the screen."""
    x, y = xy
    if right:
        x = W - 1 - round(d.textlength(s))
    d.text((x, y), s, fill=1)


# ---- the faces -------------------------------------------------------------------------

def _spiral(d, cx, cy, r, turn):
    pts = []
    for k in range(28):
        a = turn + k * 0.45
        rr = r * k / 27
        pts.append((cx + rr * math.cos(a), cy + rr * math.sin(a)))
    d.line(pts, fill=1, width=1)


def _note(d, x, y):
    d.ellipse((x - 2, y - 1, x + 1, y + 2), fill=1)
    d.line((x + 1, y + 1, x + 1, y - 6), fill=1)
    d.line((x + 1, y - 6, x + 4, y - 4), fill=1)


def render(face: str, t: float = 0.0, look: float | None = None, img=None,
           breath: float | None = None, beat: float | None = None, side: str | None = None,
           meter: dict | None = None):
    """One frame of `face` at time t (s since it was shown). look: -1..1 or None (nobody).
    breath: 0..1 phase of the head's breathing; beat: beats since the song began;
    side: "left" / "center" / "right", where a light comes from (dazzled);
    meter: PocketSun.info() (lightmeter)."""
    if face == "lightmeter":
        return _lightmeter(meter or {}, t, img)
    img = _render(face, t, look, img, beat, side)
    if breath is not None and face in BREATHES:
        dy = -round(1 - math.sin(2 * math.pi * breath))   # 0..2 px down as the head sinks (breathe_offset)
        if dy:
            from PIL import ImageChops
            img = ImageChops.offset(img, 0, -dy)
            from PIL import ImageDraw
            d = ImageDraw.Draw(img)
            if dy > 0:
                d.rectangle((0, H - dy, W, H), fill=0)
            else:
                d.rectangle((0, 0, W, -dy - 1), fill=0)
    return img


def _fmt_lux(v: float) -> str:
    return f"{v / 1000:.1f}k" if v >= 1000 else f"{v:.0f}"


def _big(img, xy, s, scale=2):
    """Text in the built-in font, drawn `scale` times bigger (pixel-doubled)."""
    from PIL import Image, ImageDraw
    tmp = Image.new("1", (6 * len(s) + 4, 12))
    ImageDraw.Draw(tmp).text((0, 0), s, fill=1)
    box = tmp.getbbox()
    if not box:
        return 0
    tmp = tmp.crop((0, box[1], box[2], box[3]))
    tmp = tmp.resize((tmp.width * scale, tmp.height * scale))
    img.paste(tmp, xy)
    return tmp.width


def _lightmeter(m: dict, t: float, img=None):
    from PIL import Image, ImageDraw
    if img is None:
        img = Image.new("1", (W, H))
    d = ImageDraw.Draw(img)
    d.rectangle((0, 0, W, H), fill=0)
    # a sun that spins
    sx, sy = 13, 15
    d.ellipse((sx - 5, sy - 5, sx + 5, sy + 5), fill=1)
    for k in range(8):
        a = t * 2.5 + k * math.pi / 4
        r0, r1 = 8, 11 if k % 2 == 0 else 10
        d.line((sx + r0 * math.cos(a), sy + r0 * math.sin(a), sx + r1 * math.cos(a), sy + r1 * math.sin(a)), fill=1)
    # how many times the room, about how many lux
    ratio = float(m.get("ratio") or 1.0)
    w = _big(img, (29, 1), f"x{ratio:.0f}" if ratio >= 10 else f"x{ratio:.1f}")
    d.text((29 + w + 3, 1), "room", fill=1)
    d.text((29, 20), f"~{_fmt_lux(float(m.get('lux') or 0))} lux", fill=1)
    # three bars: left, center, right; an arrow under the brightest
    sensors = m.get("sensors") or []
    side = m.get("side")
    for i, sn in enumerate(sensors[:3]):
        x0 = 95 + i * 11
        r = max(1.0, float(sn.get("ratio") or 1.0))
        h = min(24, round(24 * math.log10(r) / math.log10(30)))   # x30 fills it
        d.rectangle((x0, 1, x0 + 8, 25), outline=1)
        if h > 0:
            d.rectangle((x0, 25 - h, x0 + 8, 25), fill=1)
        if sn.get("name") == side and _on(t, 3):
            d.polygon([(x0 + 4, 27), (x0 + 1, 31), (x0 + 7, 31)], fill=1)
    return img


def _render(face, t, look, img, beat, side):
    from PIL import Image, ImageDraw
    if img is None:
        img = Image.new("1", (W, H))
    d = ImageDraw.Draw(img)
    d.rectangle((0, 0, W, H), fill=0)
    cx = W // 2
    gaze = look if look is not None else _glance(t)
    lx, rx = cx - EYE_DX, cx + EYE_DX
    face = face if face in MOODS else "neutral"

    gy = 0.0 if look is not None else 0.35 * math.sin(t * 0.9)   # nobody: the eyes roll around a little
    ey = EMO_Y

    if face in ("neutral", "blink"):           # big round eyes, a small smile
        shut = face == "blink" or _blinking(t)
        for x in (lx, rx):
            if shut:
                _shut(d, x, ey)
            else:
                _eye(d, x, ey, gaze, gy)
        d.arc((cx - 9, MOUTH_Y - 8, cx + 9, MOUTH_Y + 2), 30, 150, fill=1, width=2)

    elif face == "happy":                      # ^ ^ and a big open smile, bouncing
        bob = -1 if _on(t, 2.5) else 0
        if (t % 5.0) < 3.6:
            for x in (lx, rx):
                d.arc((x - 7, ey - 4 + bob, x + 7, ey + 8 + bob), 200, 340, fill=1, width=3)
        else:                                  # now and then: wide open, sparkling
            for x in (lx, rx):
                _eye(d, x, ey + bob, gaze, -0.3, sparkle=True)
        d.chord((cx - 8, MOUTH_Y - 7 + bob, cx + 8, MOUTH_Y + 4 + bob), 0, 180, fill=1)
        d.chord((cx - 4, MOUTH_Y - 1 + bob, cx + 4, MOUTH_Y + 4 + bob), 180, 360, fill=0)   # tongue line
        for x in (lx - 12, rx + 12):           # rosy cheeks
            d.point([(x - 2, ey + 9), (x, ey + 10), (x + 2, ey + 9)], fill=1)
        for i, (gx_, gy_) in enumerate(((10, 6), (W - 11, 8), (16, 24), (W - 17, 22))):
            if (int(t * 3) + i) % 4 == 0:
                _glint(d, gx_, gy_, 3)

    elif face == "love":                       # heart eyes beating, hearts floating up
        s_ = 8 if _on(t, 2) else 9
        for x in (lx, rx):
            _heart(d, x, ey - 1, s_)
        d.chord((cx - 7, MOUTH_Y - 6, cx + 7, MOUTH_Y + 3), 0, 180, fill=1)
        for i in range(3):
            k = ((t * 0.45) + i / 3) % 1
            hx = 10 + i * 6 if i % 2 == 0 else W - 12 - i * 3
            _heart(d, hx, round(28 - 26 * k), 3)

    elif face == "sad":                        # eyes looking down, a tear rolling, a frown
        for x, side in ((lx, -1), (rx, 1)):
            if _blinking(t, every=4.5):
                _shut(d, x, ey)
            else:
                _eye(d, x, ey, gaze * 0.5, 0.8, h=9)
            d.line((x - 8 * side, ey - 9, x + 5 * side, ey - 12), fill=1, width=2)   # brows up at the nose
        k = (t % 2.0) / 2.0                    # a tear: forms, falls, again
        tx, ty = rx + 9, round(ey + 2 + 16 * k * k)
        _drop(d, tx, ty, 2 if k > 0.2 else 1)
        d.arc((cx - 8, MOUTH_Y - 2, cx + 8, MOUTH_Y + 8), 210, 330, fill=1, width=2)

    elif face == "sleepy":                     # heavy lids drooping, a small "o", z z Z
        droop = 0.55 + 0.25 * (0.5 + 0.5 * math.sin(t * 1.3))
        for x in (lx, rx):
            _eye(d, x, ey, 0, 0.6, lid=droop)
        r = 2 + (1 if _on(t, 0.6) else 0)
        d.ellipse((cx - r, MOUTH_Y - r, cx + r, MOUTH_Y + r), outline=1)
        for i in range(3):                     # z z Z
            k = ((t * 0.5) + i / 3) % 1
            size = 3 + i * 2
            _z(d, round(W - 26 + 10 * k + i * 2), round(26 - 24 * k - size), size)

    elif face == "worried":                    # small pupils darting, brows up, a wobbly mouth, sweat
        for x, side in ((lx, -1), (rx, 1)):
            if _blinking(t, every=2.9):
                _shut(d, x, ey)
            else:
                _eye(d, x, ey, gaze + (0.4 if _on(t, 1.2) else -0.4), 0.0, small=True)
            d.line((x - 7 * side, ey - 10, x + 6 * side, ey - 12), fill=1, width=2)
        ph = int(t * 4) % 2
        d.line([(cx - 7 + i * 2, MOUTH_Y + (1 if (i + ph) % 2 else -1)) for i in range(8)], fill=1)
        _drop(d, rx + 13, round(2 + 8 * ((t % 1.6) / 1.6)), 2)

    elif face == "surprised":                  # huge round eyes, tiny pupils, an "O"
        shake = (1 if _on(t, 6) else -1) if t < 1.2 else 0
        grow = 1 if t < 0.3 else 0
        for x in (lx, rx):
            _eye(d, x + shake, ey, gaze * 0.4, 0, w=8 + grow, h=11, small=True)
        d.ellipse((cx - 3, MOUTH_Y - 4, cx + 3, MOUTH_Y + 4), outline=1, width=2)
        if _on(t, 3):
            _glint(d, 12, 6, 3)
            _glint(d, W - 13, 6, 3)

    elif face == "sulky":                      # unimpressed: half lids, eyes to the side, a pout
        for x in (lx, rx):
            _eye(d, x, ey + 1, -0.9 if (t % 6.0) < 4.5 else 0.9, 0.3, lid=0.5)
        pout = 1 if _on(t, 1.0) else 0
        d.line((cx - 6, MOUTH_Y + pout, cx + 6, MOUTH_Y - 1), fill=1, width=2)
        if (t % 3.0) < 1.5:
            _text(d, (0, 21), "hmph", right=True)

    elif face == "dazzled":                    # a flashlight in the eyes
        wob = 1 if _on(t, 5) else 0
        for x, side_ in ((lx, -1), (rx, 1)):  # >_<
            d.line([(x - 8 * side_, EYE_Y - 4 + wob), (x + 5 * side_, EYE_Y + 1), (x - 8 * side_, EYE_Y + 6 - wob)],
                   fill=1, width=3)
            d.line((x - 10 * side_, EYE_Y - 9, x + 9 * side_, EYE_Y - 11), fill=1, width=2)
        d.chord((cx - 6, MOUTH_Y - 5, cx + 6, MOUTH_Y + 3), 0, 180, fill=1)       # a startled grin
        src = {"left": 0, "right": W - 1}.get(side or "", None)
        k = (t * 4) % 1
        if src is None:                        # from the front: rays from the top
            for i in range(6):
                x = 8 + i * 22
                d.line((x, 0, x + 3, round(3 + 5 * ((k + i / 6) % 1))), fill=1)
        else:                                  # rays fanning from that side
            for i in range(5):
                y = 3 + i * 6
                ln = 6 + round(10 * ((k + i / 5) % 1))
                x1 = src + (ln if src == 0 else -ln)
                d.line((src, y, x1, y + (i - 2)), fill=1)
        for i, (sx, sy) in enumerate(((cx - 34, 4), (cx + 34, 5), (cx, 2))):
            if (int(t * 6) + i) % 3 == 0:
                _glint(d, sx, sy, 3)
        _text(d, (0, 21), "!!", right=side == "right") if side else None

    elif face == "dizzy":                      # the light went away
        turn = t * 7
        for x in (lx, rx):
            _spiral(d, x, EYE_Y, 8, turn)
        d.line([(cx - 7, MOUTH_Y), (cx - 3, MOUTH_Y - 2), (cx + 1, MOUTH_Y), (cx + 5, MOUTH_Y - 2)], fill=1, width=2)
        for i in range(3):                     # little stars going round the head
            a = t * 4 + i * 2.1
            _sparkle_small = (round(cx + 50 * math.cos(a)), round(7 + 4 * math.sin(a)))
            _glint(d, *_sparkle_small, 2)

    elif face == "whistle":                    # whistling a tune to itself
        sway = round(1.5 * math.sin(t * 3.0))
        for x in (lx, rx):                     # relaxed, happy closed eyes
            d.arc((x - 7, ey - 3, x + 7, ey + 9), 200, 340, fill=1, width=2)
        mx = cx + 7 + sway                     # puckered lips, off to one side
        pulse = 1 if _on(t, 4) else 0
        d.ellipse((mx - 3 - pulse, MOUTH_Y - 3 - pulse, mx + 3 + pulse, MOUTH_Y + 3 + pulse), outline=1, width=2)
        for i in range(3):                     # notes drift out of the lips, up and away
            k = ((t * 0.55) + i / 3) % 1
            nx = round(mx + 8 + 30 * k + 3 * math.sin(t * 4 + i))
            ny = round(MOUTH_Y - 2 - 22 * k)
            if nx < W - 4:
                _note(d, nx, ny)

    elif face == "smug":                       # pleased with itself
        g = 0.8 if (t % 5.0) < 3.0 else -0.8
        for x in (lx, rx):
            _eye(d, x, ey + 1, g, 0.2, lid=0.45)
        d.line((rx - 7, ey - 9, rx + 7, ey - 11), fill=1, width=2)   # one brow up
        d.arc((cx - 4, MOUTH_Y - 8, cx + 12, MOUTH_Y + 2), 20, 150, fill=1, width=2)

    elif face == "wink":                       # a cheeky wink
        _eye(d, lx, ey, gaze * 0.5, 0)
        if (t % 3.0) < 2.2:
            _shut(d, rx, ey)
            if _on(t, 2):
                _glint(d, rx + 13, ey - 6, 3)
        else:
            _eye(d, rx, ey, gaze * 0.5, 0)
        d.chord((cx - 9, MOUTH_Y - 8, cx + 9, MOUTH_Y + 4), 0, 180, fill=1)

    elif face == "groove":                     # the rhythm game: bounce on the beat
        b = beat if beat is not None else t * 2.2
        ph = b % 1
        hop = -2 if ph < 0.25 else (-1 if ph < 0.45 else 0)
        tilt = 1 if int(b) % 2 else -1
        for x, side_ in ((lx, -1), (rx, 1)):
            _brow(d, x, EYE_Y + hop, side_, angle=4, lift=1)
            d.arc((x - 9, EYE_Y - 5 + hop + tilt * side_, x + 9, EYE_Y + 11 + hop + tilt * side_),
                  200, 340, fill=1, width=3)
        d.chord((cx - 9, MOUTH_Y - 8 + hop, cx + 9, MOUTH_Y + 4 + hop), 0, 180, fill=1)
        d.polygon([(cx + 3, MOUTH_Y - 2 + hop), (cx + 7, MOUTH_Y - 2 + hop), (cx + 5, MOUTH_Y + 1 + hop)], fill=0)
        for i in range(3):                     # music notes flying out to the beat
            k = (b * 0.5 + i / 3) % 1
            sx = 10 + i * 4 if i % 2 == 0 else W - 14 - i * 4
            _note(d, sx, round(28 - 22 * k))
        if ph < 0.18:                          # a flash on every beat
            _glint(d, 4, 4, 3)
            _glint(d, W - 5, 4, 3)

    elif face in ("eat_open", "eat_shut"):     # DEVOUR the sunlight
        for x in (lx, rx):
            _eye(d, x, ey, 0, 0.9, sparkle=True)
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
