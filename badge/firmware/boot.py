# D-Light badge: turn the TFT backlight off as early as possible.
# Every wake from real deep sleep (battery, no USB) reboots CircuitPython, and
# board start-up switches the backlight on. boot.py runs before code.py loads
# its modules, so the screen flash on each wake is shorter than if code.py
# did this alone. Nothing else belongs here.
import board

try:
    board.DISPLAY.brightness = 0
except Exception:
    pass
