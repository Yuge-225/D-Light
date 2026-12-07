"""Where the frames go: the Mini PiTFT on jarvis, the terminal, PNG files, or nowhere.

All implement contract.Screen (width, height, show(img), close()). Only TftScreen
touches hardware, and it imports Blinka lazily in __init__.
"""

from __future__ import annotations

import os
import shutil
import sys
import threading
import time

from PIL import Image

_RESAMPLE = getattr(Image, "Resampling", Image)


def _log(msg: str) -> None:
    print(f"[rhythm] {msg}", flush=True)


def _fit(img, w, h):
    """img as an RGB image of exactly w x h (game frames normally already are)."""
    if img.mode != "RGB":
        img = img.convert("RGB")
    if img.size != (w, h):
        img = img.resize((w, h), _RESAMPLE.NEAREST)
    return img


class TftUnavailable(RuntimeError):
    """The Mini PiTFT could not be set up (no Blinka, no SPI, not a Pi). The caller falls back."""


# RGB888 -> RGB565, big-endian, as adafruit_rgb_display's color565(): (r & 0xF8) << 8 | (g & 0xFC) << 3 | b >> 3.
# Split into its two bytes so Pillow can build each one with lookup tables (no numpy, no per-pixel Python):
# high byte = (r & 0xF8) | (g >> 5), low byte = ((g & 0x1C) << 3) | (b >> 3). The bit ranges never overlap,
# so adding the two parts (ImageChops.add, which clips at 255) is the same as OR-ing them.
_LUT_R_HI = [v & 0xF8 for v in range(256)]
_LUT_G_HI = [v >> 5 for v in range(256)]
_LUT_G_LO = [(v & 0x1C) << 3 for v in range(256)]
_LUT_B_LO = [v >> 3 for v in range(256)]


def pack_rgb565(img) -> bytes:
    """The bytes adafruit_rgb_display's image() would send for img (row-major, 2 bytes per pixel,
    high byte first), built in Pillow's C code: about 0.3 ms for 135 x 240 instead of ~17 ms."""
    from PIL import ImageChops

    r, g, b = img.convert("RGB").split()
    hi = ImageChops.add(r.point(_LUT_R_HI), g.point(_LUT_G_HI))
    lo = ImageChops.add(g.point(_LUT_G_LO), b.point(_LUT_B_LO))
    return Image.merge("LA", (hi, lo)).tobytes()


