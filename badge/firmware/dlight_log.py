# D-Light badge: record store in microcontroller.nvm (layout version 2).
# The byte layout is documented in RECORD_LAYOUT.md; keep the two in step.
# Needs only CircuitPython's built-in microcontroller module.
#
# Important property of CircuitPython 10 on the ESP32-S3: every assignment to
# microcontroller.nvm, however small, rewrites the whole 8 KB block in the
# ESP-IDF NVS partition (read, erase, write, commit). So this module reads the
# whole block once, changes it in RAM and writes it back with exactly one nvm
# assignment per stored sample. Header, reset list and record change together,
# and the flash wear is one block write per minute.

import microcontroller

MAGIC = b"DL"
VERSION = 2
RECORD_SIZE = 5
HEADER_SIZE = 24
RESET_SLOTS = 16
RESETS_OFFSET = HEADER_SIZE
RECORDS_OFFSET = RESETS_OFFSET + 4 * RESET_SLOTS  # 88

ALS_MAX = (1 << 18) - 1  # raw counts are 18-bit at the chosen resolution
UVS_MAX = (1 << 18) - 1

FLAG_ALS_SAT = 0x1  # raw ALS hit full scale (light at least this bright)
FLAG_UVS_SAT = 0x2  # raw UVS hit full scale
FLAG_SENSOR_ERR = 0x4  # sensor did not answer; ALS and UVS stored as 0
FLAG_LOW_BAT = 0x8  # battery below 3.50 V when the sample was taken

# Settings the raw values were taken with, written into the header so the Pi
# can check them (see RECORD_LAYOUT.md).
ALS_GAIN = 1
UVS_GAIN = 18
RESOLUTION_BITS = 18
INTERVAL_S = 60

# lux = 0.6 * ALS / (gain * integration factor); the factor is 1 at 18-bit.
# UVI: 2300 counts per UVI at gain 18, 20-bit, so 575 at gain 18, 18-bit.
LUX_PER_COUNT = 0.6 / ALS_GAIN
UVS_PER_UVI = 2300 * (UVS_GAIN / 18) * (2**RESOLUTION_BITS) / (2**20)


class StoreError(Exception):
    pass


def _u(b, off, n):
    return int.from_bytes(b[off:off + n], "little")


