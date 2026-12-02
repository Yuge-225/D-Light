# Badge record layout (NVM layout version 2)

How the logging firmware stores samples on the badge. The meaning of a record (sequence number, lux, raw UVS) is set in [`../data-format.md`](../data-format.md) section 4; this file fixes the bytes. The code that reads and writes them is [`dlight_log.py`](dlight_log.py); keep the two in step and bump `VERSION` for any change.

## Where the records live

`microcontroller.nvm`, the board's non-volatile memory. Measured on the ESP32-S3 Reverse TFT Feather with CircuitPython 10.3.2 on November 16, 2026: `len(microcontroller.nvm)` is **8192 bytes**. It survives Reset, deep sleep, unplugging and a flat battery. It is not a file on the `CIRCUITPY` drive, and it is separate from `alarm.sleep_memory` (4096 bytes, lost on Reset or power loss), which the firmware uses only for its wake-up schedule.

| Region | Bytes | Offset |
| --- | --- | --- |
| Header | 24 | 0 |
| Reset list (16 × u32) | 64 | 24 |
| Records (1620 × 5) | 8100 | 88 |
| Unused | 4 | 8188 |

**Capacity: 1620 records, 27.0 hours at one per minute.** That covers a full waking day (about 960) and the 24 h minimum in `data-format.md`.

All multi-byte numbers are little-endian, unsigned.

## Header (24 bytes)

| Offset | Size | Field | Value / meaning |
| --- | --- | --- | --- |
| 0 | 2 | magic | ASCII `DL` |
| 2 | 1 | version | `2` |
| 3 | 1 | record_size | `5` |
| 4 | 2 | capacity | `1620` (number of record slots) |
| 6 | 2 | count | Records stored, 0 … capacity |
| 8 | 4 | next_seq | Sequence number the next sample will get |
| 12 | 1 | als_gain | `1` |
| 13 | 1 | uvs_gain | `18` |
| 14 | 1 | resolution_bits | `18` (both modes) |
| 15 | 1 | interval_s | `60` |
| 16 | 4 | overwritten | Records overwritten because memory was full, since the last clear |
| 20 | 2 | resets_total | Non-timed boots recorded since the last clear (the list below keeps the last 16) |
| 22 | 2 | reserved | `0` |

All-zero NVM means a badge that has never logged; the firmware writes a fresh header. Any other content with the wrong magic, version, record size or capacity is left untouched: the firmware stops storing and reports the error, and only the `WIPE YES` check command replaces it.

## Records (5 bytes each, a ring)

The sequence number is **not stored in the record**. It is implied by position: the record for sequence number `s` lives at

```
offset(s) = 88 + (s mod 1620) × 5
```