class TftScreen:
    """jarvis's Mini PiTFT (ST7789, 135 x 240), set up as in CONTRACT.md "Facts about jarvis".

    show() never waits for the SPI push: it hands the frame to a worker thread that always
    sends the newest frame (frames that arrive while a push runs replace each other). Without
    this, a 40-60 ms push would stop the game loop from reading the stick, and presses would be
    stamped late or lost (the stick is read only between pushes).

    The push itself uses a Pillow-only RGB565 conversion and the display's block write when it
    can (fast=True, the default; set DLIGHT_RHYTHM_TFT_FAST=0 to turn it off). Without numpy,
    adafruit_rgb_display's image() converts each pixel in Python. If the fast path fails with a
    TypeError/AttributeError (another library version), it falls back to disp.image() for good.

    Stop piscreen.service first, it drives the same screen. Raises TftUnavailable from
    __init__ if the hardware or its libraries are missing. `disp` and `backlight` can be given
    (tests); then no hardware library is imported."""

    def __init__(self, rotation: int = 0, *, fast: bool | None = None, disp=None, backlight=None):
        self.rotation = rotation
        self.width, self.height = (240, 135) if rotation in (90, 270) else (135, 240)
        self.failed = False
        self._closed = False
        if fast is None:
            fast = os.environ.get("DLIGHT_RHYTHM_TFT_FAST", "1").strip() not in ("0", "no", "off", "false")
        self.fast = fast
        # push statistics (worker thread): count, total seconds, and a smoothed recent duration
        self.pushes = 0
        self.push_s_total = 0.0
        self.push_s_max = 0.0
        self._push_ema: float | None = None
        if disp is not None:
            self.disp, self.backlight = disp, backlight
        else:
            try:
                import board
                from digitalio import DigitalInOut
                from adafruit_rgb_display import st7789

                self.disp = st7789.ST7789(
                    board.SPI(), cs=DigitalInOut(board.D5), dc=DigitalInOut(board.D25), rst=None,
                    baudrate=64_000_000, width=135, height=240, x_offset=53, y_offset=40)
                self.backlight = DigitalInOut(board.D22)
                self.backlight.switch_to_output(value=True)
            except (ImportError, OSError, RuntimeError, ValueError, AttributeError, NotImplementedError) as e:
                raise TftUnavailable(f"Mini PiTFT unavailable: {type(e).__name__}: {e}") from e
        self._cv = threading.Condition()
        self._next = None          # newest frame not yet pushed
        self._busy = False         # a push is running
        self._stopping = False
        self._worker = threading.Thread(target=self._run, name="tft-push", daemon=True)
        self._worker.start()

    # --- the push (worker thread) ------------------------------------------------------------

    def _push(self, img) -> None:
        if self.fast:
            try:
                if self.rotation:
                    img = img.rotate(self.rotation, expand=True)     # as disp.image() does
                w, h = img.size
                self.disp._block(0, 0, w - 1, h - 1, pack_rgb565(img))
                return
            except (TypeError, AttributeError) as e:
                self.fast = False
                _log(f"TFT fast push not supported here ({type(e).__name__}: {e}); using disp.image()")
        self.disp.image(img, self.rotation)

    def _run(self) -> None:
        while True:
            with self._cv:
                while self._next is None and not self._stopping:
                    self._cv.wait()
                if self._stopping:
                    self._next = None
                    self._cv.notify_all()
                    return
                img, self._next = self._next, None
                self._busy = True
            try:
                t = time.monotonic()
                self._push(img)
                dt = time.monotonic() - t
                self.pushes += 1
                self.push_s_total += dt
                self.push_s_max = max(self.push_s_max, dt)
                self._push_ema = dt if self._push_ema is None else 0.8 * self._push_ema + 0.2 * dt
            except Exception as e:  # noqa: BLE001 - a dead worker would freeze the screen silently
                self.failed = True
                _log(f"TFT stopped working ({type(e).__name__}: {e}); not drawing to it any more")
            finally:
                with self._cv:
                    self._busy = False
                    self._cv.notify_all()

    # --- Screen ------------------------------------------------------------------------------

    @property
    def mean_push_s(self) -> float:
        return self.push_s_total / self.pushes if self.pushes else 0.0

    @property
    def latency_s(self) -> float:
        """Rough time from show() to the picture on the glass (recent push duration), for drawing
        arrows a little ahead. 0.0 until a push has been measured."""
        return self._push_ema or 0.0

    def show(self, image) -> None:
        if self.failed or self._closed:
            return
        img = _fit(image, self.width, self.height)
        if img is image:
            img = image.copy()     # the caller may draw on its image again; the push happens later
        with self._cv:
            self._next = img
            self._cv.notify_all()

    def flush(self, timeout: float = 2.0) -> bool:
        """Wait until every frame given to show() has been pushed. True if it finished in time."""
        deadline = time.monotonic() + timeout
        with self._cv:
            while (self._next is not None or self._busy) and not self.failed:
                left = deadline - time.monotonic()
                if left <= 0:
                    return False
                self._cv.wait(left)
        return True

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        with self._cv:
            self._stopping = True          # a frame not yet pushed is dropped: the screen is blanked
            self._cv.notify_all()
        self._worker.join(timeout=2.0)
        try:
            if not self.failed:
                self.disp.image(Image.new("RGB", (self.width, self.height)), self.rotation)
        except (OSError, RuntimeError, ValueError) as e:
            _log(f"could not blank the TFT ({type(e).__name__}: {e})")
        try:
            self.backlight.value = False
        except (OSError, RuntimeError, ValueError, AttributeError) as e:
            _log(f"could not turn the TFT backlight off ({type(e).__name__}: {e})")


