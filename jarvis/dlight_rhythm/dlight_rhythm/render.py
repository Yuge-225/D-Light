"""Drawing the rhythm game with Pillow: idle, countdown, the falling-arrow frame, result.

Pure PIL, mode "RGB", no hardware. Laid out for jarvis's Mini PiTFT (135 x 240,
portrait) in the care controller's look: dark soil ground, sun yellow, leaf
green (palette copied from its screen.py, which we never import). Every
function also works at other sizes (240 x 135, 128 x 64): fonts and shapes
scale, and text that would not fit is shrunk or left out, never drawn off-screen.
"""

from __future__ import annotations

import math
import os

from PIL import Image, ImageDraw, ImageFont

from .contract import (
    GOOD_WINDOW_S,
    LEAD_IN_S,
    Direction,
    FrameState,
    Result,
    Verdict,
)

# ---- palette: the care controller's (screen.py), dark for a backlit screen -------------
BG = (27, 21, 12)            # soil
PANEL = (48, 38, 24)
LINE = (82, 68, 46)
INK = (251, 246, 233)
MUTED = (184, 168, 138)
SUN = (245, 184, 46)
SUN_DEEP = (224, 144, 27)
LEAF = (111, 186, 88)
BAD = (232, 112, 84)
WATER = (90, 169, 230)
WATER_DIM = (40, 78, 110)
PETAL = (206, 128, 238)      # ours: a violet for the fourth lane
SEED = (96, 58, 26)          # sunflower centre

LANES = (Direction.LEFT, Direction.DOWN, Direction.UP, Direction.RIGHT)   # left to right, DDR order
ARROW_COLOURS = {Direction.LEFT: PETAL, Direction.DOWN: WATER, Direction.UP: LEAF, Direction.RIGHT: SUN}
VERDICT_COLOURS = {Verdict.PERFECT: SUN, Verdict.GOOD: LEAF, Verdict.MISS: BAD}
VERDICT_WORDS = {Verdict.PERFECT: "PERFECT", Verdict.GOOD: "GOOD", Verdict.MISS: "MISS"}
GRADE_COLOURS = {"S": SUN, "A": LEAF, "B": WATER, "C": MUTED}
GRADE_WORDS = {"S": "Sun-tastic!", "A": "Great dance!", "B": "Nice moves!", "C": "Keep dancing!"}
FLASH_S = 0.4

# ---- fonts: like the care controller's loader, cached, with a safe fallback -------------
_FONT_DIRS = ("/usr/share/fonts/truetype/dejavu", "/Library/Fonts",
              "/System/Library/Fonts/Supplemental", "/System/Library/Fonts")
_fonts: dict = {}


def font(size: int, bold: bool = False, mono: bool = False):
    size = max(6, int(size))
    key = (size, bold, mono)
    if key not in _fonts:
        names = (["DejaVuSansMono-Bold.ttf", "Courier New Bold.ttf"] if mono and bold else
                 ["DejaVuSansMono.ttf", "Courier New.ttf"] if mono else
                 ["DejaVuSans-Bold.ttf", "Arial Bold.ttf"] if bold else
                 ["DejaVuSans.ttf", "Arial.ttf"])
        f = None
        for d in _FONT_DIRS:
            for n in names:
                p = os.path.join(d, n)
                if os.path.exists(p):
                    try:
                        f = ImageFont.truetype(p, size)
                    except OSError:
                        f = None
                    if f:
                        break
            if f:
                break
        if f is None:
            try:
                f = ImageFont.load_default(size)      # Pillow >= 10.1: a scalable font
            except TypeError:
                f = ImageFont.load_default()          # older Pillow: small bitmap font
        _fonts[key] = f
    return _fonts[key]


# ---- small helpers -----------------------------------------------------------------------

def new_image(w: int = 135, h: int = 240):
    return Image.new("RGB", (w, h), BG)


def mix(a, b, t):
    """Blend colour a toward b by t (0 = a, 1 = b)."""
    t = max(0.0, min(1.0, t))
    return tuple(int(round(a[i] + (b[i] - a[i]) * t)) for i in range(3))


