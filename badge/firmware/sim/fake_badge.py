"""Fake hardware, so the badge firmware runs on a computer.

Not installed on the board. It loads the real code.py, check_console.py,
dlight_log.py and dlight_demo.py from the folder above and gives them stand-ins
for the CircuitPython modules (board, alarm, digitalio, supervisor,
microcontroller, time, the sensor and gauge libraries, the display). Nothing in
the firmware is changed or patched for this.

    badge = Badge()
    badge.press(0, at=badge.clock + 30, hold=2.6)   # hold D1 for 2.6 s
    badge.run(seconds=120)
    print(badge.lines(), badge.screen)

Time is virtual by default: sleeping costs nothing, so ten minutes of badge time
run in well under a second. With Badge(realtime=True, serial_fd=fd) the badge
runs in real time and its serial console is the file descriptor (a
pseudo-terminal), so the real dock bridge can talk to it.

What it does not model: start-up time after a deep sleep (a fixed guess, see
BOOT_S), the screen's pixels (only the text lines are kept), power use, and how
CircuitPython behaves when the USB cable is pulled.
"""

import builtins
import os
import select
import time as real_time
import types
from pathlib import Path

FIRMWARE = Path(__file__).resolve().parent.parent
FIRMWARE_MODULES = ("check_console", "dlight_log", "dlight_demo", "dlight_pet", "dlight_sim")
EPOCH0 = 946_684_800 + 3600  # a board whose clock was never set counts from the year 2000
BOOT_S = 1.2  # guess: seconds from a deep-sleep wake to the first line of code.py
RELOAD_S = 0.3  # the same after a simulated deep sleep (USB connected)
CONVERSION_S = 0.1  # LTR390 at 18-bit


class DeepSleep(BaseException):  # BaseException: the firmware's "except Exception" must not catch these
    def __init__(self, alarms):
        self.alarms = alarms


class StopSim(BaseException):
    pass


class Pin:
    def __init__(self, name):
        self.name = name

    def __repr__(self):
        return "board." + self.name