class TerminalScreen:
    """Draws frames in the terminal with upper-half-block glyphs: each character cell is two
    pixels, the top one as the 24-bit foreground colour and the bottom one as the background.
    Redraws in place (cursor home), at most ~20 times a second; a frame that comes too soon
    is kept and drawn a moment later, so the last frame (the result) always appears.

    Rows end in "\\r\\n" because KeyboardInput puts the terminal in raw mode (no CR on LF)."""

    MIN_INTERVAL_S = 0.05

    def __init__(self, w: int = 135, h: int = 240, cols: int | None = None, *, stream=None):
        self.width, self.height = w, h
        self._stream = stream
        if cols is None:
            size = shutil.get_terminal_size((80, 24))
            # leave a line for the cursor; each text row shows two pixel rows
            scale = min(size.columns / w, (size.lines - 1) * 2 / h, 1.0)
        else:
            scale = min(cols / w, 1.0) if cols > 0 else 1.0
        self.cols = max(8, int(w * scale))
        self.pix_rows = max(2, int(round(h * self.cols / w)))
        self.pix_rows += self.pix_rows % 2
        self.rows = self.pix_rows // 2
        self._lock = threading.Lock()
        self._last = 0.0
        self._pending = None
        self._timer = None
        self._started = False
        self._closed = False

    @property
    def stream(self):
        return self._stream if self._stream is not None else sys.stdout

    def show(self, image) -> None:
        with self._lock:
            if self._closed:
                return
            now = time.monotonic()
            wait = self.MIN_INTERVAL_S - (now - self._last)
            if wait > 0:
                self._pending = image.copy()
                if self._timer is None:
                    self._timer = threading.Timer(wait, self._flush)
                    self._timer.daemon = True
                    self._timer.start()
                return
            self._pending = None
            self._draw(image)

    def _flush(self) -> None:
        with self._lock:
            self._timer = None
            if self._closed or self._pending is None:
                return
            img, self._pending = self._pending, None
            self._draw(img)

    def _draw(self, image) -> None:
        small = image.convert("RGB").resize((self.cols, self.pix_rows), _RESAMPLE.BOX)
        px = small.load()
        out = []
        if not self._started:
            out.append("\x1b[2J\x1b[?25l")
            self._started = True
        out.append("\x1b[H")
        for row in range(self.rows):
            last_fg = last_bg = None
            parts = []
            for x in range(self.cols):
                fg, bg = px[x, 2 * row], px[x, 2 * row + 1]
                if fg != last_fg:
                    parts.append("\x1b[38;2;%d;%d;%dm" % fg)
                    last_fg = fg
                if bg != last_bg:
                    parts.append("\x1b[48;2;%d;%d;%dm" % bg)
                    last_bg = bg
                parts.append("▀")
            out.append("".join(parts))
            out.append("\x1b[0m\r\n")
        try:
            self.stream.write("".join(out))
            self.stream.flush()
        except (OSError, ValueError):
            pass
        self._last = time.monotonic()

    def close(self) -> None:
        with self._lock:
            if self._closed:
                return
            if self._timer is not None:
                self._timer.cancel()
                self._timer = None
            if self._pending is not None:
                img, self._pending = self._pending, None
                self._draw(img)
            self._closed = True
            if not self._started:
                return
            try:
                self.stream.write(f"\x1b[0m\x1b[{self.rows + 1};1H\x1b[?25h\r\n")
                self.stream.flush()
            except (OSError, ValueError):
                pass


class PngScreen:
    """Saves every Nth frame as out_dir/frame_00001.png (named by frame number, 1-based).
    close() also saves the last frame if it was skipped, so a round's result is always kept."""

    def __init__(self, out_dir: str, w: int = 135, h: int = 240, every: int = 10):
        self.out_dir, self.width, self.height = out_dir, w, h
        self.every = max(1, int(every))
        self.frames = 0
        self.saved = 0
        self.failed = False
        self._last = None
        try:
            os.makedirs(out_dir, exist_ok=True)
        except OSError as e:
            self.failed = True
            _log(f"cannot write PNG frames to {out_dir} ({e}); frames will be discarded")

    def _save(self, img, n) -> None:
        if self.failed:
            return
        try:
            img.save(os.path.join(self.out_dir, f"frame_{n:05d}.png"))
            self.saved += 1
        except OSError as e:
            self.failed = True
            _log(f"cannot write PNG frames to {self.out_dir} ({e}); frames will be discarded")

    def show(self, image) -> None:
        self.frames += 1
        if (self.frames - 1) % self.every == 0:
            self._save(image, self.frames)
            self._last = None
        else:
            self._last = (image.copy(), self.frames)

    def close(self) -> None:
        if self._last is not None:
            img, n = self._last
            self._last = None
            self._save(img, n)


class NullScreen:
    """Discards frames; counts them in .frames."""

    def __init__(self, w: int = 135, h: int = 240):
        self.width, self.height = w, h
        self.frames = 0

    def show(self, image) -> None:
        self.frames += 1

    def close(self) -> None:
        pass
