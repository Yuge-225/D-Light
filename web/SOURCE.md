# Source

Copied from the teammates' repository, unchanged:
https://github.com/ht534-ui/Interactive-Lab-Hub/tree/Fall2026/Final%20Project/D-Light/web
(commit e2cdf76, December 1, 2026).

On the Pi it runs at boot as `deploy/dlight-web.service` (http://<pi-address>:8000).
Fix bugs upstream first, then copy again.

## Changed here

- `talk.py`: the flower answers any question, not only about sunlight (3 sentences, under
  60 words), and gets live New York weather from Open-Meteo (free, no key; now, today,
  tomorrow, the next hours, cached 10 minutes) to answer weather questions. `DLIGHT_LAT` /
  `DLIGHT_LON` change the place.
- `talk.py` + `flower_plus.py`: Google Gemini as a second service (Groq login failed for us).
  One call sends the recording and gets back what was heard and the answer. Chosen
  automatically when `~/dlight_badge/gemini_key.txt` exists (or `DLIGHT_AI=gemini|groq`);
  model `DLIGHT_GEMINI_MODEL`, default `gemini-3.5-flash-lite` (2.5-flash is closed to new keys), then `DLIGHT_GEMINI_FALLBACK` (`gemini-flash-lite-latest`) on 404/429/5xx. Key: `deploy/set_gemini_key.sh`.
- `flower_plus.py` + `talk.py`: before listening the flower stops talking, stays quiet for
  the recording (a line from a dock is skipped) and plays a short chime (`DLIGHT_BEEP=0`
  turns it off). Found when the flower's own voice was recorded instead of the person.
- `sunflower_data.py`: skips a broken line (a power cut left zero bytes at the end of a
  day file, and the page would have failed on it).
- `talk.py`: records 7 s instead of 5 (the mic sits inside the base; time to lean in).
  Tried raising quiet recordings before sending: Gemini then misheard 3 of 3 times
  while the quiet original was right 3 of 3, so recordings are sent as they are.
- **The day as the whiteboard draws it** (`app.py`, `store.py`, `pet.py`, `talk.py`,
  `flower_plus.py`, `static/index.html`):
  - One goal, set only on the page ("Daily goal", `POST /api/goal`). It applies from the
    day it is set on; earlier days keep theirs. The flower and the badge read it; the
    morning knob promise is gone.
  - "New day" button (`POST /api/newday`): today's sample file moves to
    `<data>/reset_backups/`, today's chats, morning plan and summary are forgotten, the
    flower forgets its greeting and wakes up again, and the bridge zeroes the badge's
    count for today (`day_start_min` in `/api/state`). Past days and the goal stay.
  - Taking the badge off the dock starts the day: sunshine hours, UV and best time
    (Open-Meteo), one activity Gemini picks for the weather, and the goal. Later undocks
    the same day get a short line. Without a key or network, rules say it instead.
  - Docking: the flower eats, then says one Gemini summary (minutes against the goal, a
    suggestion; when short, foods with vitamin D and "ask a doctor"; a summary naming an
    amount is thrown away for the rules version). Both speeches show on the page
    (`POST /api/flower/event`), typed out, with chips.
  - Live light: `badge_dock.py` posts the docked badge's `LUX` lines to `/api/live` (two
    minutes kept in memory); the page draws the last 60 s on a log scale with the peak
    marked, and the LCD flower leans to a sun that grows with the light.
