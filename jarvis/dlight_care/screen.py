"""Drawing the care controller on the Mini PiTFT (135 x 240, portrait).

render(view, frame) turns flow.Flow.view() into a PIL image; the backends
put it on the real screen (jarvis) or into PNG files (the Mac, tests).
The palette is the web flower's (static/index.html), on a dark ground:
a small backlit screen held in the hand reads better dark.
"""

import math
import os

from PIL import Image, ImageDraw, ImageFont

W, H = 135, 240

# From the web page's palette, darkened for a backlit screen.
BG = (27, 21, 12)            # soil
PANEL = (48, 38, 24)
LINE = (82, 68, 46)
INK = (251, 246, 233)        # the page's --bg, as text
MUTED = (184, 168, 138)
SUN = (245, 184, 46)         # --sun
SUN_DEEP = (224, 144, 27)
LEAF = (111, 186, 88)        # --leaf, lifted for a dark ground
BAD = (232, 112, 84)         # --bad, lifted
WATER = (90, 169, 230)
WATER_DIM = (40, 78, 110)
TONE = {"good": LEAF, "warn": SUN, "bad": BAD}

LABELS = {"water": "Water", "soil": "New soil", "pet": "Pet"}

_FONT_DIRS = ("/usr/share/fonts/truetype/dejavu", "/Library/Fonts", "/System/Library/Fonts/Supplemental")
_fonts = {}


def font(size, bold=False, mono=False):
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
                    f = ImageFont.truetype(p, size)
                    break
            if f:
                break
        _fonts[key] = f or ImageFont.load_default(size)
    return _fonts[key]


def text_w(d, s, f):
    return d.textlength(s, font=f)


def center(d, y, s, f, fill):
    d.text(((W - text_w(d, s, f)) / 2, y), s, font=f, fill=fill)


def wrap(d, s, f, width):
    words, lines, cur = s.split(), [], ""
    for w in words:
        trial = (cur + " " + w).strip()
        if text_w(d, trial, f) <= width:
            cur = trial
        else:
            if cur:
                lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


# ---- pieces ---------------------------------------------------------------------------

def header(d, v, title):
    d.text((8, 6), title, font=font(12, bold=True, mono=True), fill=SUN)
    on = v["online"]
    dot = LEAF if on else BAD
    d.ellipse((W - 14, 9, W - 8, 15), fill=dot)
    if not on:
        d.text((W - 60, 5), "offline", font=font(10, mono=True), fill=BAD)
    d.line((8, 24, W - 8, 24), fill=LINE)


def moisture_bar(d, y, moisture, after=None, ideal=(55, 85), words=False):
    """Horizontal pot gauge: water now, water after the pour, the ideal band."""
    x0, x1, h = 10, W - 10, 12
    span = x1 - x0
    px = lambda pct: x0 + span * max(0, min(100, pct)) / 100
    d.rounded_rectangle((x0, y, x1, y + h), radius=3, fill=PANEL)
    if after is not None and after > moisture:
        d.rounded_rectangle((x0, y, px(after), y + h), radius=3,
                            fill=BAD if after > 100 else WATER_DIM)
    if moisture > 0:
        d.rounded_rectangle((x0, y, max(x0 + 3, px(moisture)), y + h), radius=3, fill=WATER)
    if not words:
        a, b = px(ideal[0]), px(ideal[1])
        d.line((a, y - 4, b, y - 4), fill=LEAF, width=2)
        d.line((a, y - 6, a, y - 2), fill=LEAF, width=2)
        d.line((b, y - 6, b, y - 2), fill=LEAF, width=2)


def drop(d, cx, cy, r, fill):
    """A water drop: a circle with a point on top."""
    d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=fill)
    d.polygon([(cx - r * 0.72, cy - r * 0.7), (cx + r * 0.72, cy - r * 0.7), (cx, cy - r * 2.1)], fill=fill)


# ---- screens --------------------------------------------------------------------------

