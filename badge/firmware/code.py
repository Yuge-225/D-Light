# D-Light badge logging firmware (SUN-3). Copy to CIRCUITPY/code.py together
# with dlight_log.py and check_console.py.
#
# Board: Adafruit ESP32-S3 Reverse TFT Feather, CircuitPython 10.3.x.
# Libraries in CIRCUITPY/lib: adafruit_ltr390, adafruit_max1704x,
#   adafruit_bus_device, adafruit_register (sensor and gauge), and
#   adafruit_display_text (status screen only; without it the screen falls
#   back to plain console text).
#
# What it does on every wake:
#   timer wake (every 60 s): read lux and UV once, append one record to
#     microcontroller.nvm, deep sleep again. Screen and NeoPixel stay off.
#   button D1 or D2: show the status screen for a few seconds (minutes of
#     bright light so far, last reading, record count, battery), take no
#     sample, sleep until the next sample is due. The screen is drawn upright
#     for a badge worn with the USB-C end down.
#   button held for 2 s (SUN-12, demo mode for the show): D1 asks for a
#     "sunny" day, D2 for a "dark" one, both together for "joy"; holding the
#     same again cancels.
#     The screen says DEMO and the badge stays awake until it is docked (10 min
#     at most). The dock bridge reads the wish and tells the sunflower. Stored
#     records are not changed. See dlight_demo.py.
#   USB serial terminal open (docked or a person checking): stay awake, keep
#     sampling every 60 s and answer the check commands in check_console.py.
#     WATCH ON makes it print a reading every quarter second or so: "LUX n" three
#     times, then "UV n". The bridge feeds the lux to the web page's live chart
#     and watches UV for a torch shone on the docked badge.
# While USB is connected CircuitPython only simulates deep sleep, so power use
# can only be judged on battery with the cable off.

import board

try:  # backlight off first (boot.py already tried; start-up may turn it back on)
    board.DISPLAY.brightness = 0
except Exception:
    pass

import struct
import time

CODE_START = time.monotonic()  # as early as possible: a button may still be held from the wake

import alarm
import digitalio
import supervisor

import check_console
import dlight_demo
import dlight_pet
import dlight_sim
import dlight_log

INTERVAL_S = dlight_log.INTERVAL_S  # 60
SETTLE_S = 0.25  # first reading after a mode/gain switch is stale (measured 11-16)
STATUS_S = 8  # how long the status screen stays on (each press while it is on: again this long)
PET_FRAME_S = 0.15  # the little sunflower's animation step
SYNCED_SHOW_S = 3  # the "Sent!" animation after the flower got the data
FLIP_AFTER_S = 0.6  # presses this soon after the screen came on do not flip the page (waking press)
DEMO_SHOW_S = 4  # how long the screen stays on after a demo day is cancelled
ABSORB_IN = 2  # live readings in bright light in a row before the "soaking up" screen
ABSORB_OUT_S = 3.0  # this long without bright light and the screen goes back to today's
SOAK_MAX_S = 3600  # off the dock the soaking screen stays while the light does (1 h at most)
# A button that woke the badge was already down before this program started.
# Start-up time is not measured (after a real deep sleep it is about a second,
# after a simulated one much less), so the press is counted from this long
# before CODE_START. From real sleep the hold is therefore nearer 3 s than 2.
WAKE_CREDIT_S = 0.5
WORN_ROTATION = 90  # degrees; the badge hangs with the USB-C end down, so the screen is portrait
BRIGHT_LUX = 1000  # from this level up a minute starts to count as sun...
SUN_FULL_LUX = 10000  # ...in proportion, and in full from here (the sunflower's rule: sun
                      # minutes follow how strong the light was, not only how long)
LOW_BAT_V = 3.50  # below this, records carry FLAG_LOW_BAT
STOP_BAT_V = 3.35  # below this, nothing is written (a brown-out mid-write could lose the NVM block)
LOW_BAT_RETRY_S = 300

# ---------------------------------------------------------------- quiet start
# Turn off the rest of what lights up or draws power.
try:
    supervisor.runtime.rgb_status_brightness = 0
except Exception:
    pass
_quiet = {}  # the pins held low; NEOPIXEL_POWER is switched on again by glow()
for _pin in (board.NEOPIXEL_POWER, board.LED):
    try:
        _p = digitalio.DigitalInOut(_pin)
        _p.switch_to_output(value=False)
        _quiet[_pin] = _p
    except Exception:
        pass
_glow_pin = None


def glow(level):
    """The NeoPixel glows gold while the badge feeds its sunlight to the flower (only on
    the cable, which powers it). level 0..1; 0 = off and its power cut again."""
    global _glow_pin
    try:
        import neopixel_write
        power = _quiet.get(board.NEOPIXEL_POWER)
        if level > 0 and power is not None:
            power.switch_to_output(value=True)
        if _glow_pin is None:
            _glow_pin = digitalio.DigitalInOut(board.NEOPIXEL)
            _glow_pin.switch_to_output(value=False)
        k = max(0.0, min(1.0, level))
        neopixel_write.neopixel_write(_glow_pin, bytearray((int(140 * k), int(255 * k), 0)))  # GRB: gold
        if level <= 0 and power is not None:
            power.switch_to_output(value=False)
    except Exception as e:
        print("glow error %r" % (e,))

# ------------------------------------------------- schedule across deep sleep
# alarm.sleep_memory survives deep sleep (lost on reset or power loss). It
# holds the epoch second the next sample is due, so wake-up overhead does not
# pile up into drift, and so a button press does not shift the schedule.
# The demo day lives here too, so it is gone after a reset or a flat battery.
_SM_MAGIC = 0xD2  # 0xD1 was the layout without the two demo fields
_SM_FMT = "<BIIIBI"  # magic, due (epoch s), resync count, button wakes, demo day, demo expiry (epoch s)
_sm = alarm.sleep_memory


