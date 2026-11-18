"""Sunflower face on the small I2C OLED (SSD1306)."""

from __future__ import annotations

from .. import config as C

FACES = ("neutral", "happy", "sad", "sleepy", "worried", "surprised", "blink")


def draw_face(draw, w: int, h: int, face: str, x0: int = 0, y0: int = 0):
    """Draw `face` with PIL ImageDraw in the w x h box at (x0, y0) of a 1-bit canvas."""
    cx, cy = x0 + w // 2, y0 + h // 2
    ex = w // 6                     # eye x offset from center
    ey = cy - h // 6                # eye y
    r = max(2, h // 8)              # eye radius
    mw = w // 6                     # mouth half width
    my = cy + h // 5                # mouth y

    def eye(x, kind):
        if kind == "open":
            draw.ellipse((x - r, ey - r, x + r, ey + r), fill=1)
        elif kind == "closed":
            draw.line((x - r, ey, x + r, ey), fill=1, width=2)
        elif kind == "happy":       # ^ shape
            draw.line((x - r, ey + r // 2, x, ey - r // 2), fill=1, width=2)
            draw.line((x, ey - r // 2, x + r, ey + r // 2), fill=1, width=2)
        elif kind == "sad":         # droopy lids
            draw.ellipse((x - r, ey - r, x + r, ey + r), fill=1)
            draw.rectangle((x - r, ey - r, x + r, ey - 1), fill=0)
        elif kind == "big":
            draw.ellipse((x - r - 1, ey - r - 1, x + r + 1, ey + r + 1), outline=1, width=2)

    eyes = {"neutral": "open", "happy": "happy", "sad": "sad", "sleepy": "closed",
            "worried": "open", "surprised": "big", "blink": "closed"}[face]
    eye(cx - ex, eyes)
    eye(cx + ex, eyes)

    if face == "happy":
        draw.arc((cx - mw, my - h // 4, cx + mw, my + h // 8), 20, 160, fill=1, width=2)
    elif face == "sad":
        draw.arc((cx - mw, my, cx + mw, my + h // 3), 200, 340, fill=1, width=2)
    elif face == "worried":
        for i in range(4):          # wavy mouth
            x0 = cx - mw + i * mw // 2
            draw.line((x0, my + (i % 2) * 2, x0 + mw // 2, my + ((i + 1) % 2) * 2), fill=1)
    elif face == "surprised":
        draw.ellipse((cx - 3, my - 3, cx + 3, my + 3), outline=1)
    elif face == "sleepy":
        draw.line((cx - mw // 2, my, cx + mw // 2, my), fill=1)
        draw.text((x0 + w - 8, y0), "z", fill=1)
    else:
        draw.line((cx - mw // 2, my, cx + mw // 2, my), fill=1, width=2)


def draw_review(draw, w: int, h: int, face: str, label: str, minutes: float | None,
                scores: list, selected: int):
    """Week review screen: small face | day label + minutes / 7 bars (oldest..today).

    scores: 7 values 0..1 (None = no data); selected: index into scores.
    """
    fw = 34                                       # face column width
    draw_face(draw, fw, h, face)
    draw.line((fw + 1, 2, fw + 1, h - 3), fill=1)
    x = fw + 5
    draw.text((x, -1), label[:10], fill=1)        # built-in 6x8 font
    if minutes is not None:
        m = f"{minutes:.0f}m"
        draw.text((w - 6 * len(m) - 3, -1), m, fill=1)
    n = len(scores)
    bw = (w - x - 1) // n                         # bar slot width
    base = h - 1
    top = 11
    for i, sc in enumerate(scores):
        bx = x + i * bw
        if sc is None:
            draw.point((bx + bw // 2, base - 1), fill=1)       # dot = no data
        else:
            bh = max(1, round((base - top - 1) * min(1.0, sc)))
            draw.rectangle((bx + 2, base - bh, bx + bw - 3, base), fill=1)
        if i == selected:
            draw.rectangle((bx, top - 1, bx + bw - 1, base), outline=1)


class Face:
    def __init__(self, sim: bool = False):
        self.sim = sim
        self.current = None
        if not sim:
            import board
            import adafruit_ssd1306
            bus = board.I2C()
            if C.OLED_MUX_CHANNEL is not None:
                import adafruit_tca9548a
                bus = adafruit_tca9548a.TCA9548A(bus, address=C.MUX_ADDRESS)[C.OLED_MUX_CHANNEL]
            self.oled = adafruit_ssd1306.SSD1306_I2C(
                C.OLED_WIDTH, C.OLED_HEIGHT, bus, addr=C.OLED_ADDRESS)

    def show(self, face: str):
        if face == self.current:
            return
        self.current = face
        if self.sim:
            print(f"  [face] {face}")
            return
        from PIL import Image, ImageDraw
        img = Image.new("1", (C.OLED_WIDTH, C.OLED_HEIGHT))
        draw_face(ImageDraw.Draw(img), C.OLED_WIDTH, C.OLED_HEIGHT, face)
        self.oled.image(img)
        self.oled.show()

    def show_review(self, face: str, label: str, minutes, scores: list, selected: int):
        self.current = f"review:{face}"           # differs from any face, so show() redraws
        if self.sim:
            bars = "".join("." if s is None else " ▁▂▃▄▅▆▇█"[min(8, round(s * 8))] for s in scores)
            mark = " " * selected + "^"
            m = "" if minutes is None else f" {minutes:.0f}m"
            print(f"  [oled] {face:8s} {label}{m}  |{bars}|\n  [oled]                      {mark}")
            return
        from PIL import Image, ImageDraw
        img = Image.new("1", (C.OLED_WIDTH, C.OLED_HEIGHT))
        draw_review(ImageDraw.Draw(img), C.OLED_WIDTH, C.OLED_HEIGHT, face, label, minutes, scores, selected)
        self.oled.image(img)
        self.oled.show()
