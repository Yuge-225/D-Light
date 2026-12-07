# Where this folder comes from

Copied from the badge team's branch:
<https://github.com/certaindragon3/Interactive-Lab-Hub/tree/claude/sun-12-demo-mode/Final%20Project/D-Light/badge>
(commit `e7c8cbc`, 2026-12-01).

Edit it there and copy it again, so the two stay the same. The only things
added on this side live outside this folder: the boot services in `deploy/`
run `dock/badge_dock.py --loop --demo` and `dock/demo/flower_demo.py`.

## Changed on this side (2026-12-01), to send back to the badge team

- `firmware/code.py`: `GOAL` command and a "today/goal" status screen (own slot in sleep
  memory at byte 64; the existing layout is unchanged). Test: `firmware/sim/test_firmware.py`
  (`test_goal_from_the_sunflower_shows_today_against_the_promise`).
- `dock/badge_dock.py`: sends `GOAL` after each dock and when the promise changes while docked;
  adds `battery_percent` / `battery_v` to the upload. Older firmware answers `ERR unknown
  command` and is left alone.
- `firmware/dlight_pet.py` (new) + `firmware/code.py`: the status screen (short press) is now an
  animated pixel sunflower that grows toward today's promise (droops below 35 %, sways and blinks,
  a sun when the last record is bright, hops and sparkles when the promise is kept). Another short
  press while it is lit flips to the old numbers page and keeps it lit 8 s more. Long presses
  (demo days) are unchanged. `sim/fake_badge.py` fakes `Bitmap` / `Palette` / `TileGrid`;
  test: `test_the_sunflower_moves_and_a_press_flips_to_the_numbers`.
- Installed on the badge 2026-12-01 (from the Pi, after a serial reset made the drive writable).
  The badge had the Nov 30 `dlight_demo.py` (no joy); the current one is on it now.
- Synced back 2026-12-07 from the team repo (`certaindragon3/Interactive-Lab-Hub`, branch
  `Fall2026`, `Final Project/D-Light/badge`, commit ea112c1): `firmware/sim/test_firmware.py`
  (the watch prints `LUX` three times, then `UV`; new test
  `test_watch_prints_lux_three_times_then_uv`), and the matching comments in
  `firmware/code.py` and `firmware/dlight_demo.py`. No behaviour change.