def _bbox(d, s, f):
    try:
        return d.textbbox((0, 0), s, font=f)
    except (AttributeError, TypeError, ValueError):
        w = int(d.textlength(s, font=f)) if hasattr(d, "textlength") else 6 * len(s)
        return (0, 0, w, getattr(f, "size", 10))


def text_size(d, s, f):
    b = _bbox(d, s, f)
    return b[2] - b[0], b[3] - b[1]


def _text(d, xy, s, f, fill, stroke=0, stroke_fill=BG):
    if stroke:
        try:
            d.text(xy, s, font=f, fill=fill, stroke_width=stroke, stroke_fill=stroke_fill)
            return
        except (TypeError, ValueError, OSError):
            pass
    d.text(xy, s, font=f, fill=fill)


def text_at(d, cx, cy, s, f, fill, stroke=0, stroke_fill=BG):
    """Draw s with its ink box centred on (cx, cy)."""
    b = _bbox(d, s, f)
    _text(d, (cx - (b[0] + b[2]) / 2, cy - (b[1] + b[3]) / 2), s, f, fill, stroke, stroke_fill)


def text_left(d, x, cy, s, f, fill):
    b = _bbox(d, s, f)
    _text(d, (x - b[0], cy - (b[1] + b[3]) / 2), s, f, fill)


def text_right(d, x, cy, s, f, fill):
    b = _bbox(d, s, f)
    _text(d, (x - b[2], cy - (b[1] + b[3]) / 2), s, f, fill)


def fit_font(d, s, max_w, size, bold=False, mono=False, min_size=7):
    """The largest font <= size whose rendering of s is at most max_w wide."""
    size = int(size)
    while size > min_size and text_size(d, s, font(size, bold, mono))[0] > max_w:
        size -= 1
    return font(max(min_size, size), bold, mono)


def wrap(d, s, f, width):
    words, lines, cur = s.split(), [], ""
    for w in words:
        trial = (cur + " " + w).strip()
        if text_size(d, trial, f)[0] <= width or not cur:
            cur = trial
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def _clip(d, s, f, max_w):
    """s shortened with "..." until it fits max_w."""
    while s and text_size(d, s + "...", f)[0] > max_w:
        s = s[:-1]
    return s.rstrip() + "..."


def _scale(w, h):
    """1.0 on the real screen (135 x 240, or 240 x 135 turned), smaller on small screens."""
    if h >= w:
        return min(w / 135, h / 240)
    return min(w / 240, h / 135)


def _portrait(w, h):
    return h >= w * 1.25


# ---- shapes ------------------------------------------------------------------------------

# A chunky arrow pointing up, in units of half its size: a wide head and a thick shaft.
_ARROW_UP = ((0.0, -1.0), (1.0, 0.02), (0.42, 0.02), (0.42, 0.95),
             (-0.42, 0.95), (-0.42, 0.02), (-1.0, 0.02))
_ROT = {
    Direction.UP: lambda x, y: (x, y),
    Direction.RIGHT: lambda x, y: (-y, x),
    Direction.DOWN: lambda x, y: (-x, -y),
    Direction.LEFT: lambda x, y: (y, -x),
}


def _arrow_points(cx, cy, size, direction, scale=1.0):
    r = size / 2 * scale
    rot = _ROT[direction]
    return [(cx + rot(x, y)[0] * r, cy + rot(x, y)[1] * r) for x, y in _ARROW_UP]


def arrow(d, cx, cy, size, direction, fill, outline=None, width=2, shine=True):
    """A filled arrow with a dark rim and a light glint on its head."""
    pts = _arrow_points(cx, cy, size, direction)
    if fill is not None:
        d.polygon(pts, fill=fill)
        if shine and size >= 12:
            # glint: a small lighter triangle in the head, offset toward the tip
            rot = _ROT[direction]
            r = size / 2
            glint = [(-0.0, -0.72), (0.42, -0.2), (-0.42, -0.2)]
            gp = [(cx + rot(x, y)[0] * r, cy + rot(x, y)[1] * r) for x, y in glint]
            d.polygon(gp, fill=mix(fill, INK, 0.45))
    if outline is not None:
        try:
            d.line(pts + [pts[0]], fill=outline, width=width, joint="curve")
        except TypeError:
            d.polygon(pts, outline=outline)