def _sm_load():
    try:
        magic, due, resyncs, presses, demo, demo_until = struct.unpack_from(_SM_FMT, _sm, 0)
        if magic == _SM_MAGIC:
            if demo not in dlight_demo.MODES:
                demo, demo_until = dlight_demo.NONE, 0
            return due, resyncs, presses, demo, demo_until
    except Exception:
        pass
    return None, 0, 0, dlight_demo.NONE, 0


def _sm_save(due, resyncs, presses):
    _sm[0:struct.calcsize(_SM_FMT)] = struct.pack(
        _SM_FMT, _SM_MAGIC, due, resyncs, presses, demo, demo_until)


due, resyncs, presses, demo, demo_until = _sm_load()

# The day's sun promise from the sunflower (GOAL command), in its own slot of sleep
# memory so the layout above stays as it is. today_seq = first record of today: the
# badge has no clock, so the bridge says how many minutes have passed since midnight.
_GOAL_AT = 64
_GOAL_MAGIC = 0x6F
_GOAL_FMT = "<BHI"  # magic, goal minutes (0 = none), first seq of today


def _goal_load():
    try:
        magic, g, s = struct.unpack_from(_GOAL_FMT, _sm, _GOAL_AT)
        if magic == _GOAL_MAGIC:
            return g, s
    except Exception:
        pass
    return 0, 0


def _goal_save():
    _sm[_GOAL_AT:_GOAL_AT + struct.calcsize(_GOAL_FMT)] = struct.pack(_GOAL_FMT, _GOAL_MAGIC, goal, today_seq)


goal, today_seq = _goal_load()


def set_demo(mode):
    """Set or clear the demo day and keep it across deep sleep."""
    global demo, demo_until
    demo = mode
    demo_until = int(time.time()) + dlight_demo.TTL_S if mode else 0
    if due is not None:
        _sm_save(due, resyncs, presses)


def demo_expired():
    """Drop a demo day that was never docked. True when it was just dropped."""
    if demo and time.time() >= demo_until:
        set_demo(dlight_demo.NONE)
        return True
    return False

# ------------------------------------------------------------------- devices
i2c = None
sensor = None
gauge = None
try:
    i2c = board.I2C()
except Exception as e:
    print("I2C error", repr(e))


def _sensor():
    global sensor
    if sensor is None:
        from adafruit_ltr390 import LTR390

        sensor = LTR390(i2c)
    return sensor


def _gauge():
    global gauge
    if gauge is None:
        from adafruit_max1704x import MAX17048

        gauge = MAX17048(i2c)
    return gauge


def _read(s, uv):
    """One raw reading. Like the library's .light/.uvs, but gives up after 1 s
    instead of waiting forever for data_ready."""
    from adafruit_ltr390 import ALS, UV

    s._mode = UV if uv else ALS
    deadline = time.monotonic() + 1.0
    while not s.data_ready:
        if time.monotonic() > deadline:
            raise RuntimeError("LTR390 data_ready timeout")
        time.sleep(0.01)
    return s._uvs_data_reg if uv else s._als_data_reg


def read_light():
    """Return (als_raw, uvs_raw, flags). Lux: gain 1, 18-bit. UV: gain 18, 18-bit."""
    from adafruit_ltr390 import Gain, Resolution

    try:
        s = _sensor()
        s._enable_bit = True  # it was put in standby after the previous sample
        s.resolution = Resolution.RESOLUTION_18BIT
        s.gain = Gain.GAIN_1X
        _read(s, False)  # stale after the switch; discard
        time.sleep(SETTLE_S)
        als = _read(s, False)
        s.gain = Gain.GAIN_18X
        _read(s, True)  # stale after the switch; discard
        time.sleep(SETTLE_S)
        uvs = _read(s, True)
        try:
            s._enable_bit = False  # standby until the next wake
        except Exception:
            pass
        return als, uvs, 0
    except Exception as e:
        print("sensor error", repr(e))
        return 0, 0, dlight_log.FLAG_SENSOR_ERR


def battery():
    """(volts, percent) or (None, None)."""
    try:
        g = _gauge()
        return g.cell_voltage, g.cell_percent
    except Exception:
        return None, None


# --------------------------------------------------------------------- store
store = dlight_log.Store()
if store.error:
    print("STORE ERROR:", store.error)
else:
    store.init_if_fresh()

last_note = ""


def status_text():
    v, pct = battery()
    parts = ["records=%d/%d" % (store.count, store.capacity),
             "next_seq=%d" % store.next_seq,
             "overwritten=%d" % store.overwritten,
             "resets=%s" % (",".join(str(r) for r in store.resets()) or "-")]
    if store.error:
        parts.append("error=%r" % store.error)
    elif store.count:
        seq, als, uvs, flags = store.last()
        parts.append("last=#%d lux=%.0f uvi=%.2f flags=%d"
                     % (seq, dlight_log.lux(als), dlight_log.uvi(uvs), flags))
    parts.append("bat=%s" % ("%.2fV %.0f%%" % (v, pct) if v is not None else "?"))
    parts.append("usb=%d resyncs=%d presses=%d" % (supervisor.runtime.usb_connected, resyncs, presses))
    parts.append("demo=%s watch=%d" % (dlight_demo.name(demo), 1 if watch_until else 0))
    if last_note:
        parts.append(last_note)
    return " ".join(parts)


