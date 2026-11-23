"""All dimensions in millimetres. Change a number here, re-run build.py, re-print.

Measured by the team (2026-11-18) unless marked "spec".
"""

# --- The one number that adapts every part to our printer (X1C) ------------
# Print tests/coupon first, find the smallest clearance that slides in without
# wobble, and put it here.
FIT = 0.3            # sliding fit: parts that must go in and out by hand
PRESS = 0.1          # press fit: parts that should stay put once pushed in

# --- Overall flower ---------------------------------------------------------
FLOWER_HEIGHT = 350

# --- Hardware ---------------------------------------------------------------
PI_CASE = (85, 58, 43)        # Pi 5 in black case + Servo pHAT, to top of servo pins
SPEAKER = (84, 43, 33)        # USB speaker, pill shape
MUX_BOARD = (55, 35, 1.6)     # SparkFun Qwiic mux
OLED_BOARD = (45, 13, 1.6)    # SparkFun Qwiic OLED 0.91"
VCNL_BOARD = (25.4, 25.4, 1.6)  # spec: SparkFun 1" x 1"
ENCODER_BOARD = (25.4, 25.4, 1.6)  # spec: Adafruit 4991
PCB_T = 1.6                   # spec: standard board thickness

# MG90S servo (spec; check with the servo pocket test print)
SERVO_BODY = (22.8, 12.2)     # footprint without the mounting tabs
SERVO_TAB_SPAN = 32.5         # tip to tip across the mounting tabs
SERVO_TAB_Z = 16.0            # base of servo to underside of tabs
SERVO_TAB_T = 2.5             # tab thickness
SERVO_HEIGHT = 28.5           # base to top of gear housing (without shaft)
SERVO_SHAFT_OFFSET = 5.9      # shaft centre from the nearer short end of the body