def home(d, v, frame, words):
    header(d, v, "D-LIGHT")
    c = v["care"]
    if c:
        if words:
            d.text((10, 32), c["moisture_word"], font=font(24, bold=True), fill=WATER)
        else:
            d.text((10, 30), f"{c['moisture']}", font=font(30, bold=True, mono=True), fill=WATER)
            w = text_w(d, f"{c['moisture']}", font(30, bold=True, mono=True))
            d.text((12 + w, 44), "%", font=font(13, mono=True), fill=WATER)
            d.text((W - 10 - text_w(d, c["moisture_word"], font(11)), 46), c["moisture_word"],
                   font=font(11), fill=MUTED)
        moisture_bar(d, 72, c["moisture"], ideal=c["ideal"], words=words)
        soil_col = BAD if c["flags"]["tired_soil"] else MUTED
        d.text((10, 92), f"soil {c['soil']}%", font=font(11, mono=True), fill=soil_col)
        mood = "sulking" if v["sulking"] else (v["mood"] or "")
        d.text((W - 10 - text_w(d, mood, font(11)), 92), mood, font=font(11),
               fill=BAD if v["sulking"] or mood == "wilting" else MUTED)
    elif v["online"]:
        center(d, 50, "loading...", font(12), MUTED)
    else:
        for i, line in enumerate(wrap(d, "Can't reach the flower. Check its Pi is on.", font(12), W - 20)):
            d.text((10, 36 + 16 * i), line, font=font(12), fill=MUTED)

    y0, row = 120, 36
    for i, key in enumerate(v["menu"]):
        y = y0 + i * (row + 4)
        sel = i == v["cursor"]
        live = v["online"]
        if sel:
            d.rounded_rectangle((6, y, W - 6, y + row), radius=8, fill=SUN if live else LINE)
        else:
            d.rounded_rectangle((6, y, W - 6, y + row), radius=8, outline=LINE)
        col = BG if sel and live else (INK if live else MUTED)
        d.text((18, y + 9), LABELS[key], font=font(15, bold=sel), fill=col)
        if sel:
            d.text((W - 24, y + 8), ">", font=font(15, bold=True), fill=col)


def water(d, v, frame, words):
    header(d, v, "WATER")
    ml, max_ml = v.get("ml", 0), v.get("max_ml", 400)
    cx, cy, r = W // 2, 82, 46
    # the dial: a ring that fills as the stick goes round
    d.ellipse((cx - r, cy - r, cx + r, cy + r), outline=PANEL, width=8)
    if ml > 0:
        d.arc((cx - r, cy - r, cx + r, cy + r), -90, -90 + 360 * ml / max_ml, fill=WATER, width=8)
        a = math.radians(-90 + 360 * ml / max_ml)
        tx, ty = cx + r * math.cos(a), cy + r * math.sin(a)
        d.ellipse((tx - 6, ty - 6, tx + 6, ty + 6), fill=INK)
    f = font(28, bold=True, mono=True)
    center(d, cy - 20, f"{ml}", f, INK)
    center(d, cy + 12, "ml", font(12, mono=True), MUTED)

    c = v.get("care")
    if c:
        after = v.get("after", c["moisture"])
        moisture_bar(d, 150, c["moisture"], after, c["ideal"], words)
        if words:
            tag = "soaked!" if after > 100 else "wet" if after > c["ideal"][1] else "moist" if after >= c["ideal"][0] else "dry"
            center(d, 168, f"pot: {tag}", font(12), BAD if after > 100 else MUTED)
        else:
            s = f"{c['moisture']}% > {min(100, round(after))}%" + ("+" if after > 100 else "")
            col = BAD if after > 100 else (LEAF if c["ideal"][0] <= after <= c["ideal"][1] else MUTED)
            center(d, 168, s, font(12, mono=True), col)
    if v.get("sending"):
        center(d, 202, "pouring...", font(13, bold=True), WATER)
    else:
        center(d, 194, "circle the stick", font(11), MUTED)
        center(d, 208, "clockwise = more", font(11), MUTED)
        center(d, 224, "press to pour" if ml else "back: top button", font(11, bold=bool(ml)), SUN if ml else MUTED)