last_lux = 0.0  # the light of the last stored record


def take_sample(after_reset=False):
    """Read the sensor and store one record. Returns a short note."""
    global last_lux
    on_battery = not supervisor.runtime.usb_connected
    v, _ = battery()
    if on_battery and v is not None and v < STOP_BAT_V:
        return "skipped: battery %.2f V" % v
    als, uvs, flags = read_light()
    if on_battery and v is not None and v < LOW_BAT_V:
        flags |= dlight_log.FLAG_LOW_BAT
    if store.error:
        return "not stored: " + store.error
    seq = store.append(als, uvs, flags, after_reset)
    last_lux = dlight_log.lux(als)
    return "stored #%d als=%d uvs=%d flags=%d%s%s" % (
        seq, als, uvs, flags, " (after reset)" if after_reset else "",
        " overwrote oldest" if store.overwritten else "")


# -------------------------------------------------------------- status screen
def sun_weight(lux):
    """How much one minute in this light counts: 0 below BRIGHT_LUX, then in proportion up
    to a full minute at SUN_FULL_LUX (the same rule as the sunflower and the web page)."""
    if lux < BRIGHT_LUX:
        return 0.0
    return min(1.0, lux / SUN_FULL_LUX)


def bright_minutes(since=0):
    """Sun minutes in the stored records from seq `since` on (since the last clear, or today
    when `since` = today_seq): each record (one minute) counts by how strong its light was.
    One NVM read, like Store.records(), but without building a list."""
    raw = bytes(store.nvm[0:store.size])
    limit = BRIGHT_LUX / dlight_log.LUX_PER_COUNT
    n = 0.0
    for seq in range(max(store.first_seq, since), store.next_seq):
        off = store._slot_offset(seq)
        als = int.from_bytes(raw[off:off + 3], "little") & dlight_log.ALS_MAX
        if als >= limit:
            n += sun_weight(dlight_log.lux(als))
    return n


def _status_rows():
    """Portrait, 135 x 240. Each line fits 10 characters at scale 2."""
    v, pct = battery()
    if demo:  # never let a demo day pass for a real one
        rows = [("DEMO " + dlight_demo.name(demo).upper(), 2, 0xFF8800)]  # (text, scale, colour)
    else:
        rows = [("D-Light", 2, 0xFFD34D)]
    if store.error:
        rows.append(("NVM ERROR", 2, 0xFF5555))
    else:
        if goal and not demo:  # today vs the promise made at the sunflower
            got = bright_minutes(today_seq)
            rows.append(("today/goal", 2, 0xFFFFFF))
            rows.append(("%d/%d" % (round(got), goal), 3, 0x6FE07A if got >= goal else 0xFFD34D))
        else:
            rows.append(("bright", 2, 0xFFFFFF))
            rows.append(("%d min" % round(bright_minutes()), 3, 0xFFD34D))
        if store.count:
            seq, als, uvs, flags = store.last()
            rows.append(("%.0f lux" % dlight_log.lux(als), 2, 0xFFFFFF))
            rows.append(("UVI %.2f" % dlight_log.uvi(uvs), 2, 0xFFFFFF))
        else:
            rows.append(("no records", 2, 0xFFFFFF))
        rows.append(("rec FULL" if store.full else "rec %d" % store.count, 2, 0x9AA0A6))
    rows.append(("%.0f%% %.2fV" % (pct, v) if v is not None else "bat ?", 2, 0x9AA0A6))
    return rows


def _today():
    """(minutes, goal or 0, progress 0..): today's bright minutes against the promise;
    without a promise, bright minutes since the last clear against 30."""
    if goal:
        got = bright_minutes(today_seq)
        return got, goal, got / goal
    got = bright_minutes()
    return got, 0, got / 30.0


def _bright_now():
    if store.error or not store.count:
        return False
    return dlight_log.lux(store.last()[1]) >= BRIGHT_LUX


def _draw_pet():
    """Page 1 of the status screen: title, minutes, the animated sunflower, a mood line.
    Returns (bitmap, progress, bright_now, bottom label) for the animation, or None
    without displayio."""
    import displayio
    import terminalio

    d = board.DISPLAY
    d.rotation = WORN_ROTATION
    try:
        from adafruit_display_text import label
    except ImportError:
        _draw(_status_rows())
        return None
    got, g_, progress = _today()
    title = ("DEMO " + dlight_demo.name(demo).upper(), 0xFF8800) if demo else ("D-Light", 0xFFD34D)
    root = displayio.Group()
    root.append(label.Label(terminalio.FONT, text=title[0], scale=2, color=title[1], x=4, y=12))
    mins = "%d/%d min" % (round(got), g_) if g_ else "%d min" % round(got)
    root.append(label.Label(terminalio.FONT, text=mins, scale=2,
                            color=0x6FE07A if progress >= 1 else 0xFFFFFF, x=4, y=36))
    bitmap = displayio.Bitmap(dlight_pet.W, dlight_pet.H, len(dlight_pet.COLOURS))
    palette = displayio.Palette(len(dlight_pet.COLOURS))
    for i, c in enumerate(dlight_pet.COLOURS):
        palette[i] = c
    pet = displayio.Group(scale=dlight_pet.SCALE, x=0, y=48)   # 34 x 5 = 170 px: y 48..218
    pet.append(displayio.TileGrid(bitmap, pixel_shader=palette))
    root.append(pet)
    bottom = label.Label(terminalio.FONT, text=dlight_pet.mood(progress), scale=2,
                         color=0xFFD34D, x=4, y=229)
    root.append(bottom)
    bright = _bright_now()
    dlight_pet.draw(bitmap, progress, 0, bright)
    d.root_group = root
    d.brightness = 1.0
    return bitmap, progress, bright, bottom