class Store:
    """Ring of fixed-size records; the record for sequence number s lives in
    slot s % capacity, so the sequence number is never stored per record."""

    def __init__(self, nvm=None):
        self.nvm = microcontroller.nvm if nvm is None else nvm
        self.size = len(self.nvm)
        self.capacity = (self.size - RECORDS_OFFSET) // RECORD_SIZE
        self.count = 0
        self.next_seq = 0
        self.overwritten = 0
        self.resets_total = 0
        self.fresh = False
        self.error = None  # set when NVM holds data this firmware must not touch
        try:
            self._load_header()
        except StoreError as e:
            self.error = str(e)

    # -- header ---------------------------------------------------------
    def _load_header(self):
        h = bytes(self.nvm[0:HEADER_SIZE])
        if h[0:2] != MAGIC:
            if h == bytes(HEADER_SIZE):  # never used: all zeros
                self.fresh = True
                return
            raise StoreError("NVM holds unknown data (magic %r)" % h[0:2])
        if h[2] != VERSION or h[3] != RECORD_SIZE or _u(h, 4, 2) != self.capacity:
            raise StoreError("NVM layout v%d/%dB/%d, firmware expects v%d/%dB/%d"
                             % (h[2], h[3], _u(h, 4, 2), VERSION, RECORD_SIZE, self.capacity))
        self.count = _u(h, 6, 2)
        self.next_seq = _u(h, 8, 4)
        self.overwritten = _u(h, 16, 4)
        self.resets_total = _u(h, 20, 2)
        if self.count > self.capacity or self.count > self.next_seq:
            raise StoreError("header count %d is impossible" % self.count)

    def _header_bytes(self):
        h = bytearray(HEADER_SIZE)
        h[0:2] = MAGIC
        h[2] = VERSION
        h[3] = RECORD_SIZE
        h[4:6] = self.capacity.to_bytes(2, "little")
        h[6:8] = self.count.to_bytes(2, "little")
        h[8:12] = self.next_seq.to_bytes(4, "little")
        h[12] = ALS_GAIN
        h[13] = UVS_GAIN
        h[14] = RESOLUTION_BITS
        h[15] = INTERVAL_S
        h[16:20] = min(self.overwritten, 0xFFFFFFFF).to_bytes(4, "little")
        h[20:22] = min(self.resets_total, 0xFFFF).to_bytes(2, "little")
        return h

    @property
    def full(self):
        return self.count >= self.capacity

    @property
    def first_seq(self):
        return self.next_seq - self.count

    # -- records --------------------------------------------------------
    @staticmethod
    def pack(als, uvs, flags=0):
        if als >= ALS_MAX:
            als, flags = ALS_MAX, flags | FLAG_ALS_SAT
        if uvs >= UVS_MAX:
            uvs, flags = UVS_MAX, flags | FLAG_UVS_SAT
        v = als | (uvs << 18) | ((flags & 0xF) << 36)
        return v.to_bytes(RECORD_SIZE, "little")

    @staticmethod
    def unpack(b):
        v = int.from_bytes(bytes(b), "little")
        return v & ALS_MAX, (v >> 18) & UVS_MAX, (v >> 36) & 0xF

    def _slot_offset(self, seq):
        return RECORDS_OFFSET + (seq % self.capacity) * RECORD_SIZE

    def append(self, als, uvs, flags=0, after_reset=False):
        """Store one sample and return its sequence number.

        When full, the oldest record is overwritten and `overwritten` counts it.
        after_reset=True also puts this sequence number on the reset list.
        """
        if self.error:
            raise StoreError(self.error)
        seq = self.next_seq
        buf = bytearray(self.nvm[0:self.size])  # one block read
        off = self._slot_offset(seq)
        buf[off:off + RECORD_SIZE] = self.pack(als, uvs, flags)
        if self.full:
            self.overwritten += 1
        else:
            self.count += 1
        self.next_seq += 1
        if after_reset:
            r = RESETS_OFFSET + 4 * (self.resets_total % RESET_SLOTS)
            buf[r:r + 4] = seq.to_bytes(4, "little")
            self.resets_total += 1
        buf[0:HEADER_SIZE] = self._header_bytes()
        self.nvm[0:self.size] = buf  # one block write
        return seq

    def records(self):
        """All stored records, oldest first, as (seq, als, uvs, flags).
        One NVM read; reading slice by slice would re-read 8 KB each time."""
        raw = bytes(self.nvm[0:self.size])
        out = []
        for seq in range(self.first_seq, self.next_seq):
            off = self._slot_offset(seq)
            out.append((seq,) + self.unpack(raw[off:off + RECORD_SIZE]))
        return out

    def last(self):
        if not self.count:
            return None
        seq = self.next_seq - 1
        off = self._slot_offset(seq)
        return (seq,) + self.unpack(self.nvm[off:off + RECORD_SIZE])

    def resets(self):
        """Sequence numbers of samples taken right after a non-timed boot,
        oldest first: at most the last 16, and only those still stored."""
        raw = bytes(self.nvm[RESETS_OFFSET:RECORDS_OFFSET])
        n = min(self.resets_total, RESET_SLOTS)
        out = []
        for k in range(self.resets_total - n, self.resets_total):
            r = 4 * (k % RESET_SLOTS)
            s = _u(raw, r, 4)
            if self.first_seq <= s < self.next_seq:
                out.append(s)
        return out

    # -- maintenance ----------------------------------------------------
    def init_if_fresh(self):
        if self.fresh:
            self.nvm[0:HEADER_SIZE] = self._header_bytes()
            self.fresh = False

    def clear(self):
        """Forget all records and resets. next_seq keeps counting so the Pi
        never sees a sequence number twice."""
        if self.error:
            raise StoreError(self.error)
        self.count = self.overwritten = self.resets_total = 0
        buf = bytearray(self.size)
        buf[0:HEADER_SIZE] = self._header_bytes()
        self.nvm[0:self.size] = buf

    def wipe(self, next_seq=0):
        """Replace unreadable or old-layout NVM with an empty store. Pass the
        old next_seq when it is known so numbering does not restart."""
        self.error = None
        self.next_seq = next_seq
        self.clear()


def old_next_seq(nvm=None):
    """Best-effort next_seq from an older layout (v1 kept it at bytes 6..9)."""
    nvm = microcontroller.nvm if nvm is None else nvm
    h = bytes(nvm[0:12])
    if h[0:2] == MAGIC and h[2] == 1:
        return _u(h, 6, 4)
    return 0


def lux(als):
    return als * LUX_PER_COUNT


def uvi(uvs):
    return uvs / UVS_PER_UVI
