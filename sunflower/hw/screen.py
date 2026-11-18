"""Adafruit Mini PiTFT 1.14" (ST7789, 240x135) for text, plus its two buttons."""

from __future__ import annotations

from .. import config as C  # noqa: F401  (kept for future pin settings)

BG = (255, 248, 225)       # warm cream
FG = (60, 40, 10)
ACCENT = (230, 160, 0)     # sunflower yellow


class Screen:
    W, H = 240, 135

    def __init__(self, sim: bool = False):
        self.sim = sim
        if sim:
            return
        import board
        import digitalio
        from adafruit_rgb_display import st7789
        from PIL import ImageFont
        spi = board.SPI()
        self.disp = st7789.ST7789(
            spi, cs=digitalio.DigitalInOut(board.CE0), dc=digitalio.DigitalInOut(board.D25),
            rst=None, baudrate=64_000_000, width=135, height=240,
            x_offset=53, y_offset=40, rotation=90)
        bl = digitalio.DigitalInOut(board.D22)
        bl.switch_to_output(value=True)
        self.btn_a = digitalio.DigitalInOut(board.D23)
        self.btn_b = digitalio.DigitalInOut(board.D24)
        for b in (self.btn_a, self.btn_b):
            b.switch_to_input()
        font = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
        bold = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
        self.f_title = ImageFont.truetype(bold, 22)
        self.f_body = ImageFont.truetype(font, 18)

    def show(self, title: str, body: str = ""):
        if self.sim:
            lines = [title] + body.splitlines()
            width = max(len(l) for l in lines) + 2
            print("  ┌" + "─" * width + "┐")
            for l in lines:
                print("  │ " + l.ljust(width - 1) + "│")
            print("  └" + "─" * width + "┘")
            return
        from PIL import Image, ImageDraw
        img = Image.new("RGB", (self.W, self.H), BG)
        d = ImageDraw.Draw(img)
        d.rectangle((0, 0, self.W, 6), fill=ACCENT)
        d.text((10, 14), title, font=self.f_title, fill=FG)
        d.multiline_text((10, 50), body, font=self.f_body, fill=FG, spacing=6)
        self.disp.image(img)

    def buttons(self) -> tuple[bool, bool]:
        """(A pressed, B pressed). Buttons are active-low."""
        if self.sim:
            return False, False
        return (not self.btn_a.value, not self.btn_b.value)