def _transfer_screen(title, line):
    """Title, a line, the falling-suns bitmap. Returns (title label, line label, bitmap)
    or None without displayio text."""
    import displayio
    import terminalio

    d = board.DISPLAY
    d.rotation = WORN_ROTATION
    try:
        from adafruit_display_text import label
    except ImportError:
        return None
    root = displayio.Group()
    t = label.Label(terminalio.FONT, text=title, scale=2, color=0xFFD34D, x=4, y=12)
    ln = label.Label(terminalio.FONT, text=line, scale=2, color=0xFFFFFF, x=4, y=36)
    root.append(t)
    root.append(ln)
    bitmap = displayio.Bitmap(dlight_pet.W, dlight_pet.H, len(dlight_pet.COLOURS))
    palette = displayio.Palette(len(dlight_pet.COLOURS))
    for i, c in enumerate(dlight_pet.COLOURS):
        palette[i] = c
    g = displayio.Group(scale=dlight_pet.SCALE, x=0, y=48)
    g.append(displayio.TileGrid(bitmap, pixel_shader=palette))
    root.append(g)
    root.append(label.Label(terminalio.FONT, text="to the flower", scale=2, color=0x9AA0A6, x=4, y=229))
    d.root_group = root
    d.brightness = 1.0
    return t, ln, bitmap


def cmd_simdump(args):
    """SIMDUMP SUNNY|DARK <minutes since midnight>: print a generated day in the DUMP
    format, with the 'sending' animation on the screen. Stored records are not touched."""
    try:
        kind = args[0]
        now_min = int(args[1])
        recs, gap = dlight_sim.day(kind, now_min)
    except (IndexError, ValueError):
        return "ERR use SIMDUMP SUNNY|DARK <minutes since midnight>"
    n = len(recs)
    v, pct = battery()
    glow(0.6)
    screen = None
    try:
        screen = _transfer_screen("Sending", "0/%d" % n)
    except Exception as e:
        print("screen error %r" % (e,))
    print("BEGIN v=%d count=%d first_seq=0 next_seq=%d capacity=%d overwritten=0 interval_s=%d "
          "als_gain=%d uvs_gain=%d res_bits=%d uvs_per_uvi=%.1f battery_percent=%s battery_v=%s "
          "resets=- resets_total=0 sim=%s"
          % (dlight_log.VERSION, n, n + gap, store.capacity, INTERVAL_S, dlight_log.ALS_GAIN,
             dlight_log.UVS_GAIN, dlight_log.RESOLUTION_BITS, dlight_log.UVS_PER_UVI,
             "%.1f" % pct if pct is not None else "null", "%.3f" % v if v is not None else "null",
             kind.lower()))
    print("seq,als_raw,uvs_raw,flags,lux,uvi")
    frame = 0
    for seq, (lux, uvi) in enumerate(recs):
        als = min(dlight_log.ALS_MAX, int(lux / dlight_log.LUX_PER_COUNT))
        uvs = int(uvi * dlight_log.UVS_PER_UVI)
        print("%d,%d,%d,0,%.1f,%.3f" % (seq, als, uvs, dlight_log.lux(als), dlight_log.uvi(uvs)))
        if screen and seq % 24 == 23:            # a frame every 24 records, about 30 frames a day
            frame += 1
            try:
                screen[1].text = "%d/%d" % (seq + 1, n)
                dlight_pet.draw_transfer(screen[2], frame, (seq + 1) / n)
            except Exception:
                screen = None
            time.sleep(0.03)
    print("END count=%d" % n)
    glow(0)
    return "simdump %s count=%d bright=%d" % (kind.lower(), n, round(dlight_sim.bright_minutes(recs, BRIGHT_LUX)))


def cmd_synced(args):
    """SYNCED <records> <minutes>: the bridge says the flower has the data. Suns fall
    into the cable for a moment, then the screen goes back to rest."""
    try:
        recs, mins = int(args[0]), int(args[1])
    except (IndexError, ValueError):
        return "ERR use SYNCED <records> <bright minutes>"
    global sending
    sending = None
    try:
        screen = _transfer_screen("Sent!", "%d min sun" % mins)
        if screen:
            end = time.monotonic() + SYNCED_SHOW_S
            frame = 0
            while time.monotonic() < end:
                frame += 1
                glow(0.25 + 0.75 * abs((frame % 8) - 4) / 4)   # the sun pulses into the cable
                dlight_pet.draw_transfer(screen[2], frame, 1.0)
                time.sleep(PET_FRAME_S)
    except Exception as e:
        print("screen error %r" % (e,))
    glow(0)
    rest_screen()
    return "synced records=%d minutes=%d" % (recs, mins)


def _absorb_screen():
    """'Soaking up sunlight': title, line, the absorbing flower, live lux at the bottom.
    Returns (bitmap, lux label) or None without displayio text."""
    import displayio
    import terminalio

    d = board.DISPLAY
    d.rotation = WORN_ROTATION
    try:
        from adafruit_display_text import label
    except ImportError:
        return None
    root = displayio.Group()
    root.append(label.Label(terminalio.FONT, text="Soaking up", scale=2, color=0xFFD34D, x=4, y=12))
    mins = label.Label(terminalio.FONT, text="sunshine!", scale=2, color=0xFFFFFF, x=4, y=36)
    root.append(mins)
    bitmap = displayio.Bitmap(dlight_pet.W, dlight_pet.H, len(dlight_pet.COLOURS))
    palette = displayio.Palette(len(dlight_pet.COLOURS))
    for i, c in enumerate(dlight_pet.COLOURS):
        palette[i] = c
    g = displayio.Group(scale=dlight_pet.SCALE, x=0, y=48)
    g.append(displayio.TileGrid(bitmap, pixel_shader=palette))
    root.append(g)
    lux = label.Label(terminalio.FONT, text="", scale=2, color=0xFF9D1C, x=4, y=229)
    root.append(lux)
    d.root_group = root
    d.brightness = 1.0
    soak.start()
    return bitmap, lux, mins


