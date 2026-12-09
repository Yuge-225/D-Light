"""All tunable numbers in one place. Calibrate these on the real flower."""

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"

# --- Location (New York City) for the Open-Meteo forecast ---------------------
LATITUDE = 40.71
LONGITUDE = -74.01

# --- Badge sync server --------------------------------------------------------
SYNC_HOST = "0.0.0.0"
SYNC_PORT = 8765

# --- Servos (Adafruit Servo pHAT / PCA9685) -----------------------------------
SERVO_CHANNELS = 16
PAN_CHANNEL = 0
TILT_CHANNEL = 1
SERVO_PULSE_RANGE = (500, 2500)  # µs, typical for SG90 / MG90S
# Run tools/calibrate_servos.py and fill these in:
PAN_CENTER_DEG = 90      # servo angle when the head faces straight ahead
PAN_LIMIT_DEG = 60       # max turn left/right from center
PAN_INVERT = False       # flip if "left" turns the head right
TILT_DOWN_DEG = 40       # servo angle for a fully drooped head
TILT_UP_DEG = 140        # servo angle for a fully lifted head
SERVO_UPDATE_HZ = 50     # interpolation rate during a move

# --- Leaves: two arm servos on the same pHAT (left = ch 2, right = ch 3) ---------
# Raw servo angles for down (sad) / rest / up (happy), one set per leaf: the two are
# mounted as mirror images. Find them with tools/calibrate_leaves.py.
LEAF_LEFT_CHANNEL = 2
LEAF_RIGHT_CHANNEL = 3
LEAF_LEFT_DEG = (64, 94, 128)    # down, rest, up (calibrated 2026-12-02)
LEAF_RIGHT_DEG = (78, 58, 22)    # down, rest, up (mirrored; calibrated 2026-12-02)
LEAF_RELEASE = True              # stop pulses when the leaves are still (no buzzing)

# --- Proximity tracking (3x VCNL4040 behind a TCA9548A / Qwiic mux) -----------
# SparkFun Qwiic Mux default 0x70 (servo code turns off the PCA9685's 0x70 all-call).
MUX_ADDRESS = 0x70
PROX_MUX_CHANNELS = (3, 6, 7)  # left, center, right (rewired 2026-11-21, checked with an I2C scan)
PROX_SENSOR_ANGLES = (-PAN_LIMIT_DEG, 0, PAN_LIMIT_DEG)  # where each sensor points
PROX_PRESENT_THRESHOLD = 15    # counts above baseline (with make_sensitive: 200 mA, 8T); tested 2026-11-18
PROX_LOST_AFTER_S = 4.0        # return to center after no one is seen this long
TRACK_SMOOTHING = 0.15         # 0..1, larger = follows faster but jittery
TRACK_DEADBAND_DEG = 3.0
TRACK_MAX_SPEED_DEG_S = 90.0

# --- OLED face ----------------------------------------------------------------
OLED_WIDTH = 128
OLED_HEIGHT = 32
OLED_ADDRESS = 0x3C
# On a mux channel, not Main: its pull-up resistors on the main bus made the VCNL4040 reads fail.
OLED_MUX_CHANNEL = 1   # None = on the main bus

# --- Knob (scrubs through the week) -------------------------------------------
KNOB_TYPE = "seesaw"   # "seesaw" (Adafruit I2C encoder, 0x36) or "twist" (SparkFun Qwiic Twist)
KNOB_ADDRESS = 0x36
KNOB_MUX_CHANNEL = 5   # knob is plugged into mux channel 5; None = on the main bus

# --- Voice --------------------------------------------------------------------
TTS_ENGINE = "piper"   # "piper" (natural) or "espeak" (robotic fallback)
PIPER_MODEL = Path.home() / "piper-voices" / "en_US-hfc_female-medium.onnx"
TTS_COMMAND = ["espeak-ng", "-s", "150", "-v", "en-us+f3"]   # fallback
SPEAKER_VOLUME = 0.99  # 0..1, set on start

# --- Daily routine (24 h clock, local time) -----------------------------------
MORNING_START_H = 6
MORNING_END_H = 12
NIGHT_START_H = 20

# --- Sunlight model -----------------------------------------------------------
# Light (for mood / body clock)
BRIGHT_LUX = 1000            # outdoor daylight, even on a cloudy day: from here a minute starts to count
SUN_FULL_LUX = 10000         # a minute counts in full from here (sunny daylight); in between, in
                             # proportion (1,000 lux = 0.1 min, 5,000 = 0.5): sun minutes follow
                             # how strong the light was, not only how long