class Badge:
    def __init__(self, realtime=False, serial_fd=None):
        self.realtime = realtime
        self.serial_fd = serial_fd
        self.clock = float(EPOCH0)  # virtual time; unused when realtime
        self.boot_at = self.now()  # where time.monotonic() counts from
        self.stop_at = None
        self.nvm = bytearray(8192)
        self.sleep_memory = bytearray(4096)
        self.pins = {n: Pin(n) for n in ("D1", "D2", "NEOPIXEL_POWER", "LED", "NEOPIXEL")}
        self.glow = []  # (badge time, (g, r, b), NeoPixel power on) for each neopixel_write
        self.button_pins = (self.pins["D1"], self.pins["D2"])
        self.presses = [[], []]  # per button: (down, up) in badge time
        self.held = [False, False]  # per button: held by hand (realtime tests)
        self.lux = lambda t: 300.0
        self.uv = lambda t: 0  # raw UVS counts at gain 18, 18-bit
        self.battery = (4.05, 85.0)
        self.serial_connected = False
        self.usb_connected = False
        self.rx = bytearray()
        self.out = []  # (badge time, line) for everything the firmware printed
        self.screens = []  # (badge time, [text lines] or None when the screen went dark)
        self.timers = []  # (badge time, function(badge))
        self.claimed = set()
        self.boots = 0
        self.wake_alarm = None
        self.fake_sleeps = 0
        self._display = _Display(self)

    # ------------------------------------------------------------------ time
    def now(self):
        return real_time.time() if self.realtime else self.clock

    def monotonic(self):
        return self.now() - self.boot_at

    def at(self, when, fn):
        """Call fn(badge) when the badge clock reaches `when`."""
        self.timers.append((when, fn))
        self.timers.sort(key=lambda x: x[0])

    def _run_timers(self, upto):
        while self.timers and self.timers[0][0] <= upto:
            when, fn = self.timers.pop(0)
            if not self.realtime:
                self.clock = max(self.clock, when)
            fn(self)

    def _check_stop(self):
        if self.stop_at is not None and self.now() >= self.stop_at:
            raise StopSim()

    def sleep(self, seconds):
        if self.realtime:
            end = real_time.time() + seconds
            while True:
                self._run_timers(real_time.time())
                self._check_stop()
                left = end - real_time.time()
                if left <= 0:
                    return
                real_time.sleep(min(left, 0.02))
        target = self.clock + max(seconds, 0.0)
        if self.stop_at is not None and self.stop_at <= target:
            self._run_timers(self.stop_at)
            self.clock = self.stop_at
            raise StopSim()
        self._run_timers(target)
        self.clock = target

    # --------------------------------------------------------------- buttons
    def press(self, button, at, hold):
        """Button 0 is D1, button 1 is D2."""
        self.presses[button].append((at, at + hold))

    def button_down(self, button):
        t = self.now()
        return self.held[button] or any(a <= t < b for a, b in self.presses[button])

    def _next_press(self, button):
        if self.button_down(button):
            return self.now()
        starts = [a for a, _ in self.presses[button] if a >= self.now()]
        return min(starts) if starts else None

    # ---------------------------------------------------------------- serial
    def type(self, text):
        """A host sends this on the serial console."""
        self.rx.extend(text.encode())

    def _fill_rx(self):
        if self.serial_fd is None:
            return
        while select.select([self.serial_fd], [], [], 0)[0]:
            try:
                data = os.read(self.serial_fd, 4096)
            except OSError:
                return
            if not data:
                return
            if self.serial_connected:
                self.rx.extend(data)

    def _print(self, *args, sep=" ", end="\n", **_):
        text = sep.join(str(a) for a in args) + end
        for line in text.splitlines():
            self.out.append((self.now(), line))
        if self.serial_fd is not None and self.serial_connected:
            try:
                os.write(self.serial_fd, text.replace("\n", "\r\n").encode())
            except OSError:
                pass

    def lines(self, since=0.0):
        return [ln for t, ln in self.out if t >= since]

    @property
    def screen(self):
        """Text lines on the lit screen, or None when it is dark."""
        return self._display.visible()

    # ------------------------------------------------------------------ boot
    def _fake_modules(self):
        b = self
        board = types.SimpleNamespace(DISPLAY=self._display, I2C=lambda: _I2C(), **self.pins)
        pin_alarm = _pin_alarm_class(self)  # first: it re-makes self.wake_alarm
        alarm = types.SimpleNamespace(
            sleep_memory=self.sleep_memory, wake_alarm=self.wake_alarm,
            pin=types.SimpleNamespace(PinAlarm=pin_alarm),
            time=types.SimpleNamespace(TimeAlarm=TimeAlarm),
            exit_and_deep_sleep_until_alarms=_deep_sleep)
        digitalio = types.SimpleNamespace(DigitalInOut=_digital_class(self),
                                          Pull=types.SimpleNamespace(DOWN="down", UP="up"))
        run_reason = types.SimpleNamespace(STARTUP="startup", AUTO_RELOAD="auto_reload")
        supervisor = types.SimpleNamespace(runtime=_Runtime(self), RunReason=run_reason)
        microcontroller = types.SimpleNamespace(nvm=self.nvm)
        time = types.SimpleNamespace(time=lambda: int(b.now()), monotonic=b.monotonic, sleep=b.sleep)
        sys = types.SimpleNamespace(stdin=types.SimpleNamespace(read=self._read_char))
        ltr = types.SimpleNamespace(
            LTR390=_ltr390_class(self), ALS="als", UV="uv",
            Gain=types.SimpleNamespace(GAIN_1X=1, GAIN_3X=3, GAIN_6X=6, GAIN_9X=9, GAIN_18X=18),
            Resolution=types.SimpleNamespace(RESOLUTION_18BIT=18, RESOLUTION_20BIT=20))
        gauge = types.SimpleNamespace(MAX17048=lambda i2c: types.SimpleNamespace(
            cell_voltage=b.battery[0], cell_percent=b.battery[1]))
        displayio = types.SimpleNamespace(Group=_Group, Bitmap=_Bitmap, Palette=_Palette, TileGrid=_TileGrid,
                                          CIRCUITPYTHON_TERMINAL="terminal")
        terminalio = types.SimpleNamespace(FONT="font")
        text = types.SimpleNamespace(label=types.SimpleNamespace(Label=_Label))
        power = {}

        def neopixel_write(pin, buf):
            on = any(p.pin.name == "NEOPIXEL_POWER" and p._out for p in power.values())
            b.glow.append((b.now(), tuple(buf), on))

        b.neopixel_power_on = lambda: any(p.pin.name == "NEOPIXEL_POWER" and p._out for p in power.values())
        npw = types.SimpleNamespace(neopixel_write=neopixel_write)
        real_dio = digitalio.DigitalInOut

        def dio(pin):
            p = real_dio(pin)
            power[id(p)] = p
            return p

        digitalio.DigitalInOut = dio
        return {"neopixel_write": npw, "board": board, "alarm": alarm, "digitalio": digitalio, "supervisor": supervisor,
                "microcontroller": microcontroller, "time": time, "sys": sys,
                "adafruit_ltr390": ltr, "adafruit_max1704x": gauge, "displayio": displayio,
                "terminalio": terminalio, "adafruit_display_text": text}

    def _read_char(self, n=1):
        ch = chr(self.rx[0])
        del self.rx[0]
        return ch

    def boot(self):
        """Run code.py once, from its first line to deep sleep. Returns the alarms."""
        self.claimed.clear()
        self.boots += 1
        fakes = self._fake_modules()
        loaded = {}
        names = dict(vars(builtins))

        def load(name):
            module = types.ModuleType(name)
            module.__dict__["__builtins__"] = names
            loaded[name] = module
            path = FIRMWARE / (name + ".py")
            exec(compile(path.read_text(), str(path), "exec"), module.__dict__)
            return module

        def importer(name, globals=None, locals=None, fromlist=(), level=0):
            if name in fakes:
                return fakes[name]
            if name in FIRMWARE_MODULES:
                return loaded[name] if name in loaded else load(name)
            return builtins.__import__(name, globals, locals, fromlist, level)

        names["__import__"] = importer
        names["print"] = self._print
        try:
            load("code")
        except DeepSleep as e:
            return e.alarms
        raise AssertionError("code.py ended without going to deep sleep")

    def run(self, seconds=None, until=None):
        """Boot, sleep, wake and so on until the badge clock reaches the end time.
        Every call starts code.py from its first line, like a reload: to look at
        the badge part-way through, use at() instead of a second run()."""
        self.stop_at = self.now() + seconds if seconds is not None else until
        try:
            while True:
                self._sleep_until_alarm(self.boot())
        except StopSim:
            pass
        finally:
            self.stop_at = None

    def _sleep_until_alarm(self, alarms):
        simulated = self.usb_connected  # CircuitPython only pretends to sleep on USB
        timed = [a.epoch_time for a in alarms if isinstance(a, TimeAlarm)]
        pins = [a for a in alarms if not isinstance(a, TimeAlarm)]
        while True:
            now = self.now()
            for a in pins:
                if self.button_down(self.button_pins.index(a.pin)):
                    return self._wake(a, simulated)
            if timed and now >= min(timed):
                return self._wake(TimeAlarm(epoch_time=min(timed)), simulated)
            if self.realtime:
                self.sleep(0.01)
                continue
            nexts = [t for t in timed]
            nexts += [t for t in (self._next_press(self.button_pins.index(a.pin)) for a in pins)
                      if t is not None]
            if self.timers:
                nexts.append(self.timers[0][0])
            if self.stop_at is not None:
                nexts.append(self.stop_at)
            if not nexts:
                raise AssertionError("asleep with nothing to wake it")
            self.sleep(max(min(nexts) - now, 0.0) or 1e-6)

    def _wake(self, wake_alarm, simulated):
        self.wake_alarm = wake_alarm
        if simulated:
            self.fake_sleeps += 1
            self.sleep(RELOAD_S)  # time.monotonic() keeps counting
        else:
            self.boot_at = self.now()  # a real wake restarts CircuitPython
            self.sleep(BOOT_S)

    def power_cycle(self):
        """Reset button or flat battery: sleep memory is lost, NVM is kept."""
        self.sleep_memory[:] = bytes(len(self.sleep_memory))
        self.wake_alarm = None
        self.boot_at = self.now()