class Soak:
    """Today's sun minutes while a bright light is on the badge: the stored records plus what
    the live readings added since the last record (each reading counts by how strong it was,
    like the records). Fills the progress bar on the soaking screen toward the goal."""

    def __init__(self):
        self.start()

    def start(self):
        self.base, self.seq, self.live, self.last = None, None, 0.0, None

    def feed(self, lux, now):
        if self.last is not None:
            self.live += min(5.0, now - self.last) * sun_weight(lux) / 60.0
        self.last = now

    def got(self):
        if self.base is None or self.seq != store.next_seq:   # a record now holds that minute
            self.base = bright_minutes(today_seq if goal else 0)
            self.seq, self.live = store.next_seq, 0.0
        return self.base + self.live

    def target(self):
        return goal or 30

    def draw(self, screen, frame, level):
        """One frame of the soaking screen: the flower, the bar, and 'N/G min'."""
        got = self.got()
        dlight_pet.draw_absorb(screen[0], frame, level, got / self.target())
        text = "%d/%d min" % (int(got), self.target())
        if screen[2].text != text:
            screen[2].text = text
            screen[2].color = 0x6FE07A if got >= self.target() else 0xFFFFFF


soak = Soak()
absorb = None  # (bitmap, lux label) while the docked screen soaks up a bright light
absorb_last = 0.0  # time.monotonic() of the last bright reading
_bright_run = 0
absorb_level = 1.0


def absorb_feed(lux, now):
    """A live reading on the dock: in bright light (twice in a row) the screen switches
    to 'soaking up'; the docked loop goes back to today's screen after ABSORB_OUT_S
    without it. Not while a day is being sent."""
    global absorb, absorb_last, _bright_run, absorb_level, dock_anim
    if lux >= BRIGHT_LUX:
        _bright_run += 1
        absorb_last = now
        absorb_level = dlight_pet.level_for(lux)
        if absorb is None and _bright_run >= ABSORB_IN and sending is None and not demo:
            try:
                absorb = _absorb_screen()
                dock_anim = None
            except Exception as e:
                print("screen error %r" % (e,))
    else:
        _bright_run = 0
    if absorb:
        soak.feed(lux, now)
        _live_label[0] = _show_lux(absorb[1], lux, _live_label[0])


sending = None  # [start, seconds, records, minutes, screen, frame] while a day flows to the flower


def cmd_sending(args):
    """SENDING <seconds> <records> <bright minutes>: for the show, the bridge sends the day
    slowly. The docked loop plays the sending animation that long (it keeps answering)."""
    global sending, dock_anim, absorb
    try:
        secs, recs, mins = int(args[0]), int(args[1]), int(args[2])
    except (IndexError, ValueError):
        return "ERR use SENDING <seconds> <records> <bright minutes>"
    secs = max(1, min(90, secs))
    screen = None
    try:
        screen = _transfer_screen("Sending", "0/%d min" % mins)
    except Exception as e:
        print("screen error %r" % (e,))
    dock_anim = absorb = None
    _live_label[0] = None
    sending = [time.monotonic(), secs, recs, mins, screen, 0]
    return "sending %d s records=%d minutes=%d" % (secs, recs, mins)


def sending_step(now):
    """One frame of the sending animation; ends (back to rest) a few seconds after the
    time is up, if SYNCED has not taken over by then."""
    global sending
    start, secs, recs, mins, screen, frame = sending
    k = (now - start) / secs
    if k >= 1.0 + 6.0 / secs:
        sending = None
        glow(0)
        rest_screen()
        return
    frame += 1
    sending[5] = frame
    glow(0.25 + 0.75 * abs((frame % 8) - 4) / 4)
    if screen:
        try:
            p = min(1.0, k)
            text = "%d/%d min" % (int(mins * p), mins) if p < 1 else "%d min!" % mins
            if screen[1].text != text:
                screen[1].text = text
            dlight_pet.draw_transfer(screen[2], frame, p)
        except Exception as e:
            print("screen error %r" % (e,))
            sending[4] = None


def _demo_rows():
    """What the screen shows while a demo day waits to be docked."""
    if not demo:
        return [("DEMO", 3, 0xFF8800), ("OFF", 3, 0x9AA0A6)]
    day = {dlight_demo.SUNNY: ("SUNNY", 0xFFD34D), dlight_demo.DARK: ("DARK", 0x6FA8FF),
           dlight_demo.JOY: ("JOY", 0xFF6FB5)}[demo]
    return [("DEMO", 3, 0xFF8800), (day[0], 3, day[1]),
            ("dock me", 2, 0xFFFFFF), ("hold key", 2, 0x9AA0A6), ("= cancel", 2, 0x9AA0A6)]


