#!/usr/bin/env python3
"""D-Light dock bridge: read a docked badge over USB serial and upload its
records to the sunflower's sync server.

The badge firmware answers `DUMP` on its USB serial console with every stored
record. The sunflower (github.com/Yuge-225/D-Light) only accepts an HTTP POST
to /api/sync with {"samples": [{"t", "lux", "uvi"}]}. This script sits between
the two, on whichever computer the badge's cable is plugged into.

Standard library only (no pyserial), so it runs on the Pi and on a Mac as is.

    python3 badge_dock.py                # read the badge once and upload
    python3 badge_dock.py --dry-run      # read and summarise, upload nothing
    python3 badge_dock.py --loop         # stay running; upload on every dock
    python3 badge_dock.py --replay FILE --end-now   # re-send a saved dump as
                                                    # if it had just ended
    python3 badge_dock.py --loop --demo  # for the show, see demo/DEMO.md

Every dump is saved to the archive folder before anything else happens.

Demo mode (--demo, with --loop). A long press on the badge sets a demo day,
"sunny" or "dark", or "joy" (both buttons). When such a badge docks, nothing is uploaded and the upload
state is left alone; the bridge asks the sunflower's demo wrapper
(demo/flower_demo.py) to act out that day and tells the badge it is done. The
port then stays open and the badge reports its UV reading four times a second:
a UV torch on the docked badge makes the flower jump for joy.
"""

import argparse
import glob
import json
import os
import re
import select
import sys
import termios
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

FLAG_ALS_SAT = 0x1
FLAG_UVS_SAT = 0x2
FLAG_SENSOR_ERR = 0x4
FLAG_LOW_BAT = 0x8

PORT_GLOBS = ("/dev/ttyACM*", "/dev/cu.usbmodem*")
# CircuitPython writes its status into the terminal title; strip those.
TITLE_ESCAPE = re.compile(r"\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)")
DEMO_DAYS = ("sunny", "dark", "joy")  # what a badge can ask for; "joy" is the jubilant routine
WATCH_KEEPALIVE_S = 10  # the badge stops its UV watch 30 s after the last WATCH ON
UVS_PER_UVI = 575       # live UV counts per UV index (gain 18, 18-bit; see RECORD_LAYOUT.md)

# Samples per POST. The sunflower reacts once per POST, so a full badge (1620
# records) must go out in one request; only an oversized replay is split.
CHUNK = 2000


class DockError(Exception):
    pass


# ------------------------------------------------------------------- serial

def sun_minutes(records):
    """The sunflower's rule: a one-minute record counts 0 below 1,000 lux, then in
    proportion up to a full minute at 10,000 lux."""
    return sum(min(1.0, r["lux"] / 10000.0) for r in records if r["lux"] >= 1000)

def find_ports():
    ports = []
    for pattern in PORT_GLOBS:
        ports.extend(sorted(glob.glob(pattern)))
    return ports