The stored records are `first_seq … next_seq − 1`, where `first_seq = next_seq − count`. When memory is full, the next sample overwrites the oldest slot, `next_seq` keeps counting and `overwritten` goes up by one (Jason's decision of November 16, 2026, in `data-format.md` 4.5). The Pi sees this as `first_seq` being higher than the previous docking's `last_seq + 1`.

Each record is one 40-bit little-endian integer `v`:

| Bits | Field | Meaning |
| --- | --- | --- |
| 0–17 | als_raw | LTR390 light count, gain 1, 18-bit (100 ms) |
| 18–35 | uvs_raw | LTR390 UV count, gain 18, 18-bit (100 ms) |
| 36–39 | flags | bit 0 (`1`): ALS saturated; bit 1 (`2`): UVS saturated; bit 2 (`4`): sensor did not answer, both values stored as 0; bit 3 (`8`): battery below 3.50 V |

```python
v = int.from_bytes(rec, "little")
als_raw, uvs_raw, flags = v & 0x3FFFF, (v >> 18) & 0x3FFFF, v >> 36
```

### Converting to lux and UV index

```
lux = 0.6 × als_raw / als_gain           = 0.6 × als_raw        (0 – 157,285.8 lux)
uvi = uvs_raw / uvs_counts_per_uvi
uvs_counts_per_uvi = 2300 × (uvs_gain / 18) × 2^(resolution_bits − 20) = 575
```

The lux formula is the Adafruit driver's at integration factor 1 (18-bit). A saturated ALS count (262,143) is stored with flag bit 0, so "at least 157,286 lux" can be told apart from a real reading. Lux is stored as the raw count rather than in lux units: it is exact, and `data-format.md` asks for at most 1 lux of error below 50 lux, which the 0.6-lux step meets.

### Why these sensor settings

- **Light: gain 1, 18-bit.** The highest range without saturating in direct sun (157,286 lux), at a 0.6-lux step.
- **UV: gain 18, 18-bit.** Gain 18 is the most sensitive setting. A winter UV index of 1–2 then reads 575–1,150 counts, a step of 0.002 UVI, and the 18-bit range only saturates above UVI 455. 20-bit would be four times finer but takes 400 ms per conversion instead of 100 ms, which keeps the badge awake longer every minute for resolution nobody needs.
- **Fresh readings.** After every mode or gain change the firmware reads once, discards it, waits 0.25 s (more than two 100 ms conversions) and reads again (`data-format.md` 4.3; the stale 0 was measured on November 16, 2026).

## Reset list (16 × u32 at offset 24)

The sequence number of the first sample after each **non-timed boot**: power-on, the Reset button, a brown-out or a watchdog reset. Timed wakes from deep sleep and code reloads do not count. Entry `k` (0, 1, 2 … counting from the last clear) is written to slot `k mod 16`, so the list holds the last 16. A reader should keep only the entries with `first_seq ≤ seq < next_seq`; older ones point at records that were overwritten. `dlight_log.Store.resets()` does that. The entry is written in the same NVM write as its sample.

## Writes and flash wear

CircuitPython 10 on the ESP32-S3 keeps `microcontroller.nvm` as one 8 KB blob in the ESP-IDF NVS partition. Every assignment to it, however small, reads the blob, erases it and writes all 8 KB back ([`ports/espressif/common-hal/nvm/ByteArray.c`](https://github.com/adafruit/circuitpython/blob/main/ports/espressif/common-hal/nvm/ByteArray.c)). Measured on this board: about 29 ms per write.

What the firmware does about it:

- **Exactly one NVM write per sample.** The record, header and reset-list entry change in RAM and go out in one assignment. Two small writes would double the wear and leave a moment where header and records disagree.
- **Nothing is written while the badge only shows its status screen** or answers `STATUS`/`DUMP`.
- **No writes below 3.35 V on battery.** The write erases the old blob before writing the new one, so a brown-out in those 29 ms could lose every record. Below 3.35 V the firmware skips the sample and retries in 5 minutes.

Rough wear estimate (not measured): NVS spreads writes over its 4 KB flash pages, and an 8 KB blob plus its bookkeeping touches about three pages per write. At 960 writes a day and the usual 100,000 erase cycles per page, the NVS partition should last on the order of months of daily wear, far past the end of the course. If the badge is to live longer, the next step is to batch samples in `alarm.sleep_memory` and write to NVM every 10 minutes, at the cost of losing up to 9 samples on a Reset.

## Reading the records (temporary check commands)

Until the docking protocol (SUN-6) exists, [`check_console.py`](check_console.py) answers text commands on the USB serial port whenever a terminal has the port open:

| Command | Reply |
| --- | --- |
| `STATUS` | One `OK …` line: count, next_seq, overwritten, resets, last reading, battery |
| `DUMP` | A `BEGIN …` line with the header facts and battery, a CSV header, one `seq,als_raw,uvs_raw,flags,lux,uvi` line per record oldest first, then `END count=N` |
| `CLEAR YES` | Empties records and the reset list; `next_seq` keeps counting so a sequence number never repeats |
| `WIPE YES` | Only when the NVM holds an older layout or unknown data; keeps the old `next_seq` if it can read it |

Example, copied from the board on November 16, 2026 (one record, right after a `WIPE YES` that kept the old numbering):

```
BEGIN v=2 count=1 first_seq=58 next_seq=59 capacity=1620 overwritten=0 interval_s=60 als_gain=1 uvs_gain=18 res_bits=18 uvs_per_uvi=575.0 battery_percent=91.8 battery_v=4.132 resets=- resets_total=0
seq,als_raw,uvs_raw,flags,lux,uvi
58,897,0,0,538.2,0.000
END count=1
```

## Version history

- **v1** (November 16, 2026, only on the bench): 16-byte header, 7-byte records with a 16-bit sequence check, 1168 records (19.5 h), stopped when full. Replaced the same day once `data-format.md` fixed 24 h, overwrite-oldest and the reset list.
- **v2**: this file.
