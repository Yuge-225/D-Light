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
  the 5 s (a debt line from a dock is skipped) and plays a short chime (`DLIGHT_BEEP=0`
  turns it off). Found when the flower's own voice was recorded instead of the person.
- `sunflower_data.py`: skips a broken line (a power cut left zero bytes at the end of a
  day file, and the page would have failed on it).
- `talk.py`: records 7 s instead of 5 (the mic sits inside the base; time to lean in).
  Tried raising quiet recordings before sending: Gemini then misheard 3 of 3 times
  while the quiet original was right 3 of 3, so recordings are sent as they are.