def confirm(d, v, frame, words):
    header(d, v, "NEW SOIL")
    c = v["care"] or {}
    soil = c.get("soil")
    if soil is not None:
        d.text((10, 36), f"{soil}", font=font(30, bold=True, mono=True), fill=BAD if soil < 40 else INK)
        w = text_w(d, f"{soil}", font(30, bold=True, mono=True))
        d.text((12 + w, 50), "% soil", font=font(12, mono=True), fill=MUTED)
        d.rounded_rectangle((10, 80, W - 10, 90), radius=3, fill=PANEL)
        d.rounded_rectangle((10, 80, 10 + (W - 20) * soil / 100, 90), radius=3, fill=LEAF if soil >= 40 else BAD)
    for i, line in enumerate(wrap(d, "Swap the old soil for fresh. The pot starts half wet.", font(12), W - 20)):
        d.text((10, 106 + 16 * i), line, font=font(12), fill=INK)
    d.rounded_rectangle((6, 190, W - 6, 224), radius=8, fill=SUN)
    center(d, 199, "press: swap", font(14, bold=True), BG)
    center(d, 228, "top button: back", font(10), MUTED)


def heart(d, cx, cy, r, fill):
    d.ellipse((cx - 2 * r, cy - r, cx, cy + r * 0.2), fill=fill)
    d.ellipse((cx, cy - r, cx + 2 * r, cy + r * 0.2), fill=fill)
    d.polygon([(cx - 2 * r + 1, cy - r * 0.2), (cx + 2 * r - 1, cy - r * 0.2), (cx, cy + 1.6 * r)], fill=fill)


def sending(d, v, frame, words):
    if v.get("ml") is not None:
        return water(d, v, frame, words)
    header(d, v, "D-LIGHT")
    heart(d, W // 2, 96, 14 * (1 + 0.15 * math.sin(frame * 0.6)), SUN)   # beats while the flower answers
    center(d, 150, "one moment...", font(13), MUTED)


def result(d, v, frame, words):
    header(d, v, "D-LIGHT")
    tone = TONE.get(v.get("tone"), SUN)
    if v.get("action") == "water":
        drop(d, W // 2, 58, 13, tone)
    elif v.get("action") == "soil":
        d.rounded_rectangle((W // 2 - 20, 46, W // 2 + 20, 70), radius=5, fill=tone)
        d.polygon([(W // 2 - 24, 46), (W // 2 + 24, 46), (W // 2 + 20, 40), (W // 2 - 20, 40)], fill=tone)
    else:
        heart(d, W // 2, 54, 10, tone)
    hf = font(20, bold=True)
    center(d, 84, v.get("headline", ""), hf, tone)
    y = 114
    for line in wrap(d, f"“{v.get('line', '')}”", font(12), W - 20)[:6]:
        d.text((10, y), line, font=font(12), fill=INK)
        y += 16
    c = v.get("care")
    if c and v.get("action") == "water" and not words:
        center(d, 196, f"pot now {c['moisture']}%", font(11, mono=True), MUTED)
    if v.get("flower_moved") is False:
        center(d, 210, "(the flower didn't move)", font(10), MUTED)
    center(d, 226, "press: done", font(10), MUTED)


SCREENS = {"home": home, "water": water, "confirm": confirm, "sending": sending, "result": result}


def render(v, frame=0, words=False):
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    SCREENS[v["screen"]](d, v, frame, words)
    return img


# ---- backends -------------------------------------------------------------------------

class PngScreen:
    """For the Mac and tests: writes each new frame to a file."""

    def __init__(self, path):
        self.path = path

    def show(self, img):
        img.save(self.path)

    def off(self):
        pass


class TftScreen:
    """The Mini PiTFT on jarvis (wiring in memory: CS GPIO5, DC GPIO25, backlight GPIO22)."""

    def __init__(self, rotation=0):
        import board
        import digitalio
        import adafruit_rgb_display.st7789 as st7789

        self.disp = st7789.ST7789(
            board.SPI(), cs=digitalio.DigitalInOut(board.D5), dc=digitalio.DigitalInOut(board.D25),
            rst=None, baudrate=64_000_000, width=135, height=240, x_offset=53, y_offset=40)
        self.backlight = digitalio.DigitalInOut(board.D22)
        self.backlight.switch_to_output(value=True)
        self.rotation = rotation

    def show(self, img):
        self.disp.image(img, self.rotation)

    def off(self):
        self.disp.image(Image.new("RGB", (W, H)), self.rotation)
        self.backlight.value = False