BRIGHT_TARGET_MIN = 30       # minutes of bright light that count as "enough"
# UV → vitamin D (rough estimate only, NOT a medical measurement)
UVI_TO_W_M2 = 0.025          # 1 UV index = 25 mW/m² erythemally weighted
MED_J_M2 = 250               # minimal erythema dose, skin type II-III
FULL_BODY_MED_IU = 10000     # vitamin D from 1 MED on the whole body (conservative)
EXPOSED_SKIN_FRACTION = 0.10 # face + hands in winter clothing
VITD_TARGET_IU = 600         # daily intake recommendation for adults
SUNBURN_WARN_SED = 2.0       # standard erythema doses → remind about sunscreen
# How "enough sun" is scored: light matters most because winter UV is weak.
LIGHT_WEIGHT = 0.7
VITD_WEIGHT = 0.3
HAPPY_SCORE = 0.7
DROOP_SCORE = 0.35
SAMPLE_GAP_CAP_S = 300       # don't integrate across gaps longer than this

# --- Weekly check -------------------------------------------------------------
WEEK_DAYS = 7
LOW_DAYS_FOR_DOCTOR = 5      # "droopy" (too little sun) on this many of the last 7 days

# --- Knob: scrub through the week ---------------------------------------------
REVIEW_DAYS = 7              # today + 6 days back
REVIEW_IDLE_S = 10           # back to today after this long without touching the knob

# --- Morning promise: minutes of bright light the user plans to collect today ----
PROMISE_STEP_MIN = 5         # one knob click
PROMISE_MIN_MIN, PROMISE_MAX_MIN = 5, 180
PROMISE_IDLE_S = 30          # no knob touch for this long: the shown value counts as the promise
BADGE_PORT_GLOB = "/dev/ttyACM*"   # the docked badge's USB serial port (taken off = "have a sunny day")

# --- pocket sun: a phone flashlight shone at the flower (sunflower/pocket_sun.py) ------
POCKET_SUN = True            # the flower turns to a flashlight, says it is not the real sun
POCKET_SUN_RATIO = 2.5       # this many times a sensor's room level = a flashlight (test: 13-18x)
POCKET_SUN_ROOM_S = 20.0     # how fast each sensor's room level follows the room (no light on)
POCKET_SUN_EVERY_S = 0.25    # light readings (3 I2C reads) this often
LUX_PER_COUNT = 0.1           # VCNL4040 ambient light at ALS_80MS: about 0.1 lux per count (datasheet)
LIGHT_FACE_S = 5.0            # a flashlight on: this long a face (squint, then happy) ...
LIGHT_METER_S = 5.0           # ... then this long the light meter, round and round
LIGHT_TURN_DEG_S = 22.0       # the light moved: turn to it this fast at most (humming), gently
POCKET_SUN_TALK_S = 20.0     # at most one remark this often
DOCK_PAN_DEG = 0             # where the badge's dock is, for the head while it eats (- = left)

# --- dancing with jarvis's rhythm game (sunflower/dance.py) -----------------------------
RHYTHM_PORT = 8767           # UDP; jarvis sends start / hit / end
RHYTHM_NOD = 0.03            # lift dip on each beat (0..1 of the tilt range): small, the flower is top-heavy
RHYTHM_SWAY_DEG = 4          # pan sway, one side per beat
RHYTHM_LEAF = 0.12           # leaf lift on the beat
RHYTHM_END_GRACE_S = 8       # no "end" from jarvis this long after the song: stop dancing anyway
RHYTHM_SOUNDS = True         # ding on perfect, tick on good, arpeggio every 10 combo

# --- idle life: small gestures now and then ---------------------------------------------
IDLE_GESTURE_S = (18, 40)    # seconds between gestures (random in this range)

# --- OLED face animation (sunflower/hw/face_anim.py) ------------------------------------
FACE_ANIMATE = True          # False = the old still faces
FACE_FPS = 5                 # at most this many OLED writes a second (it shares the I2C bus)
FACE_LOOK_SIGN = 1           # -1 if the eyes look away from the person instead of toward them

# --- OLED info card in idle: today's minutes vs the promise -----------------------
OLED_CARD_EVERY_S = 20       # how often (0 = never)
OLED_CARD_S = 4              # how long, then back to the face

# --- Replay today ------------------------------------------------------------------
REPLAY_SECONDS = 16          # the whole day, played back in this long