# ------------------------------------------------------------- fake modules
class TimeAlarm:
    def __init__(self, epoch_time=None, monotonic_time=None):
        self.epoch_time = epoch_time


def _deep_sleep(*alarms):
    raise DeepSleep(alarms)


def _pin_alarm_class(badge):
    class PinAlarm:
        def __init__(self, pin, value, pull=False):
            if pin in badge.claimed:
                raise ValueError("%r in use" % pin)
            self.pin, self.value, self.pull = pin, value, pull

    # An alarm kept from the previous boot must still be an instance of the
    # class this boot's code sees.
    if badge.wake_alarm is not None and not isinstance(badge.wake_alarm, TimeAlarm):
        old = badge.wake_alarm
        badge.wake_alarm = PinAlarm.__new__(PinAlarm)
        badge.wake_alarm.__dict__.update(old.__dict__)
    return PinAlarm


def _digital_class(badge):
    class DigitalInOut:
        def __init__(self, pin):
            if pin in badge.claimed:
                raise ValueError("%r in use" % pin)
            badge.claimed.add(pin)
            self.pin = pin
            self._out = None

        def switch_to_input(self, pull=None):
            self._out = None

        def switch_to_output(self, value=False):
            self._out = value

        @property
        def value(self):
            if self.pin not in badge.claimed:
                raise ValueError("pin was given back")
            if self.pin in badge.button_pins:
                return badge.button_down(badge.button_pins.index(self.pin))
            return bool(self._out)

        def deinit(self):
            badge.claimed.discard(self.pin)

    return DigitalInOut