def sparkle(d, cx, cy, r, fill):
    """A four-pointed star."""
    q = r * 0.28
    d.polygon([(cx, cy - r), (cx + q, cy - q), (cx + r, cy), (cx + q, cy + q),
               (cx, cy + r), (cx - q, cy + q), (cx - r, cy), (cx - q, cy - q)], fill=fill)


def sunflower(d, cx, cy, r, petal=SUN, petal_back=SUN_DEEP, face=True, happy=False,
              spin=0.0, blink=False):
    """Petals round a seed disc with a little face. r is the petal tip radius.
    spin turns the petals (radians); blink closes the eyes."""
    n = 12
    disc = r * 0.46
    for layer, col, off in ((0, petal_back, math.pi / n), (1, petal, 0.0)):
        length = r * (1.0 if layer else 0.92)
        half_w = r * (0.17 if layer else 0.16)
        base = disc * 0.75
        a_ax, mid = (length - base) / 2, (base + length) / 2
        for i in range(n):
            a = 2 * math.pi * i / n + off + spin
            ux, uy = math.cos(a), math.sin(a)
            pts = []
            for j in range(14):
                th = 2 * math.pi * j / 14
                along, across = mid + a_ax * math.cos(th), half_w * math.sin(th)
                pts.append((cx + ux * along - uy * across, cy + uy * along + ux * across))
            d.polygon(pts, fill=col)
    d.ellipse((cx - disc, cy - disc, cx + disc, cy + disc), fill=SEED)
    if face and disc >= 6:
        e = max(1.0, disc * 0.13)
        ex, ey = disc * 0.36, disc * 0.18
        for sx in (-1, 1):
            if blink:
                d.line((cx + sx * ex - e * 1.3, cy - ey, cx + sx * ex + e * 1.3, cy - ey),
                       fill=BG, width=max(1, round(e * 0.8)))
            else:
                d.ellipse((cx + sx * ex - e, cy - ey - e, cx + sx * ex + e, cy - ey + e), fill=BG)
        sw = max(1, int(disc * 0.12))
        if happy:
            d.chord((cx - disc * 0.45, cy - disc * 0.2, cx + disc * 0.45, cy + disc * 0.62),
                    0, 180, fill=BG)
        else:
            d.arc((cx - disc * 0.4, cy - disc * 0.25, cx + disc * 0.4, cy + disc * 0.45),
                  20, 160, fill=BG, width=sw)
        cheek = max(1.0, disc * 0.1)
        for sx in (-1, 1):
            x = cx + sx * disc * 0.62
            d.ellipse((x - cheek, cy + disc * 0.12 - cheek, x + cheek, cy + disc * 0.12 + cheek),
                      fill=mix(SEED, BAD, 0.6))


def _header(d, w, title, k, online=None, right=None):
    """The care controller's header: mono title in sun yellow, status dot, a rule. Returns its height."""
    fs = max(8, round(12 * k))
    hh = max(fs + 8, round(25 * k))
    f = font(fs, bold=True, mono=True)
    cy = hh / 2 - 1
    tw = w - 16 - (fs if online is not None else 0)
    if right:
        tw -= text_size(d, right, font(max(7, fs - 1), mono=True))[0] + 6
    f = fit_font(d, title, max(10, tw), fs, bold=True, mono=True, min_size=6)
    text_left(d, max(3, round(8 * k)), cy, title, f, SUN)
    x_right = w - max(3, round(8 * k))
    if online is not None:
        r = max(2, round(3 * k))
        d.ellipse((x_right - 2 * r, cy - r, x_right, cy + r), fill=LEAF if online else BAD)
        x_right -= 2 * r + 4
    if right:
        text_right(d, x_right, cy, right, font(max(7, fs - 1), mono=True), BAD if online is False else MUTED)
    d.line((max(3, round(8 * k)), hh - 1, w - max(3, round(8 * k)), hh - 1), fill=LINE)
    return hh