def _draw(rows):
    import displayio
    import terminalio

    d = board.DISPLAY
    d.rotation = WORN_ROTATION
    try:
        from adafruit_display_text import label

        g = displayio.Group()
        y = 14
        for text, scale, colour in rows:
            if scale == 3:
                y += 6
            g.append(label.Label(terminalio.FONT, text=text, scale=scale, color=colour, x=4, y=y))
            y += 30 if scale == 2 else 40
        d.root_group = g
    except ImportError:
        d.root_group = displayio.CIRCUITPYTHON_TERMINAL
        print("\n".join(r[0] for r in rows))
    d.brightness = 1.0


def _screen_off():
    try:
        board.DISPLAY.brightness = 0
        board.DISPLAY.root_group = None
    except Exception:
        pass


dock_anim = None  # (bitmap, progress, bright) while the docked screen shows the sunflower
DOCK_REFRESH_S = 30  # the docked sunflower re-reads today's minutes this often


def rest_screen():
    """The screen between presses: DEMO while a demo day is set; on the cable (a host
    listening) the animated sunflower stays on; otherwise off (battery)."""
    global dock_anim, absorb
    dock_anim = absorb = None
    _live_label[0] = None  # a new screen: the live lux line is drawn again
    if demo:
        try:
            _draw(_demo_rows())
            return
        except Exception as e:
            print("screen error %r" % (e,))
    if supervisor.runtime.serial_connected:
        try:
            dock_anim = _draw_pet()
            if dock_anim:
                return
        except Exception as e:
            print("screen error %r" % (e,))
    _screen_off()


def show_demo_change():
    """After a long press outside the status screen: show the new demo day, or
    DEMO OFF for a few seconds."""
    if not demo:
        try:
            _draw(_demo_rows())
            time.sleep(DEMO_SHOW_S)
        except Exception as e:
            print("screen error %r" % (e,))
    rest_screen()


# ------------------------------------------------------------------- buttons
btns = None  # D1 and D2, taken only when needed and given back before deep sleep
pressed = None  # dlight_demo.Presses for them


def get_buttons():
    global btns, pressed
    if btns is None:
        btns = []
        for p in (board.D1, board.D2):
            b = digitalio.DigitalInOut(p)
            b.switch_to_input(pull=digitalio.Pull.DOWN)
            btns.append(b)
        pressed = dlight_demo.Presses(len(btns))
    return btns


def release_buttons():
    global btns, pressed
    if btns is not None:
        for b in btns:
            b.deinit()
    btns = pressed = None


def poll_buttons():
    """Returns (a button just went down, the demo day was just toggled)."""
    down = changed = False
    used = None  # the second button of a two-button press
    for kind, i in pressed.update([b.value for b in btns], time.monotonic()):
        if kind == "down":
            down = True
        elif kind == "long" and i != used:
            other = 1 - i
            both = pressed.down(other)  # D1 and D2 together: joy
            if both:
                # The other button must not toggle again, now or a moment later.
                used = other
                pressed.consume(other)
            set_demo(dlight_demo.toggled(demo, i, both))
            print("EVT demo=%s" % dlight_demo.name(demo))
            changed = True
    return down, changed


def show_status(seconds=STATUS_S):
    """Light the status screen for a while and keep watching the buttons: a
    long press toggles a demo day. A fault here must never stop the logging,
    so every error is caught and the screen always ends in its rest state."""
    note = "screen shown"
    try:
        get_buttons()
        page = 0  # 0 = the sunflower, 1 = the numbers; a short press flips
        anim = _draw_pet()
        start = time.monotonic()
        end = start + seconds
        frame, next_frame = 0, start + PET_FRAME_S
        next_live, level, shown = start, None, None
        scr, run, bright_at = None, 0, 0.0  # the "soaking up" screen in bright light
        while time.monotonic() < end:
            down, changed = poll_buttons()
            now = time.monotonic()
            if changed:
                note = "demo %s" % dlight_demo.name(demo)
                _draw(_demo_rows())
                anim = scr = None
                end = now + DEMO_SHOW_S
            elif down and now - start > FLIP_AFTER_S:
                scr, run = None, 0
                page = 1 - page
                if page:
                    _draw(_status_rows())
                    anim = None
                else:
                    anim = _draw_pet()
                end = now + seconds
            if (anim or scr) and now >= next_live:   # live light: the flower reacts as it changes
                lux = live_lux()
                next_live = time.monotonic() + LIVE_S
                if lux is not None:
                    level = dlight_pet.level_for(lux)
                    if watch_until:                # docked: the web page's chart keeps going
                        print("LUX %d" % lux)
                    if lux >= BRIGHT_LUX:
                        run += 1
                        bright_at = now
                        # on the dock the docked loop soaks (it keeps answering the bridge)
                        if scr is None and run >= ABSORB_IN and not demo and \
                                not supervisor.runtime.serial_connected:
                            scr, anim, shown = _absorb_screen(), None, None
                    else:
                        run = 0
                    if scr:
                        soak.feed(lux, now)
                        shown = _show_lux(scr[1], lux, shown)
                        end = max(end, min(now + seconds, start + SOAK_MAX_S))   # stays while the light does
                    elif anim:
                        shown = _show_lux(anim[3], lux, shown)
            if scr and supervisor.runtime.serial_connected:
                break                              # docked: the docked loop takes over
            if scr:
                sample_if_due()                    # a long soak keeps its records on schedule
            if scr and now - bright_at > ABSORB_OUT_S:  # the light went: back to today's screen
                scr, shown = None, None
                anim = _draw_pet()
                end = now + seconds
            if now >= next_frame and (anim or scr):
                frame += 1
                if scr:
                    soak.draw(scr, frame, level if level is not None else 1.0)
                else:
                    dlight_pet.draw(anim[0], anim[1], frame, anim[2], level)
                next_frame = now + PET_FRAME_S
            time.sleep(0.02)
    except Exception as e:
        note = "screen error %r" % (e,)
        print(note)
    if not watch_until:
        _live_stop()
    rest_screen()
    return note


