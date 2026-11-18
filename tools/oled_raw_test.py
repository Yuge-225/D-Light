"""Lowest-level OLED check: raw SSD1306/SH1106 commands, no drawing library.

"Entire display ON" (0xA5) lights every pixel no matter what is in memory,
so if the panel works at all it must turn fully white during this test.
"""

import sys
import time

import board

ADDR = 0x3C
i2c = board.I2C()
while not i2c.try_lock():
    pass


def cmd(*bytes_):
    for b in bytes_:
        i2c.writeto(ADDR, bytes([0x00, b]))   # 0x00 = command stream


try:
    cmd(0xAE)              # display off
    cmd(0xD5, 0x80)        # clock
    cmd(0xA8, 0x1F)        # multiplex 32 rows
    cmd(0xD3, 0x00)        # offset
    cmd(0x40)              # start line
    cmd(0x8D, 0x14)        # charge pump ON (needed when there is no external 7-12 V)
    cmd(0xDA, 0x02)        # COM pins for 128x32
    cmd(0x81, 0xFF)        # contrast max
    cmd(0xD9, 0xF1)        # pre-charge
    cmd(0xDB, 0x40)        # VCOMH
    cmd(0xA5)              # ENTIRE DISPLAY ON (ignore RAM)
    cmd(0xAF)              # display on
    secs = int(sys.argv[1]) if len(sys.argv) > 1 else 15
    for i in range(secs, 0, -1):
        print("RAW TEST: every pixel should be ON now:", i, flush=True)
        time.sleep(1)
    cmd(0xA4)              # back to showing RAM
    cmd(0xAE)              # display off
    print("done")
finally:
    i2c.unlock()