class _Stack:
    """Items stacked vertically and centred in a box; items that do not fit are dropped."""

    def __init__(self, d, x0, x1, gap):
        self.d, self.x0, self.x1, self.gap = d, x0, x1, gap
        self.items = []   # (height, draw(y_top))

    @property
    def width(self):
        return self.x1 - self.x0

    def text(self, s, f, fill, pad=0):
        h = text_size(self.d, "Ag", f)[1]
        cx = (self.x0 + self.x1) / 2
        self.items.append((h + pad, lambda y: text_at(self.d, cx, y + (h + pad) / 2, s, f, fill)))

    def para(self, s, f, fill, max_lines=4):
        for line in wrap(self.d, s, f, self.width)[:max_lines]:
            self.text(line, f, fill)

    def custom(self, h, draw):
        self.items.append((h, draw))

    def draw(self, y0, y1, align="center"):
        while self.items:
            total = sum(h for h, _ in self.items) + self.gap * (len(self.items) - 1)
            if total <= y1 - y0:
                break
            self.items.pop()
        if not self.items:
            return
        y = y0 + ((y1 - y0) - total) / 2 if align == "center" else y0
        for h, fn in self.items:
            fn(y)
            y += h + self.gap


# ---- the round --------------------------------------------------------------------------

def frame_geometry(w, h):
    """Lane width, arrow size, header height, top of the fall and hit row y for a w x h screen."""
    lw = w / 4
    fs = 13 if h >= 200 else 11 if h >= 100 else 9
    hdr = fs + 9
    size = int(max(8, min(26, lw * 0.8, (h - hdr) / 3)))
    hit_y = h - max(round(h / 6), size // 2 + 8)
    top = hdr + size // 2 + 2
    return {"lw": lw, "fs": fs, "hdr": hdr, "size": size, "hit_y": hit_y, "top": top}


def note_y(note_t, song_t, top, hit_y):
    return hit_y - (note_t - song_t) / LEAD_IN_S * (hit_y - top)


def draw_frame(img, s: FrameState) -> None:
    w, h = img.size
    d = ImageDraw.Draw(img)
    d.rectangle((0, 0, w, h), fill=BG)
    g = frame_geometry(w, h)
    lw, size, hdr, top, hit_y = g["lw"], g["size"], g["hdr"], g["top"], g["hit_y"]

    # lanes: a faint tint of each lane's colour, thin dividers
    for i, direction in enumerate(LANES):
        x0, x1 = round(i * lw), round((i + 1) * lw) - 1
        col = ARROW_COLOURS[direction]
        d.rectangle((x0, hdr, x1, h - 4), fill=mix(BG, col, 0.07))
        if i:
            d.line((x0, hdr, x0, h - 4), fill=mix(BG, LINE, 0.6))

    # hit row: a band behind the targets
    band = size // 2 + 3
    d.rectangle((0, hit_y - band, w, hit_y + band), fill=mix(BG, PANEL, 0.9))
    d.line((0, hit_y, w, hit_y), fill=LINE)

    for i, direction in enumerate(LANES):
        cx = (i + 0.5) * lw
        col = ARROW_COLOURS[direction]
        if s.held == direction:
            gr = size * 0.78
            d.ellipse((cx - gr, hit_y - gr, cx + gr, hit_y + gr), fill=mix(BG, col, 0.35))
            arrow(d, cx, hit_y, size, direction, col, outline=INK, width=2)
        else:
            arrow(d, cx, hit_y, size, direction, mix(BG, col, 0.16), shine=False,
                  outline=mix(BG, col, 0.75), width=2)

    # notes: later ones first, so the next one to hit is drawn on top
    for note in sorted(s.visible, key=lambda n: -n.t):
        y = note_y(note.t, s.song_t, top, hit_y)
        if y < top - size or y > h - 4 - size / 2:
            continue
        i = LANES.index(note.direction)
        cx = (i + 0.5) * lw
        col = ARROW_COLOURS[note.direction]
        if note.t < s.song_t - GOOD_WINDOW_S * 0.25:     # sliding past the row unhit: fade it
            col = mix(col, BG, 0.45)
        arrow(d, cx, y, size, note.direction, col, outline=mix(col, BG, 0.65), width=2)

    # verdict flash above the hit row, popping in big then settling
    if s.last_verdict is not None and 0 <= s.last_verdict_age_s < FLASH_S:
        age = s.last_verdict_age_s
        word = VERDICT_WORDS[s.last_verdict]
        pop = 1.0 + 0.35 * max(0.0, 1 - age / 0.08)
        base = fit_font(d, word, w - 10, round(22 * _scale(w, h)), bold=True)
        f = font(round(getattr(base, "size", 18) * pop), bold=True)
        if text_size(d, word, f)[0] > w - 4:
            f = base
        col = mix(VERDICT_COLOURS[s.last_verdict], BG, max(0.0, (age - 0.25) / 0.15) * 0.6)
        th = text_size(d, word, f)[1]
        cy = hit_y - size / 2 - 6 - th / 2 - max(4, (hit_y - top) * 0.12)
        cy = max(hdr + th / 2 + 1, cy)
        text_at(d, w / 2, cy, word, f, col, stroke=2, stroke_fill=BG)

    # header: score left, combo right
    d.rectangle((0, 0, w, hdr - 1), fill=BG)
    fs = g["fs"]
    cy = hdr / 2
    text_left(d, 4, cy, f"{s.score}", font(fs, bold=True, mono=True), INK)
    if s.combo >= 5:
        nf = font(fs, bold=True, mono=True)
        ns = f"{s.combo}"
        text_right(d, w - 4, cy, ns, nf, SUN)
        lab = "combo"
        lf = font(max(7, fs - 3), mono=True)
        nx = w - 4 - text_size(d, ns, nf)[0] - 3
        if nx - text_size(d, lab, lf)[0] > 4 + text_size(d, f"{s.score}", font(fs, bold=True, mono=True))[0] + 6:
            text_right(d, nx, cy + 1, lab, lf, MUTED)
    d.line((0, hdr - 1, w, hdr - 1), fill=LINE)

    # progress along the bottom edge
    p = max(0.0, min(1.0, s.progress))
    d.rectangle((0, h - 3, w - 1, h - 1), fill=PANEL)
    if p > 0:
        d.rectangle((0, h - 3, max(0, round((w - 1) * p)), h - 1), fill=SUN)


# ---- idle ----------------------------------------------------------------------------------

def draw_idle(img, today_sun: float | None, goal: float, unlocked_today: bool, online: bool,
              *, notice: str | None = None, t: float | None = None, ip: str | None = None) -> None:
    """notice: an optional extra status line (for example "No joystick"), shown in red at the bottom.
    t: seconds since start, for the animation (the flower sways, turns and blinks, a light runs
    round the ring, sparkles twinkle); None draws the still picture. ip: a small address line."""
    w, h = img.size
    d = ImageDraw.Draw(img)
    d.rectangle((0, 0, w, h), fill=BG)
    k = _scale(w, h)
    hdr = _header(d, w, "SUN DANCE", k, online=online, right=None if online else "offline")

    try:
        known = today_sun is not None and math.isfinite(float(today_sun))
    except (TypeError, ValueError, OverflowError):
        known = False                    # inf / NaN / garbage: shown as unknown ("--")
    sun = max(0.0, float(today_sun)) if known else 0.0
    goal = float(goal) if goal else 30.0
    frac = min(1.0, sun / goal) if known else 0.0
    reached = known and sun >= goal

    # the flower in a progress ring
    if _portrait(w, h):
        r = min(w * 0.38, (h - hdr) * 0.22)
        cx, cy = w / 2, hdr + 10 * k + r
        text_box = (6, cy + r + 6 * k, w - 6, h - 4)
    else:
        r = max(6, min((h - hdr) / 2 - 4 - 4 * k, w * 0.22))
        cx, cy = r + 10 * k + 3, hdr + (h - hdr) / 2
        text_box = (cx + r + 6, hdr + 2, w - 4, h - 3)
    anim = t is not None
    if anim:
        sway = math.sin(t * (0.9 if online else 0.5)) * (2.0 if online else 1.2) * k
        bob = math.sin(t * 1.8) * 1.2 * k if online else abs(math.sin(t * 0.5)) * 1.5 * k
    else:
        sway = bob = 0.0
    ring_w = max(2, round(7 * k))
    ring_col = LEAF if reached else SUN if online else MUTED
    d.ellipse((cx - r, cy - r, cx + r, cy + r), outline=PANEL, width=ring_w)
    if frac > 0:
        d.arc((cx - r, cy - r, cx + r, cy + r), -90, -90 + 360 * frac, fill=ring_col, width=ring_w)
        if frac < 1:
            a = math.radians(-90 + 360 * frac)
            tr = r - ring_w / 2
            tx, ty = cx + tr * math.cos(a), cy + tr * math.sin(a)
            dot = ring_w * 0.75
            if anim and online:
                dot *= 1.0 + 0.25 * math.sin(t * 4.0)
            d.ellipse((tx - dot, ty - dot, tx + dot, ty + dot), fill=INK)
        if anim and online:                       # a light running round the filled part
            span = 360 * frac
            head = (t * 70.0) % max(span, 1.0)
            for j, fade in enumerate((0.15, 0.3, 0.5, 0.75)):
                a0 = -90 + head - 6 * (4 - j)
                if a0 < -90:
                    continue
                d.arc((cx - r, cy - r, cx + r, cy + r), a0, a0 + 6, fill=mix(ring_col, INK, fade),
                      width=ring_w)
    fr = r - ring_w - max(2, 4 * k)
    fx, fy = cx + sway, cy + bob
    spin = math.sin(t * 0.6) * 0.18 if anim else 0.0
    blink = anim and (t % 4.2) < 0.16
    if online:
        sunflower(d, fx, fy, fr, happy=reached, spin=spin, blink=blink)
    else:
        sunflower(d, fx, fy, fr, petal=mix(MUTED, BG, 0.35), petal_back=mix(MUTED, BG, 0.55),
                  happy=False, spin=spin, blink=blink or (anim and (t % 2.5) < 1.2))
    if reached and online:
        for i, (ang, sr) in enumerate(((-50, 6), (35, 4), (150, 5), (215, 3.5))):
            if anim:
                ang += t * 25.0
                sr *= 0.55 + 0.45 * abs(math.sin(t * 2.2 + i * 1.3))
            a = math.radians(ang)
            sparkle(d, cx + (r + 2) * math.cos(a), cy + (r + 2) * math.sin(a), sr * k + 1, INK)
    elif online and anim and not reached:          # a small sun mote drifting up past the ring
        ph = (t * 0.35) % 1.0
        mx = cx + r * 0.85 + math.sin(t * 2.0) * 3 * k
        my = cy + r - ph * 2 * r
        mr = (1.5 + 1.5 * math.sin(ph * math.pi)) * k
        d.ellipse((mx - mr, my - mr, mx + mr, my + mr), fill=mix(SUN, BG, 1 - math.sin(ph * math.pi)))

    # the numbers and the message
    x0, y0, x1, y1 = text_box
    st = _Stack(d, x0, x1, gap=max(1, round(3 * k)))
    num = f"{int(sun)}" if known else "--"
    rest = f" / {goal:g} min"
    big = fit_font(d, num, (x1 - x0) * 0.45, round(30 * k), bold=True, mono=True)
    small = fit_font(d, rest, (x1 - x0) - text_size(d, num, big)[0] - 2, round(12 * k), mono=True)
    bh = text_size(d, num, big)[1]

    def value(y):
        bw, sw = text_size(d, num, big)[0], text_size(d, rest, small)[0]
        x = (x0 + x1 - bw - sw) / 2
        bb, sb = _bbox(d, num, big), _bbox(d, rest, small)
        base = y + bh                     # bottoms line up
        _text(d, (x - bb[0], base - bb[3]), num, big, INK if online else MUTED)
        _text(d, (x + bw + 2 - sb[0], base - sb[3]), rest, small, MUTED)

    st.custom(bh, value)
    msg_f = font(max(7, round(12 * k)))
    if not online:
        st.text("Flower offline", font(max(7, round(13 * k)), bold=True), BAD, pad=2)
        dots = "..." if not anim else "." * (1 + int(t * 2) % 3)
        st.para("Waiting for the flower to answer" + dots, msg_f, MUTED, max_lines=2)
    elif unlocked_today or reached:
        msg = "Press the stick to dance again" if unlocked_today else "Goal reached! Get ready..."
        pf = font(max(7, round(12 * k)), bold=True)
        lines = wrap(d, msg, pf, (x1 - x0) - 12 * k)[:2]
        lh = text_size(d, "Ag", pf)[1]
        ph = len(lines) * (lh + 3) + 10 * k

        def pill(y, lines=lines, lh=lh, ph=ph):
            fill = mix(SUN, INK, 0.25 * (0.5 + 0.5 * math.sin(t * 3.0))) if anim else SUN
            d.rounded_rectangle((x0 + 2, y, x1 - 2, y + ph), radius=max(3, round(8 * k)), fill=fill)
            yy = y + 5 * k
            for line in lines:
                text_at(d, (x0 + x1) / 2, yy + lh / 2 + 1, line, pf, BG)
                yy += lh + 3

        st.custom(ph, pill)
    else:
        left = max(0, math.ceil(goal - sun))
        st.para(f"Reach {goal:g} sun minutes to unlock the dance!", msg_f, INK, max_lines=3)
        st.text(f"{left} more to go", font(max(7, round(11 * k)), mono=True), SUN)
        st.text("Double-click to play now", font(max(7, round(10 * k))), MUTED)
    if notice:
        st.text(notice, font(max(7, round(11 * k)), bold=True), BAD)
    if ip:
        st.text(ip, fit_font(d, ip, x1 - x0, max(7, round(10 * k)), mono=True), MUTED)
    st.draw(y0, y1)


# ---- countdown -----------------------------------------------------------------------------

def draw_countdown(img, n: int, title: str) -> None:
    w, h = img.size
    d = ImageDraw.Draw(img)
    d.rectangle((0, 0, w, h), fill=BG)
    k = _scale(w, h)
    col = {3: BAD, 2: SUN, 1: LEAF}.get(n, SUN)
    label = str(n) if n > 0 else "GO!"

    portrait = _portrait(w, h)
    if portrait:
        r = min(w * 0.42, h * 0.24)
        cx, cy = w / 2, h * 0.5
    else:
        r = max(8, min(h * 0.36, w * 0.25))
        cx, cy = w * 0.3, h * 0.5 + 4 * k

    # rays bursting out from behind the number
    rays = 16
    outer = math.hypot(w, h)
    for i in range(rays):
        if i % 2:
            continue
        a0 = 2 * math.pi * i / rays + n * 0.2
        a1 = a0 + 2 * math.pi / rays
        d.polygon([(cx, cy), (cx + outer * math.cos(a0), cy + outer * math.sin(a0)),
                   (cx + outer * math.cos(a1), cy + outer * math.sin(a1))], fill=mix(BG, col, 0.1))
    d.ellipse((cx - r * 1.18, cy - r * 1.18, cx + r * 1.18, cy + r * 1.18), fill=mix(BG, col, 0.16))
    d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=mix(BG, col, 0.28), outline=col,
              width=max(2, round(5 * k)))
    big = fit_font(d, label, r * 1.6, round(r * 1.5), bold=True)
    text_at(d, cx, cy, label, big, INK, stroke=max(1, round(3 * k)), stroke_fill=mix(BG, col, 0.5))

    if portrait:
        tf = font(max(7, round(12 * k)))
        lines = wrap(d, title or "", tf, w - 12)
        if len(lines) > 2:
            lines = [lines[0], lines[1] + "..."]
        lines = [line if text_size(d, line, tf)[0] <= w - 8 else _clip(d, line, tf, w - 8) for line in lines]
        y = 8 * k
        for line in lines:
            th = text_size(d, "Ag", tf)[1]
            text_at(d, w / 2, y + th / 2, line, tf, MUTED)
            y += th + 2
        gf = fit_font(d, "GET READY", w - 12, round(16 * k), bold=True, mono=True)
        gy = max(y + 4 + text_size(d, "GET READY", gf)[1] / 2, cy - r * 1.18 - 6 * k
                 - text_size(d, "GET READY", gf)[1] / 2)
        text_at(d, w / 2, gy, "GET READY", gf, col)
        # the four lanes as a reminder of what the stick does
        asz = max(8, round(18 * k))
        ay = h - asz / 2 - 22 * k
        if ay - asz / 2 > cy + r * 1.18:
            for i, direction in enumerate(LANES):
                arrow(d, (i + 0.5) * w / 4, ay, asz, direction, ARROW_COLOURS[direction],
                      outline=mix(ARROW_COLOURS[direction], BG, 0.65))
            hf = font(max(7, round(11 * k)))
            if ay + asz / 2 + 4 + text_size(d, "Ag", hf)[1] < h:
                text_at(d, w / 2, h - 10 * k, "push the stick on the beat", fit_font(
                    d, "push the stick on the beat", w - 8, max(7, round(11 * k))), MUTED)
    else:
        x0, x1 = cx + r * 1.2 + 4, w - 4
        if x1 - x0 > 20:
            st = _Stack(d, x0, x1, gap=max(1, round(4 * k)))
            st.text("GET READY", fit_font(d, "GET READY", x1 - x0, round(16 * k), bold=True, mono=True), col)
            st.para(title or "", font(max(7, round(12 * k))), MUTED, max_lines=2)
            st.draw(4, h - 4)