class _Runtime:
    def __init__(self, badge):
        self._b = badge
        self.rgb_status_brightness = 255

    @property
    def serial_connected(self):
        return self._b.serial_connected

    @property
    def usb_connected(self):
        return self._b.usb_connected or self._b.serial_connected

    @property
    def serial_bytes_available(self):
        self._b._fill_rx()
        return len(self._b.rx)

    @property
    def run_reason(self):
        return "startup"


class _I2C:
    def deinit(self):
        pass


def _ltr390_class(badge):
    class LTR390:
        def __init__(self, i2c):
            self._enabled = True
            self._mode_ = "als"
            self._gain = 3
            self._res = 18
            self._since = badge.now()

        def _restart(self):
            self._since = badge.now()  # a new conversion starts

        @property
        def _enable_bit(self):
            return self._enabled

        @_enable_bit.setter
        def _enable_bit(self, value):
            self._enabled = bool(value)
            self._restart()

        @property
        def _mode(self):
            return self._mode_

        @_mode.setter
        def _mode(self, value):
            if value != self._mode_:
                self._mode_ = value
                self._restart()

        @property
        def gain(self):
            return self._gain

        @gain.setter
        def gain(self, value):
            self._gain = value
            self._restart()

        @property
        def resolution(self):
            return self._res

        @resolution.setter
        def resolution(self, value):
            self._res = value
            self._restart()

        @property
        def data_ready(self):
            return self._enabled and badge.now() - self._since >= CONVERSION_S

        @property
        def _als_data_reg(self):
            self._restart()
            return min(int(badge.lux(badge.now()) / 0.6 * self._gain), (1 << 18) - 1)

        @property
        def _uvs_data_reg(self):
            self._restart()
            return min(int(badge.uv(badge.now()) * self._gain / 18), (1 << 18) - 1)

    return LTR390


class _Group(list):
    def __init__(self, scale=1, x=0, y=0):
        super().__init__()
        self.scale, self.x, self.y = scale, x, y


class _Bitmap:
    """Enough of displayio.Bitmap for the pixel sunflower: cells and fill."""
    total_writes = 0
    def __init__(self, w, h, colours):
        self.width, self.height, self.colours = w, h, colours
        self.cells = [0] * (w * h)
        self.writes = 0

    def fill(self, v):
        self.cells = [v] * (self.width * self.height)

    def __setitem__(self, xy, v):
        x, y = xy
        assert 0 <= x < self.width and 0 <= y < self.height and 0 <= v < self.colours, (xy, v)
        self.cells[y * self.width + x] = v
        self.writes += 1
        _Bitmap.total_writes += 1


class _Palette(list):
    def __init__(self, n):
        super().__init__([0] * n)


class _TileGrid:
    def __init__(self, bitmap, pixel_shader=None):
        self.bitmap, self.pixel_shader = bitmap, pixel_shader


class _Label:
    def __init__(self, font, text="", scale=1, color=0xFFFFFF, x=0, y=0):
        self.text, self.scale, self.color, self.x, self.y = text, scale, color, x, y


class _Display:
    def __init__(self, badge):
        object.__setattr__(self, "_b", badge)
        object.__setattr__(self, "brightness", 1.0)  # CircuitPython starts with it on
        object.__setattr__(self, "rotation", 0)
        object.__setattr__(self, "root_group", "terminal")

    def visible(self):
        if not self.brightness or self.root_group is None:
            return None
        if isinstance(self.root_group, _Group):
            # labels by their text; a group holding the sunflower's bitmap as "(pet)"
            return [getattr(item, "text", "(pet)") for item in self.root_group]
        return ["(console text)"]

    def __setattr__(self, name, value):
        before = self.visible()
        object.__setattr__(self, name, value)
        after = self.visible()
        if after != before:
            self._b.screens.append((self._b.now(), after))
