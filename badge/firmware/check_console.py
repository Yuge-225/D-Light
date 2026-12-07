# D-Light badge: temporary text commands over USB serial, for checking only.
# SUN-6 replaces this whole file with the real docking protocol; code.py only
# calls poll(store, status_fn, battery_fn) and nothing else in here.
#
# Commands (one per line, upper or lower case):
#   STATUS      one-line summary
#   DUMP        header facts, then all records as CSV, between BEGIN and END
#   CLEAR YES   forget all records and resets (sequence numbers keep counting)
#   SCREEN      light the status screen once, as a button press would
#   DEMO ...    demo day for the show, and WATCH ON / OFF for the docked UV
#               watch (SUN-12); both are handled in code.py
#   WIPE YES    only when the NVM holds data this firmware cannot read
#               (e.g. an older layout); keeps the old next_seq when it can
# Every reply line starts with OK, ERR, BEGIN, END or a record.

import sys

import supervisor

import dlight_log

_line = ""


_battery = lambda: (None, None)
# More commands, given by code.py: name -> function(list of the other words,
# upper case) returning a short text. A text that starts with ERR is sent as is.
_extra = {}
_on_dump = None  # on_dump(True) before a DUMP, on_dump(False) after (the badge's gold glow)


def _reply(*lines):
    for ln in lines:
        print(ln)


def _dump(store):
    v, pct = _battery()
    _reply("BEGIN v=%d count=%d first_seq=%d next_seq=%d capacity=%d overwritten=%d "
           "interval_s=%d als_gain=%d uvs_gain=%d res_bits=%d uvs_per_uvi=%.1f "
           "battery_percent=%s battery_v=%s resets=%s resets_total=%d"
           % (dlight_log.VERSION, store.count, store.first_seq, store.next_seq,
              store.capacity, store.overwritten, dlight_log.INTERVAL_S,
              dlight_log.ALS_GAIN, dlight_log.UVS_GAIN, dlight_log.RESOLUTION_BITS,
              dlight_log.UVS_PER_UVI,
              "%.1f" % pct if pct is not None else "null",
              "%.3f" % v if v is not None else "null",
              ",".join(str(r) for r in store.resets()) or "-", store.resets_total))
    print("seq,als_raw,uvs_raw,flags,lux,uvi")
    n = 0
    for seq, als, uvs, flags in store.records():
        n += 1
        print("%d,%d,%d,%d,%.1f,%.3f" % (seq, als, uvs, flags,
                                        dlight_log.lux(als), dlight_log.uvi(uvs)))
    _reply("END count=%d" % n)


def _handle(cmd, store, status_fn):
    words = cmd.strip().upper().split()
    if not words:
        return
    if words[0] == "STATUS":
        _reply("OK " + status_fn())
    elif words[0] == "DUMP":
        if store.error:
            _reply("ERR " + store.error)
        else:
            if _on_dump:
                _on_dump(True)
            try:
                _dump(store)
            finally:
                if _on_dump:
                    _on_dump(False)
    elif words == ["CLEAR", "YES"]:
        try:
            store.clear()
            _reply("OK cleared next_seq=%d" % store.next_seq)
        except dlight_log.StoreError as e:
            _reply("ERR %s" % e)
    elif words == ["WIPE", "YES"]:
        if not store.error:
            _reply("ERR store is readable; use CLEAR YES")
        else:
            store.wipe(dlight_log.old_next_seq())
            _reply("OK wiped next_seq=%d" % store.next_seq)
    elif words[0] in _extra:
        text = _extra[words[0]](words[1:])
        _reply(text if text.startswith("ERR") else "OK " + text)
    else:
        _reply("ERR unknown command %r (STATUS, DUMP, CLEAR YES)" % cmd.strip())


def poll(store, status_fn, battery_fn=None, extra=None, on_dump=None):
    """Read whatever serial input is waiting and run complete lines."""
    global _line, _battery, _extra, _on_dump
    if on_dump is not None:
        _on_dump = on_dump
    if battery_fn is not None:
        _battery = battery_fn
    if extra is not None:
        _extra = extra
    while supervisor.runtime.serial_bytes_available:
        ch = sys.stdin.read(1)
        if ch in "\r\n":
            if _line:
                _handle(_line, store, status_fn)
            _line = ""
        else:
            _line += ch
