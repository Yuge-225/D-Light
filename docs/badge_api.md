# Badge → Sunflower sync API (v1)

This is the only contract between the **badge** (ESP32) and the **sunflower** (Pi).
As long as both sides follow it, the two parts can be built and tested separately.

## Where

The Pi runs a small HTTP server (started by `python -m sunflower.app`):

```
http://<pi-hostname-or-ip>:8765
```

| Method | Path          | Purpose                                   |
|--------|---------------|-------------------------------------------|
| GET    | `/api/health` | Check the Pi is reachable → `{"ok": true}` |
| POST   | `/api/sync`   | Upload logged samples                      |

## POST /api/sync

`Content-Type: application/json`

```json
{
  "badge_id": "badge-1",
  "badge_now": 43210,
  "samples": [
    {"t": 600,  "lux": 812.5,  "uvi": 0.4},
    {"t": 660,  "lux": 15230.0, "uvi": 2.1}
  ]
}
```

| Field       | Type   | Meaning |
|-------------|--------|---------|
| `badge_id`  | string | Any name for the badge. |
| `badge_now` | number | **Optional.** The badge's own clock at the moment of sending, in seconds. If present, every `t` is read on the same clock (for example `millis()/1000`) and the Pi converts it to real time. This means the badge does **not** need NTP. If absent, `t` must be a Unix epoch time in seconds (UTC). |
| `samples`   | array  | One entry per reading, about every 60 s. |
| `t`         | number | Time of the reading (see `badge_now`). |
| `lux`       | number | Visible light in lux (LTR390 ALS, or APDS9960 converted to lux). |
| `uvi`       | number | UV index (LTR390: `uvs / 2300 * wfac` at gain 18, 20-bit resolution; 0 indoors). |

Rules:

* The badge may sync **several times a day**. The Pi stores samples per day and
  ignores duplicates (same timestamp), so re-sending is safe. After a `200`
  response the badge may delete what it sent.
* Up to ~1000 samples per request is fine (a full 16 h day at 1/min is ~960).
* Readings are taken outdoors and indoors alike; the Pi decides what counts as "sun".
* Mount the UV sensor behind an opening or UV-transparent window: most plastics block UV.

### Response

`200 OK`

```json
{"ok": true, "received": 2, "added": 2, "day": "2026-11-20", "day_total": 431}
```

`400` with `{"ok": false, "error": "..."}` if the JSON is malformed.

## Testing without the Pi

Run the sunflower in simulation on any laptop:

```bash
python -m sunflower.app --sim
```

then point the badge at `http://<laptop-ip>:8765`. To test the Pi side without a badge:

```bash
python tools/fake_badge.py --day sunny
```
