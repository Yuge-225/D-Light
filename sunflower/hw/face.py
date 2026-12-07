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


def draw_progress(draw, x: int, y: int, w: int, h: int, frac: float):
    draw.rectangle((x, y, x + w - 1, y + h - 1), outline=1)
    fill = round((w - 2) * max(0.0, min(1.0, frac)))
    if fill > 0:
        draw.rectangle((x + 1, y + 1, x + fill, y + h - 2), fill=1)


def draw_promise(draw, w: int, h: int, minutes: int):
    """Morning: small happy face | 'PROMISE' + big minutes."""
    fw = 34
    draw_face(draw, fw, h, "happy")
    draw.line((fw + 1, 2, fw + 1, h - 3), fill=1)
    x = fw + 5
    draw.text((x, -1), "SUN PROMISE", fill=1)
    draw.text((x, 10), f"< {minutes:3d} min >", fill=1)
    draw.text((x, 20), "press=promise", fill=1)


def draw_replay(draw, w: int, h: int, face: str, clock: str, total_min: float, target_min: float,
                outside: bool, footer: str = "replay today"):
    """Replay today: small face | clock (+ sun when outside) / progress bar toward the promise."""
    fw = 34
    draw_face(draw, fw, h, face)
    draw.line((fw + 1, 2, fw + 1, h - 3), fill=1)
    x = fw + 5
    draw.text((x, -1), clock, fill=1)
    if outside:                                   # little sun next to the clock
        cx, cy = x + 40, 3
        draw.ellipse((cx - 2, cy - 2, cx + 2, cy + 2), fill=1)
        for dx, dy in ((-4, 0), (4, 0), (0, -4), (0, 4)):
            draw.point((cx + dx, cy + dy), fill=1)
    m = f"{total_min:.0f}/{target_min:.0f}m"
    draw.text((w - 6 * len(m) - 1, -1), m, fill=1)
    draw_progress(draw, x, 11, w - x - 1, 8, total_min / max(1.0, target_min))
    draw.text((x, 20), footer[:14], fill=1)


class Face:
    def __init__(self, sim: bool = False):
        self.sim = sim
        self.current = None
        self.shown_at = 0.0               # when the current face started (its animation's t = 0)
        self._last_tick = -1e9
        self._last_bytes = None           # the frame on the OLED now, to skip writes that change nothing
        self._fails, self._retry_at = 0, 0.0  # failed writes in a row; no write before this time
        self.ok = not sim                 # the OLED took the last frame
        if not sim:
            import board
            import adafruit_ssd1306
            bus = board.I2C()
            if C.OLED_MUX_CHANNEL is not None:
                import adafruit_tca9548a
                bus = adafruit_tca9548a.TCA9548A(bus, address=C.MUX_ADDRESS)[C.OLED_MUX_CHANNEL]
            try:
                self.oled = adafruit_ssd1306.SSD1306_I2C(
                    C.OLED_WIDTH, C.OLED_HEIGHT, bus, addr=C.OLED_ADDRESS)
            except (OSError, ValueError) as e:   # unplugged (ValueError = no answer at the address): keep running, print faces
                print(f"  [face] OLED not found on mux ch {C.OLED_MUX_CHANNEL} ({e}); faces go to the log")
                self.sim = True
                self.ok = False

    def _push(self, img):
        """Write a frame. A failed write (a glitch on the shared I2C bus, a loose cable) no
        longer turns the OLED off for good: it waits a moment, sets the display up again and
        carries on. Only after many failures in a row does it give up (faces to the log)."""
        import time
        now = time.monotonic()
        if now < self._retry_at:
            return
        try:
            if self._fails:
                self.oled.init_display()          # after a glitch the display may need its setup again
            self.oled.image(img)
            self.oled.show()
            self._last_bytes = img.tobytes()
            if self._fails:
                print(f"  [face] OLED back after {self._fails} failed write(s)")
            self._fails = 0
            self.ok = True
        except OSError as e:
            self._fails += 1
            self.ok = False
            self._last_bytes = None
            if self._fails in (1, 10):
                print(f"  [face] OLED write failed ({e}); trying again")
            if self._fails >= 200:                # gone for real: faces go to the log
                print("  [face] OLED keeps failing; faces go to the log from now on")
                self.sim = True
            self._retry_at = now + min(5.0, 0.5 * self._fails)

    def show(self, face: str):
        if face == self.current:
            return
        import time
        self.current = face
        self.shown_at = time.monotonic()
        if self.sim:
            print(f"  [face] {face}")
            return
        from PIL import Image, ImageDraw
        from .face_anim import MOODS, render
        if face in MOODS and C.FACE_ANIMATE:
            img = render(face, 0.0)
        else:
            img = Image.new("1", (C.OLED_WIDTH, C.OLED_HEIGHT))
            draw_face(ImageDraw.Draw(img), C.OLED_WIDTH, C.OLED_HEIGHT, face)
        self._push(img)

    def tick(self, now: float, look: float | None = None, **kw):
        """Next animation frame of the current face (call from the main loop: the OLED shares the
        I2C bus). look: -1..1 where the person is, None = nobody; kw: breath, beat, side
        (face_anim.render). Writes only when it changed."""
        from .face_anim import MOODS, render
        if (self.sim or not C.FACE_ANIMATE or self.current not in MOODS
                or now - self._last_tick < 1.0 / C.FACE_FPS):
            return
        self._last_tick = now
        img = render(self.current, now - self.shown_at, look, **kw)
        if img.tobytes() != self._last_bytes:
            self._push(img)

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
        self._push(img)

    def show_promise(self, minutes: int):
        self.current = "promise"
        if self.sim:
            print(f"  [oled] SUN PROMISE  < {minutes} min >  press = promise")
            return
        from PIL import Image, ImageDraw
        img = Image.new("1", (C.OLED_WIDTH, C.OLED_HEIGHT))
        draw_promise(ImageDraw.Draw(img), C.OLED_WIDTH, C.OLED_HEIGHT, minutes)
        self._push(img)

    def show_card(self, face: str, total_min: float, target_min: float, footer: str, title: str = "Today",
                  sun: bool = False):
        """Info card: bright minutes toward the promise (idle card, or the transfer animation)."""
        self.current = "card"
        if self.sim:
            print(f"  [oled] {face:8s} {title} {total_min:.0f}/{target_min:.0f}m  {footer}")
            return
        from PIL import Image, ImageDraw
        img = Image.new("1", (C.OLED_WIDTH, C.OLED_HEIGHT))
        draw_replay(ImageDraw.Draw(img), C.OLED_WIDTH, C.OLED_HEIGHT, face, title, total_min, target_min,
                    sun, footer)
        self._push(img)

    def show_replay(self, face: str, clock: str, total_min: float, target_min: float, outside: bool):
        self.current = "replay"
        if self.sim:
            n = round(10 * min(1.0, total_min / max(1.0, target_min)))
            print(f"  [oled] {face:8s} {clock} {'sun' if outside else '   '} "
                  f"[{'#' * n}{'.' * (10 - n)}] {total_min:.0f}/{target_min:.0f}m")
            return
        from PIL import Image, ImageDraw
        img = Image.new("1", (C.OLED_WIDTH, C.OLED_HEIGHT))
        draw_replay(ImageDraw.Draw(img), C.OLED_WIDTH, C.OLED_HEIGHT, face, clock, total_min, target_min, outside)
        self._push(img)