# ---- result -------------------------------------------------------------------------------

def draw_result(img, r: Result) -> None:
    w, h = img.size
    d = ImageDraw.Draw(img)
    d.rectangle((0, 0, w, h), fill=BG)
    k = _scale(w, h)
    grade = r.grade if r.grade in GRADE_COLOURS else "C"
    col = GRADE_COLOURS[grade]
    hdr = _header(d, w, "RESULT", k, right=f"{r.score} pts")

    portrait = _portrait(w, h)
    if portrait:
        br = min(w * 0.3, (h - hdr) * 0.165)
        bx, by = w / 2, hdr + 4 * k + br * 1.32
        stats_box = (10 * k, by + br * 1.32 + 2 * k, w - 10 * k, h - 4)
    else:
        br = max(6, min(((h - hdr) / 2 - 3) / 1.32, w * 0.16))
        bx, by = 3 + br * 1.32, hdr + (h - hdr) / 2
        stats_box = (bx + br * 1.32 + 6, hdr + 2, w - 5, h - 3)

    # the grade badge: rays for S/A, a ring, the letter
    if grade in ("S", "A"):
        for i in range(12):
            a = 2 * math.pi * i / 12
            rr0, rr1 = br * 1.06, br * (1.32 if i % 2 == 0 else 1.2)
            d.line((bx + rr0 * math.cos(a), by + rr0 * math.sin(a),
                    bx + rr1 * math.cos(a), by + rr1 * math.sin(a)), fill=col, width=max(1, round(3 * k)))
    d.ellipse((bx - br, by - br, bx + br, by + br), fill=mix(BG, col, 0.22), outline=col,
              width=max(2, round(4 * k)))
    lf = fit_font(d, grade, br * 1.4, round(br * 1.45), bold=True)
    text_at(d, bx, by + 1, grade, lf, col if grade != "C" else INK, stroke=max(1, round(2 * k)),
            stroke_fill=BG)
    if grade == "S":
        sparkle(d, bx + br * 0.95, by - br * 0.8, 6 * k + 1, INK)
        sparkle(d, bx - br * 0.95, by + br * 0.7, 4 * k + 1, INK)

    x0, y0, x1, y1 = stats_box
    st = _Stack(d, x0, x1, gap=max(1, round(3 * k)))
    if r.aborted:
        st.text("stopped early", fit_font(d, "stopped early", x1 - x0, round(13 * k), bold=True), BAD, pad=3)
    else:
        word = GRADE_WORDS[grade]
        st.text(word, fit_font(d, word, x1 - x0, round(15 * k), bold=True), col, pad=3)

    rf = font(max(7, round(12 * k)), mono=True)
    rows = [("PERFECT", f"{r.perfect}", SUN), ("GOOD", f"{r.good}", LEAF), ("MISS", f"{r.miss}", BAD),
            ("accuracy", f"{r.accuracy * 100:.1f}%", MUTED), ("max combo", f"{r.max_combo}", MUTED)]
    widest = max(text_size(d, a, rf)[0] + text_size(d, b, rf)[0] for a, b, _ in rows)
    if widest + 6 > x1 - x0:
        rf = fit_font(d, "max combo 100.0%", x1 - x0 - 4, getattr(rf, "size", 12), mono=True, min_size=6)
    rh = text_size(d, "Ag", rf)[1] + max(1, round(4 * k))
    for label, value, lc in rows:
        def row(y, label=label, value=value, lc=lc):
            yc = y + rh / 2
            text_left(d, x0, yc, label, rf, lc)
            text_right(d, x1, yc, value, rf, INK)
        st.custom(rh, row)
    st.draw(y0, y1)