def open_port(path):
    """Open the badge's serial port in raw mode. Opening it raises DTR, which
    is what makes the firmware stay awake and answer commands."""
    fd = os.open(path, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
    try:
        attrs = termios.tcgetattr(fd)
        attrs[0] = 0  # iflag: no translation
        attrs[1] = 0  # oflag
        attrs[2] = termios.CS8 | termios.CREAD | termios.CLOCAL
        attrs[3] = 0  # lflag: no echo, no line editing, no signals
        attrs[4] = attrs[5] = termios.B115200
        attrs[6][termios.VMIN] = 0
        attrs[6][termios.VTIME] = 0
        termios.tcsetattr(fd, termios.TCSANOW, attrs)
        termios.tcflush(fd, termios.TCIOFLUSH)
    except Exception:
        os.close(fd)
        raise
    return fd


class Lines:
    """Line reader over a non-blocking file descriptor."""

    def __init__(self, fd):
        self.fd = fd
        self.buf = b""

    def read(self, timeout):
        """Return the lines that arrive within `timeout` seconds (maybe none)."""
        ready, _, _ = select.select([self.fd], [], [], timeout)
        if not ready:
            return []
        try:
            data = os.read(self.fd, 65536)
        except BlockingIOError:
            return []
        except OSError as e:
            raise DockError("the badge went away while reading (%s)" % e)
        if not data:
            raise DockError("the badge went away while reading")
        self.buf += data
        *done, self.buf = self.buf.split(b"\n")
        out = []
        for raw in done:
            text = TITLE_ESCAPE.sub("", raw.decode("utf-8", "replace")).strip()
            if text:
                out.append(text)
        return out


def send(fd, text):
    os.write(fd, text.encode() + b"\r\n")


class Badge:
    """The badge's serial console, open for as long as it is needed."""

    def __init__(self, path):
        self.path = path
        self.fd = open_port(path)
        self.lines = Lines(self.fd)

    def close(self):
        try:
            os.close(self.fd)
        except OSError:
            pass

    def send(self, text):
        try:
            send(self.fd, text)
        except OSError as e:
            raise DockError("the badge went away while writing (%s)" % e)

    def wake(self, timeout, log):
        """Wait until the badge answers STATUS; returns its status text. A
        badge in deep sleep only notices the open port when it next wakes (up
        to a minute), so keep asking."""
        deadline = time.time() + timeout
        next_ask = 0.0
        while True:
            now = time.time()
            if now > deadline:
                raise DockError("no answer from the badge within %d s" % timeout)
            if now >= next_ask:
                self.send("STATUS")
                next_ask = now + 5
            for ln in self.lines.read(0.5):
                if ln.startswith("OK records="):
                    log("badge: " + ln[3:])
                    return ln[3:]

    def dump(self, timeout, command="DUMP"):
        """Ask for every record (or, with SIMDUMP, a generated day). Returns (dump_lines, dock_time)."""
        self.send(command)
        deadline = time.time() + timeout
        dump = []
        dock_time = None
        while True:
            if time.time() > deadline:
                raise DockError("the dump did not finish")
            for ln in self.lines.read(0.5):
                if ln.startswith("ERR"):
                    raise DockError("badge says: " + ln)
                if ln.startswith("BEGIN "):
                    dump = [ln]
                    dock_time = time.time()
                elif dump:
                    dump.append(ln)
                    if ln.startswith("END "):
                        return dump, dock_time

    def ask(self, text, expect, timeout=5):
        """Send a command; return its answer (the line that starts with
        `expect`, or an ERR line), or None if none came in time. Other lines,
        such as UV readings, are passed over."""
        self.send(text)
        deadline = time.time() + timeout
        while time.time() < deadline:
            for ln in self.lines.read(0.5):
                if ln.startswith(expect) or ln.startswith("ERR"):
                    return ln
        return None

    def clear(self, log):
        reply = self.ask("CLEAR YES", "OK cleared", timeout=90)
        if reply is None:
            log("badge did not confirm the clear")
            return False
        log("badge: " + reply)
        return reply.startswith("OK")


def parse_status(text):
    """'records=3/1620 next_seq=3 ... demo=sunny watch=0' to a dict."""
    out = {}
    for word in text.split():
        key, eq, value = word.partition("=")
        if eq:
            out[key] = value
    return out


# ------------------------------------------------------------------ parsing
def parse_dump(dump):
    """Turn BEGIN..END lines into (header dict, list of record dicts)."""
    if not dump or not dump[0].startswith("BEGIN "):
        raise DockError("dump does not start with BEGIN")
    header = {}
    for word in dump[0].split()[1:]:
        key, _, value = word.partition("=")
        header[key] = value
    records = []
    end_count = None
    for ln in dump[1:]:
        if ln.startswith("END "):
            end_count = int(ln.split("count=")[1])
            break
        parts = ln.split(",")
        if len(parts) != 6 or not parts[0].isdigit():
            continue  # the CSV title line, or a firmware log line
        records.append({
            "seq": int(parts[0]), "als_raw": int(parts[1]), "uvs_raw": int(parts[2]),
            "flags": int(parts[3]), "lux": float(parts[4]), "uvi": float(parts[5]),
        })
    if end_count is None:
        raise DockError("dump has no END line")
    if end_count != len(records):
        raise DockError("badge sent %d records but announced %d" % (len(records), end_count))
    return header, records


def reset_points(header, records):
    """Sequence numbers where the badge restarted after being off."""
    raw = header.get("resets", "-")
    if raw in ("-", ""):
        return []
    seqs = {r["seq"] for r in records}
    return sorted(int(x) for x in raw.split(",") if int(x) in seqs)


def assign_times(header, records, dock_time, include_old):
    """Give every record a Unix time. The badge has no clock: the newest
    record was taken just before docking and each earlier one is one interval
    older. A restart breaks that chain, because nobody knows how long the
    badge was off; records from before the last restart are left out unless
    `include_old`, in which case they are placed as if it was off for no time.
    Returns (timed records, number left out)."""
    interval = int(header.get("interval_s", 60))
    next_seq = int(header["next_seq"])
    resets = reset_points(header, records)
    # A restart on the very first record only says "this is where it began".
    cut = max((s for s in resets if records and s > records[0]["seq"]), default=None)
    timed, left_out = [], 0
    for r in records:
        before_restart = cut is not None and r["seq"] < cut
        if before_restart and not include_old:
            left_out += 1
            continue
        t = int(round(dock_time - (next_seq - r["seq"]) * interval))
        timed.append(dict(r, t=t, time_approx=before_restart))
    return timed, left_out


def summarise(header, records, timed, left_out, log):
    interval = int(header.get("interval_s", 60))
    log("records on badge: %s (seq %s to %d), battery %s%% %s V, restarts %s"
        % (header.get("count"), header.get("first_seq"), int(header["next_seq"]) - 1,
           header.get("battery_percent"), header.get("battery_v"), header.get("resets")))
    errors = sum(1 for r in records if r["flags"] & FLAG_SENSOR_ERR)
    low = sum(1 for r in records if r["flags"] & FLAG_LOW_BAT)
    if errors:
        log("  %d records have a sensor error and are not uploaded" % errors)
    if low:
        log("  %d records were taken on a low battery; if the badge paused before "
            "being charged, earlier times are too late by the length of the pause" % low)
    if left_out:
        log("  %d records are from before the last restart, time unknown: not uploaded "
            "(--include-old sends them anyway)" % left_out)
    good = [r for r in timed if not r["flags"] & FLAG_SENSOR_ERR]
    guessed = sum(1 for r in good if r["time_approx"])
    if guessed:
        log("  %d records are from before the last restart; their times are a guess "
            "(placed as if the badge was never off)" % guessed)
    if good:
        fmt = lambda t: time.strftime("%Y-%m-%d %H:%M", time.localtime(t))
        bright = round(sun_minutes(good))
        log("  usable: %d records, %s to %s" % (len(good), fmt(good[0]["t"]), fmt(good[-1]["t"])))
        log("  lux min %.0f, max %.0f; sun minutes (weighted by strength): %d; highest UV index %.2f"
            % (min(r["lux"] for r in good), max(r["lux"] for r in good),
               bright * interval // 60, max(r["uvi"] for r in good)))
    return good


# ------------------------------------------------------------------- upload
def post_samples(url, badge_id, samples, log, extra=None, replies=None):
    """POST to the sunflower in chunks. Returns the number it said it added.
    `extra`: more fields for the body (battery; demo + replace_day for a generated day).
    `replies`: a list that gets the sunflower's answers (its bright minutes for the day)."""
    added = 0
    for i in range(0, len(samples), CHUNK):
        body = {**(extra or {}), "badge_id": badge_id,
                "samples": [{"t": s["t"], "lux": s["lux"], "uvi": s["uvi"]}
                            for s in samples[i:i + CHUNK]]}
        req = urllib.request.Request(url.rstrip("/") + "/api/sync", json.dumps(body).encode(),
                                     {"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                reply = json.loads(resp.read().decode())
        except (urllib.error.URLError, OSError, ValueError) as e:
            raise DockError("could not upload to %s: %s (is the sunflower running, "
                            "and without --no-server?)" % (url, e))
        if not reply.get("ok"):
            raise DockError("the sunflower refused the upload: %r" % reply)
        log("sunflower: %s" % json.dumps(reply))
        if replies is not None:
            replies.append(reply)
        added += int(reply.get("added", 0))
    return added


# --------------------------------------------------------------- today's goal
def flower_promise(url):
    """Today's sun promise from the sunflower (0 = none), or None if it cannot be asked."""
    try:
        with urllib.request.urlopen(url.rstrip("/") + "/api/state", timeout=3) as resp:
            return int(json.loads(resp.read().decode()).get("promise_min") or 0)
    except (urllib.error.URLError, OSError, ValueError):
        return None


def web_goal(web_url):
    """(goal, minute the day started) from the web page: its goal is the one goal, and
    its "New day" button restarts the day. None if the page cannot be asked."""
    try:
        with urllib.request.urlopen(web_url.rstrip("/") + "/api/state", timeout=3) as resp:
            s = json.loads(resp.read().decode())
        return int(s.get("today_goal") or 0), int(s.get("day_start_min") or 0)
    except (urllib.error.URLError, OSError, ValueError, TypeError):
        return None


def push_goal(args, badge, log, last=None):
    """Tell the badge today's goal, so its status screen (a short press) shows
    today's bright minutes against it. The badge has no clock: the minutes since the
    day started (midnight, or the web page's "New day") tell it which of its records
    are today's. Returns what was sent, or `last` when nothing changed or the badge
    cannot take it (older firmware)."""
    got = web_goal(args.web_url) if getattr(args, "web_url", None) else None
    if got is None:
        promise = flower_promise(args.url)
        got = None if promise is None else (promise, 0)
    if got is None or got == last:
        return last
    goal, start = got
    lt = time.localtime()
    since = max(0, lt.tm_hour * 60 + lt.tm_min - start)
    reply = badge.ask("GOAL %d %d" % (goal, since), "OK goal=")
    if reply and reply.startswith("OK goal="):
        log("badge: " + reply[3:] + (" (day restarted %d min ago)" % since if start else ""))
        return got
    if reply and reply.startswith("ERR unknown command"):
        log("this badge firmware cannot show the promise (older firmware)")
        return -1                                   # do not ask again on this dock
    return last


# --------------------------------------------------------------------- demo
def post_demo(url, cmd, log):
    """Ask the sunflower's demo wrapper for 'sunny', 'dark' or 'joy'."""
    req = urllib.request.Request(url.rstrip("/") + "/demo", json.dumps({"cmd": cmd}).encode(),
                                 {"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            reply = json.loads(resp.read().decode())
    except (urllib.error.URLError, OSError, ValueError) as e:
        raise DockError("could not reach the demo wrapper at %s: %s (was the sunflower "
                        "started with demo/start_demo.sh?)" % (url, e))
    if not reply.get("ok"):
        raise DockError("the demo wrapper refused %r: %r" % (cmd, reply))
    log("sunflower demo: %s" % json.dumps(reply))


class UvTrigger:
    """Decides when the UV readings mean "a UV torch is on the badge".

    Fires once when `count` readings in a row are at or above `threshold`.
    It can fire again only after `cooldown` seconds and after the reading has
    dropped below half the threshold, so a torch held still gives one reaction."""

    def __init__(self, threshold, count=3, cooldown=10.0):
        self.threshold = threshold
        self.count = count
        self.cooldown = cooldown
        self.run = 0
        self.armed = True
        self.fired_at = None

    def feed(self, raw, now):
        if raw < self.threshold / 2:
            self.armed = True
        if raw < self.threshold:
            self.run = 0
            return False
        self.run += 1
        if not self.armed or self.run < self.count:
            return False
        if self.fired_at is not None and now - self.fired_at < self.cooldown:
            return False
        self.armed = False
        self.fired_at = now
        return True


def show_sending(args, badge, records, bright, log, demo=None):
    """For the show (--demo): before the upload, the day 'flows' from the badge to the flower
    for --feed-show seconds. The flower and the web page are told (POST /api/sending), the
    badge plays its sending animation (SENDING, newer firmware), then the data goes."""
    secs = getattr(args, "feed_show", 0) or 0
    if secs <= 0:
        return
    body = {"records": records, "bright_minutes": bright, "seconds": secs, "demo": demo, "source": "badge"}
    try:
        req = urllib.request.Request(args.url.rstrip("/") + "/api/sending", json.dumps(body).encode(),
                                     {"Content-Type": "application/json"})
        urllib.request.urlopen(req, timeout=3).close()
    except OSError as e:
        log("could not tell the sunflower a day is on its way (%s)" % e)
    if badge is not None:
        try:
            reply = badge.ask("SENDING %d %d %d" % (secs, records, round(bright)), "OK sending", timeout=4)
            if reply and reply.startswith("ERR"):
                log("this badge firmware has no sending animation (older firmware)")
        except DockError:
            badge = None
    log("sending %d records (%d bright minutes) to the sunflower, slowly, for the show: %d s"
        % (records, round(bright), secs))
    end = time.time() + secs
    while time.time() < end:
        if badge is None:
            time.sleep(0.5)
            continue
        try:
            badge.lines.read(0.5)          # keep the console drained (live readings) while it plays
        except DockError:
            badge = None


def tell_synced(badge, records, replies, log):
    """The flower has the data: the badge plays its 'Sent!' animation (newer firmware)."""
    mins = int(round(float(replies[-1].get("bright_minutes") or 0))) if replies else 0
    try:
        reply = badge.ask("SYNCED %d %d" % (records, mins), "OK synced", timeout=8)
    except DockError:
        return
    if reply and reply.startswith("OK synced"):
        log("badge: " + reply[3:])


def send_generated_day(args, badge, day, log):
    """Sunny / dark demo day, the cable way: the badge generates the day (SIMDUMP) and sends
    it over USB like real records; it goes to the sunflower marked as generated and replaces
    today there. Stored records and the upload memory are not touched. Returns False when the
    badge's firmware cannot do it (then the flower makes the day itself, as before)."""
    lt = time.localtime()
    try:
        dump, dock_time = badge.dump(args.timeout, "SIMDUMP %s %d" % (day.upper(), lt.tm_hour * 60 + lt.tm_min))
    except DockError as e:
        if "unknown command" in str(e):
            log("this badge firmware cannot send a generated day (older firmware)")
            return False
        raise
    header, records = parse_dump(dump)
    timed, _ = assign_times(header, records, dock_time, include_old=True)
    bright = round(sun_minutes(timed))
    log("DEMO: the badge sent a generated %s day over the cable: %d records, %d bright minutes. "
        "Not measured." % (day, len(timed), bright))
    show_sending(args, badge, len(timed), bright, log, demo=day)
    replies = []
    post_samples(args.url, args.badge_id, timed, log, {"demo": day, "replace_day": True}, replies)
    tell_synced(badge, len(timed), replies, log)
    return True


def act_demo_day(args, badge, day, log):
    """Pass a demo day on to the sunflower, then tell the badge it is done."""
    log("DEMO: the badge asks for '%s'. This is not sensor data; no real record is uploaded." % day)
    if day == "joy" or not send_generated_day(args, badge, day, log):
        post_demo(args.demo_url, day, log)
    reply = badge.ask("DEMO DONE", "OK demo=")
    if reply != "OK demo=-":
        log("the badge did not confirm DEMO DONE (%r); its demo day ends by itself after 10 minutes" % reply)


class LivePoster:
    """Sends the docked badge's live readings to the web page's chart, in the
    background, a batch at most twice a second. Readings are dropped, never
    queued up, when the page is not there."""

    def __init__(self, web_url, log):
        self.url = web_url.rstrip("/") + "/api/live"
        self.log = log
        self.points = []
        self.lock = threading.Lock()
        self.uvi = 0.0
        self.failed = False
        threading.Thread(target=self._run, daemon=True).start()

    def lux(self, value):
        with self.lock:
            self.points = (self.points + [{"t": time.time(), "lux": value, "uvi": self.uvi}])[-20:]

    def _run(self):
        while True:
            time.sleep(0.5)
            with self.lock:
                batch, self.points = self.points, []
            if not batch:
                continue
            req = urllib.request.Request(self.url, json.dumps({"points": batch}).encode(),
                                         {"Content-Type": "application/json"})
            try:
                urllib.request.urlopen(req, timeout=2).close()
                self.failed = False
            except (urllib.error.URLError, OSError):
                if not self.failed:
                    self.log("live light: the web page is not reachable at %s" % self.url)
                self.failed = True


_live = None


def watch_uv(args, badge, log):
    """Stay on the docked badge's console until it leaves. Returns when it is gone."""
    trigger = UvTrigger(args.uv_threshold, args.uv_count, args.uv_cooldown)
    # bright light on the docked badge: the flower sings and dances (again every --dance-gap s
    # while it stays bright; once more after the light went away and came back)
    dance_gap = getattr(args, "dance_gap", 0) or 0
    sun = UvTrigger(getattr(args, "dance_lux", 1000), 3, dance_gap) if dance_gap > 0 else None
    sun_lit_since = None
    next_keepalive = 0.0
    goal = None
    supported = None
    peak, next_report = 0, time.time() + 1
    global _live
    if _live is None and getattr(args, "web_url", None):
        _live = LivePoster(args.web_url, log)
    log("watching the docked badge for UV light (threshold %d raw counts, %d readings in a row)"
        % (args.uv_threshold, args.uv_count))
    while os.path.exists(badge.path):
        now = time.time()
        try:
            if supported is not False and now >= next_keepalive:
                badge.send("WATCH ON")
                next_keepalive = now + WATCH_KEEPALIVE_S
                if goal != -1:                      # a promise made while the badge sits on the dock
                    goal = push_goal(args, badge, log, goal)
            lines = badge.lines.read(0.5)
        except DockError:
            return
        for ln in lines:
            if ln.startswith("LUX "):
                try:
                    lux = float(ln[4:])
                except ValueError:
                    continue
                supported = True
                if _live:
                    _live.lux(lux)
                if sun is not None:
                    now_t = time.time()
                    fire = sun.feed(lux, now_t)
                    if lux >= sun.threshold:          # still lit: dance again every dance_gap s
                        sun_lit_since = sun_lit_since or now_t
                        if not fire and sun.fired_at is not None and now_t - sun.fired_at >= dance_gap:
                            sun.fired_at, fire = now_t, True
                    else:
                        sun_lit_since = None
                    if fire:
                        log("bright light on the docked badge (%d lux): the flower sings and dances" % lux)
                        try:
                            post_demo(args.demo_url, "sunbath", log)
                        except DockError as e:
                            log("failed: %s" % e)
            elif ln.startswith("UV "):
                try:
                    raw = int(ln[3:])
                except ValueError:
                    continue
                supported = True
                if _live:
                    _live.uvi = round(raw / UVS_PER_UVI, 2)
                peak = max(peak, raw)
                if trigger.feed(raw, time.time()):
                    log("UV reading %d: a UV light is on the docked badge" % raw)
                    try:
                        post_demo(args.demo_url, "joy", log)
                    except DockError as e:
                        log("failed: %s" % e)
            elif ln.startswith("EVT demo="):
                day = ln[len("EVT demo="):]
                try:
                    # Act only if the badge still carries that day: the line
                    # may be an old one that was waiting in a buffer.
                    if day in DEMO_DAYS and badge.ask("DEMO", "OK demo=") == "OK demo=" + day:
                        act_demo_day(args, badge, day, log)
                except DockError as e:
                    log("failed: %s" % e)
            elif ln.startswith("ERR unknown command") and supported is None:
                supported = False
                log("this badge firmware has no UV watch and no demo days (older firmware)")
        if args.uv_log and time.time() >= next_report:
            log("uv: highest raw reading in the last second %d" % peak)
            peak, next_report = 0, time.time() + 1


# -------------------------------------------------------------------- state
def load_state(path):
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return {}


def save_dump(folder, dump, dock_time, port):
    folder.mkdir(parents=True, exist_ok=True)
    name = time.strftime("dump-%Y%m%d-%H%M%S.txt", time.localtime(dock_time))
    path = folder / name
    path.write_text("# badge_dock dock_time=%.0f port=%s\n" % (dock_time, port)
                    + "\n".join(dump) + "\n")
    return path


def read_saved_dump(path):
    lines = Path(path).read_text().splitlines()
    dock_time = None
    if lines and lines[0].startswith("# badge_dock"):
        m = re.search(r"dock_time=(\d+)", lines[0])
        dock_time = float(m.group(1)) if m else None
        lines = lines[1:]
    return lines, dock_time


# --------------------------------------------------------------------- main
def sync_once(args, port, log, badge=None):
    """Read, summarise and upload. `badge` is an already open, awake Badge;
    without one the port is opened here and closed again."""
    if badge is None and not args.replay:
        badge = Badge(port)
        try:
            log("reading the badge on %s (can take up to a minute)" % port)
            badge.wake(args.timeout, log)
            return sync_once(args, port, log, badge)
        finally:
            badge.close()
    home = Path(args.home).expanduser()
    state_path = home / "state.json"
    if args.replay:
        dump, dock_time = read_saved_dump(args.replay)
        if args.end_now or dock_time is None:
            dock_time = time.time()
        log("replay: every record is sent with a new time, so anything the sunflower "
            "already has from this dump is counted twice; use a fresh --data folder")
    else:
        dump, dock_time = badge.dump(args.timeout + 60)
        log("dump saved to %s" % save_dump(home / "dumps", dump, dock_time, port))
    header, records = parse_dump(dump)
    timed, left_out = assign_times(header, records, dock_time, args.include_old)
    good = summarise(header, records, timed, left_out, log)

    # Only send what this computer has not sent before. The badge never
    # reuses a sequence number, so the last one sent is enough to remember.
    state = load_state(state_path)
    last_sent = state.get("last_sent_seq", -1)
    if args.replay or args.resend or int(header["next_seq"]) <= last_sent:
        last_sent = -1
    fresh = [r for r in good if r["seq"] > last_sent]
    if len(fresh) < len(good):
        log("  %d of them were uploaded on an earlier dock; %d are new"
            % (len(good) - len(fresh), len(fresh)))
    if args.dry_run:
        log("dry run: nothing uploaded")
        return
    if not fresh:
        log("nothing new to upload")
        return
    extra = {}
    for k in ("battery_percent", "battery_v"):
        try:
            extra[k] = float(header.get(k))
        except (TypeError, ValueError):
            pass
    if args.demo and badge is not None:
        show_sending(args, badge, len(fresh), round(sun_minutes(fresh)), log)
    replies = []
    added = post_samples(args.url, args.badge_id, fresh, log, extra, replies)
    log("uploaded %d records; the sunflower stored %d new ones" % (len(fresh), added))
    if not args.replay:
        home.mkdir(parents=True, exist_ok=True)
        state_path.write_text(json.dumps({"last_sent_seq": fresh[-1]["seq"],
                                          "at": int(dock_time)}))
        if args.clear:
            badge.clear(log)
    if badge is not None:                           # after the upload memory is saved
        tell_synced(badge, len(fresh), replies, log)


def dock_session(args, port, log):
    """One dock in --loop mode, from the port appearing to the work being done.
    With --demo it returns only when the badge has left."""
    badge = Badge(port)
    try:
        log("reading the badge on %s (can take up to a minute)" % port)
        day = parse_status(badge.wake(args.timeout, log)).get("demo", "-")
        try:
            if args.demo and day in DEMO_DAYS:
                act_demo_day(args, badge, day, log)
            else:
                if day in DEMO_DAYS:
                    log("the badge carries a demo day (%s) but --demo is off: uploading its real records" % day)
                sync_once(args, port, log, badge)
        except DockError as e:
            log("failed: %s" % e)
        if not args.demo:                           # with --demo, watch_uv sends it (and keeps it current)
            try:
                push_goal(args, badge, log)
            except DockError as e:
                log("failed: %s" % e)
        if args.demo:
            watch_uv(args, badge, log)
    finally:
        badge.close()


def pick_port(args):
    if args.port:
        return args.port if os.path.exists(args.port) else None
    ports = find_ports()
    if len(ports) > 1:
        raise DockError("more than one serial device (%s); choose with --port" % ", ".join(ports))
    return ports[0] if ports else None


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--port", help="serial device; default: the only /dev/ttyACM* or /dev/cu.usbmodem*")
    ap.add_argument("--url", default="http://127.0.0.1:8765", help="sunflower sync server")
    ap.add_argument("--home", default="~/dlight_badge", help="folder for saved dumps and the upload state")
    ap.add_argument("--badge-id", default="badge-1")
    ap.add_argument("--timeout", type=int, default=90, help="seconds to wait for the badge to answer")
    ap.add_argument("--dry-run", action="store_true", help="read and summarise, upload nothing")
    ap.add_argument("--loop", action="store_true", help="keep running and upload on every dock")
    ap.add_argument("--include-old", action="store_true", help="also send records from before the last restart")
    ap.add_argument("--resend", action="store_true", help="send everything, even records sent before")
    ap.add_argument("--clear", action="store_true", help="empty the badge after a successful upload")
    ap.add_argument("--replay", metavar="FILE", help="use a saved dump instead of a badge")
    ap.add_argument("--end-now", action="store_true", help="with --replay: place the dump as if it ended now")
    ap.add_argument("--demo", action="store_true",
                    help="with --loop: act on the badge's demo day and watch the docked badge for UV light")
    ap.add_argument("--feed-show", type=float, default=35.0,
                    help="with --demo: seconds the day takes to 'flow' to the flower (0 = at once)")
    ap.add_argument("--demo-url", default="http://127.0.0.1:8766", help="the sunflower's demo wrapper")
    ap.add_argument("--web-url", default="http://127.0.0.1:8000",
                    help="the web page: today's goal, its New day button, and the live light chart")
    ap.add_argument("--dance-lux", type=float, default=1000,
                    help="with --demo: lux on the docked badge that makes the flower sing and dance")
    ap.add_argument("--dance-gap", type=float, default=15,
                    help="seconds between two dances while the light stays (0 = no dancing)")
    ap.add_argument("--uv-threshold", type=int, default=150,
                    help="raw UV count that means 'UV torch' (575 counts are one UV index)")
    ap.add_argument("--uv-count", type=int, default=3, help="readings in a row needed, four a second")
    ap.add_argument("--uv-cooldown", type=float, default=10.0, help="seconds between two reactions")
    ap.add_argument("--uv-log", action="store_true", help="print the highest UV reading every second")
    args = ap.parse_args()
    if args.demo and not args.loop:
        ap.error("--demo needs --loop")

    def log(msg):
        print(time.strftime("%H:%M:%S ") + msg, flush=True)

    try:
        if args.replay:
            sync_once(args, None, log)
            return 0
        if not args.loop:
            port = pick_port(args)
            if port is None:
                raise DockError("no badge found; is the cable on and does it carry data?")
            sync_once(args, port, log)
            return 0
        log("waiting for the badge (Ctrl-C to stop)")
        while True:
            port = pick_port(args)
            if port is None:
                time.sleep(1)
                continue
            time.sleep(2)  # let the port settle after it appears
            try:
                dock_session(args, port, log)
            except DockError as e:
                log("failed: %s" % e)
            except OSError as e:            # unplugged while it was opening (the port flickers)
                log("the badge went away while connecting (%s); waiting for it again" % e)
            if os.path.exists(port):
                log("done; take the badge off to dock again later")
            while os.path.exists(port):
                time.sleep(1)
            log("badge removed; waiting for the next dock")
    except DockError as e:
        log("error: %s" % e)
        return 2
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    sys.exit(main())