# --------------------------------------------------- docked UV watch (SUN-12)
watch_until = 0.0  # time.monotonic() when the watch stops unless asked again; 0 = off
_live_mode = None  # "als" / "uv": the sensor runs continuously for the live screen or the watch
LIVE_S = 0.3  # the status screen reads the light this often
live_level = None  # last live light (0..1) for the docked sunflower, while the watch runs
live_at = 0.0
_live_label = [None]  # text shown on the docked screen's bottom line
_watch_n = 0


def _live_read(uv):
    """One raw reading with the logging settings (lux: gain 1, UV: gain 18, both 18-bit),
    leaving the sensor running; switching costs one discarded (stale) reading."""
    global _live_mode
    from adafruit_ltr390 import Gain, Resolution

    s = _sensor()
    want = "uv" if uv else "als"
    if _live_mode != want:
        s._enable_bit = True
        s.resolution = Resolution.RESOLUTION_18BIT
        s.gain = Gain.GAIN_18X if uv else Gain.GAIN_1X
        _read(s, uv)  # stale after the switch; discard
        _live_mode = want
    return _read(s, uv)


def _live_stop():
    global _live_mode
    if _live_mode:
        _live_mode = None
        try:
            _sensor()._enable_bit = False
        except Exception:
            pass


def live_lux():
    """Lux right now, or None on a sensor fault (the logging goes on either way)."""
    try:
        return dlight_log.lux(_live_read(False))
    except Exception as e:
        print("live light error %r" % (e,))
        _live_stop()
        return None


