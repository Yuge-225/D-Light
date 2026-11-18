"""Compare the three VCNL4040s: settings, raw registers, light and proximity."""
import sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from sunflower import config as C
import board, adafruit_tca9548a, adafruit_vcnl4040

mux = adafruit_tca9548a.TCA9548A(board.I2C(), address=C.MUX_ADDRESS)
sens = {ch: adafruit_vcnl4040.VCNL4040(mux[ch]) for ch in C.PROX_MUX_CHANNELS}
for ch, s in sens.items():
    print(f"ch{ch}: led_current={s.led_current} duty={s.led_duty_cycle} "
          f"integ={s.proximity_integration_time} "
          f"prox_shutdown={s.proximity_shutdown} light={s.lux:.1f} lux prox={s.proximity}")
secs = float(sys.argv[1]) if len(sys.argv) > 1 else 0
end = time.monotonic() + secs
while time.monotonic() < end:
    print("  ".join(f"ch{ch}: prox {s.proximity:5d} lux {s.lux:7.1f}" for ch, s in sens.items()), flush=True)
    time.sleep(0.3)