def _lux_text(lux):
    if lux < 1000:
        return "%d lux" % lux
    if lux < 100000:
        return "%.1fk lux" % (lux / 1000)
    return "%dk lux" % (lux // 1000)


def _show_lux(lbl, lux, shown):
    """Put the live lux on the bottom line (only when the text changes: redraws are slow)."""
    text = _lux_text(lux)
    if text != shown:
        lbl.text = text
        lbl.color = 0xFF9D1C if lux >= 10000 else (0xFFD34D if lux >= BRIGHT_LUX else 0xAAAAAA)
    return text


def _uv_stop():
    global watch_until, live_level
    watch_until = 0.0
    live_level = None
    _live_stop()


def _watch_tick():
    """Docked watch: "LUX n" three times, then "UV n" (the bridge passes lux to the web
    page's live chart and watches UV for a torch). A sensor fault ends the watch, not
    the logging."""
    global _watch_n, live_level, live_at
    try:
        _watch_n += 1
        if _watch_n % 4 == 0:
            print("UV %d" % _live_read(True))
        else:
            lux = dlight_log.lux(_live_read(False))
            live_level, live_at = dlight_pet.level_for(lux), time.monotonic()
            absorb_feed(lux, live_at)
            if dock_anim:
                _live_label[0] = _show_lux(dock_anim[3], lux, _live_label[0])
            print("LUX %d" % lux)
    except Exception as e:
        print("ERR uv watch stopped: %r" % (e,))
        _uv_stop()


def cmd_watch(args):
    global watch_until
    if args == ["ON"]:
        watch_until = time.monotonic() + dlight_demo.WATCH_KEEPALIVE_S
    elif args == ["OFF"]:
        _uv_stop()
    elif args:
        return "ERR use WATCH ON or WATCH OFF"
    return "watch=%d" % (1 if watch_until else 0)


def cmd_demo(args):
    """DEMO shows the demo day; DEMO SUNNY / DARK / JOY / OFF sets it without the
    buttons; DEMO DONE is the bridge saying it has passed the day on."""
    if args:
        mode = dlight_demo.NONE if args[0] == "DONE" else dlight_demo.parse(args[0])
        if mode is None or len(args) > 1:
            return "ERR use DEMO, DEMO SUNNY, DEMO DARK, DEMO JOY, DEMO OFF or DEMO DONE"
        set_demo(mode)
        rest_screen()
    return "demo=%s" % dlight_demo.name(demo)


def cmd_goal(args):
    """GOAL <minutes> <minutes since midnight>: the sunflower's promise for today.
    GOAL 0 clears it; GOAL alone reports it."""
    global goal, today_seq
    if args:
        try:
            g = int(args[0])
            since_midnight = int(args[1]) if len(args) > 1 else 0
        except (ValueError, IndexError):
            return "ERR use GOAL <minutes> <minutes since midnight>"
        if not 0 <= g <= 600 or not 0 <= since_midnight < 1440:
            return "ERR use GOAL <minutes> <minutes since midnight>"
        goal = g
        today_seq = max(0, store.next_seq - since_midnight * 60 // INTERVAL_S)
        _goal_save()
    return "goal=%d today_seq=%d today_bright=%d" % (goal, today_seq, round(bright_minutes(today_seq)) if goal else 0)


COMMANDS = {"SCREEN": lambda args: show_status(), "DEMO": cmd_demo, "WATCH": cmd_watch, "GOAL": cmd_goal,
            "SIMDUMP": cmd_simdump, "SYNCED": cmd_synced, "SENDING": cmd_sending}


# --------------------------------------------------------------- awake loops
def sample_if_due():
    global due, last_note, _live_mode
    if time.time() < due:
        return
    last_note = take_sample()
    _live_mode = None  # the sample changed the gain and left the sensor in standby
    print(last_note)
    due += INTERVAL_S
    if time.time() >= due:  # fell behind (e.g. long dump): resync
        due = time.time() + INTERVAL_S
    _sm_save(due, resyncs, presses)


def docked_loop():
    """Serial terminal open: stay awake, sample on schedule, answer commands. The
    screen shows the animated sunflower the whole time (powered by the cable)."""
    global last_note, dock_anim
    print("D-Light badge logging firmware; commands: STATUS, DUMP, CLEAR YES, SCREEN, DEMO, WATCH ON")
    get_buttons()
    rest_screen()
    next_uv = 0.0
    frame, next_frame, next_refresh = 0, 0.0, time.monotonic() + DOCK_REFRESH_S
    while supervisor.runtime.serial_connected:
        if demo_expired():
            rest_screen()
        now = time.monotonic()
        if sending is not None:  # a day flows to the flower (the show)
            if now >= next_frame:
                sending_step(now)
                next_frame = now + PET_FRAME_S
        elif absorb:  # bright light on the docked badge: it soaks it up until the light goes
            if now - absorb_last > ABSORB_OUT_S:
                rest_screen()  # back to today's D-Light screen
                next_refresh = now + DOCK_REFRESH_S
            elif now >= next_frame:
                frame += 1
                try:
                    soak.draw(absorb, frame, absorb_level)
                except Exception as e:
                    print("screen error %r" % (e,))
                    rest_screen()
                next_frame = now + PET_FRAME_S
        elif dock_anim:  # the docked sunflower keeps moving; its numbers refresh now and then
            if now >= next_refresh:
                rest_screen()
                next_refresh = now + DOCK_REFRESH_S
            elif now >= next_frame:
                frame += 1
                try:
                    lv = live_level if watch_until and now - live_at < 3 else None
                    dlight_pet.draw(dock_anim[0], dock_anim[1], frame, dock_anim[2], lv)
                except Exception as e:
                    print("screen error %r" % (e,))
                    _screen_off()
                    dock_anim = None
                next_frame = now + PET_FRAME_S
        sample_if_due()
        check_console.poll(store, status_text, battery, COMMANDS, on_dump=lambda on: glow(0.6 if on else 0))
        down, changed = poll_buttons()
        if changed:  # a hold that began before this loop
            show_demo_change()
        elif down:
            last_note = show_status()
        now = time.monotonic()
        if watch_until and now >= watch_until:
            _uv_stop()
        if watch_until and now >= next_uv:
            _watch_tick()
            next_uv = time.monotonic() + dlight_demo.WATCH_PERIOD_S
        time.sleep(0.05)
    _uv_stop()
    rest_screen()  # off the cable: the screen goes dark again


def armed_loop():
    """A demo day is set and no host is listening: stay awake with DEMO on the
    screen. In deep sleep the badge would only notice the dock at its next
    wake, up to a minute later; awake, it answers the bridge at once."""
    get_buttons()
    rest_screen()
    while demo and not supervisor.runtime.serial_connected:
        if demo_expired():
            break
        sample_if_due()
        if poll_buttons()[1]:
            show_demo_change()  # the other day, or DEMO OFF
        time.sleep(0.05)
    rest_screen()


# ---------------------------------------------------------------------- main
wake = alarm.wake_alarm
now = time.time()
if demo and now >= demo_until:
    demo, demo_until = dlight_demo.NONE, 0
if isinstance(wake, alarm.pin.PinAlarm):
    presses += 1
    if due is None or not 0 < due - now <= INTERVAL_S:
        due = now + INTERVAL_S
        resyncs += 1
    _sm_save(due, resyncs, presses)
    get_buttons()
    for _i, _p in enumerate((board.D1, board.D2)):
        if wake.pin == _p:  # this button is (or was) down since before start-up
            pressed.preload(_i, CODE_START - WAKE_CREDIT_S)
    last_note = show_status()
else:
    # Timer wake, reset, power-on or reload. If the clock agrees with the
    # schedule, keep it; otherwise (first boot, reset, clock did not survive
    # deep sleep) restart the schedule from now.
    if due is None or abs(now - due) > 5:
        if due is not None:
            resyncs += 1
        due = now
    # A non-timed boot (power-on, Reset button, brown-out, watchdog) means the
    # badge was down for an unknown time; the Pi needs to know where (reset
    # list, data-format.md 3.4). Code reloads keep running and do not count.
    after_reset = wake is None and supervisor.runtime.run_reason == supervisor.RunReason.STARTUP
    last_note = take_sample(after_reset)
    print(last_note)
    due += INTERVAL_S
    if "battery" in last_note:
        due = time.time() + LOW_BAT_RETRY_S
    elif last_lux >= BRIGHT_LUX and not demo and not supervisor.runtime.usb_connected:
        _sm_save(due, resyncs, presses)
        last_note = show_status()   # out in the sun: the soaking screen stays while the light does
_sm_save(due, resyncs, presses)

# Stay awake while a host is listening or a demo day waits for the dock.
while True:
    if supervisor.runtime.serial_connected:
        docked_loop()
    elif demo:
        armed_loop()
    else:
        break

# Deep sleep until the next sample or a button press. D1/D2 have pull-downs and
# read high when pressed.
_screen_off()
release_buttons()
if i2c is not None:
    try:
        i2c.deinit()
    except Exception:
        pass
alarms = [alarm.time.TimeAlarm(epoch_time=due if due > time.time() else time.time() + 1)]
for p in (board.D1, board.D2):
    try:
        alarms.append(alarm.pin.PinAlarm(pin=p, value=True, pull=True))
    except Exception as e:
        print("pin alarm", p, repr(e))
alarm.exit_and_deep_sleep_until_alarms(*alarms)
