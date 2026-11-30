# Waveshare 3.52" e-Paper (240 x 360, black/white) driver for MicroPython.
# Ported from Waveshare's Arduino driver (EPD_3in52.cpp), with BUSY fixed:
# BUSY is LOW while the panel is working and HIGH when it is idle.
#
# Image format: 240 x 360, 1 bit per pixel, row-major, MSB = leftmost pixel,
# 1 = white, 0 = black (10,800 bytes) - the same as framebuf.MONO_HLSB.

import time
from machine import Pin, SPI

WIDTH = 240
HEIGHT = 360
BUFFER_SIZE = WIDTH * HEIGHT // 8

_LUT_R20_GC = bytes([
    0x01, 0x0f, 0x0f, 0x0f, 0x01, 0x01, 0x01,
    0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
    0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
    0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
    0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
    0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
    0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
    0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
])
_LUT_R21_GC = bytes([
    0x01, 0x4f, 0x8f, 0x0f, 0x01, 0x01, 0x01,
    0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
    0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
    0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
    0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
    0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
])
_LUT_R22_GC = bytes([
    0x01, 0x0f, 0x8f, 0x0f, 0x01, 0x01, 0x01,
    0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
    0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
    0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
    0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
    0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
    0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
    0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
])
_LUT_R23_GC = bytes([
    0x01, 0x4f, 0x8f, 0x4f, 0x01, 0x01, 0x01,
    0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
    0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
    0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
    0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
    0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
    0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
    0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
])
_LUT_R24_GC = bytes([
    0x01, 0x0f, 0x8f, 0x4f, 0x01, 0x01, 0x01,
    0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
    0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
    0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
    0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
    0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
])


class EPD:
    def __init__(self, sck=12, mosi=11, cs=10, dc=9, rst=8, busy=7, spi_id=1, baudrate=2_000_000):
        self.spi = SPI(spi_id, baudrate=baudrate, polarity=0, phase=0,
                       sck=Pin(sck), mosi=Pin(mosi))
        self.cs = Pin(cs, Pin.OUT, value=1)
        self.dc = Pin(dc, Pin.OUT, value=0)
        self.rst = Pin(rst, Pin.OUT, value=1)
        self.busy = Pin(busy, Pin.IN)
        self._flag = 0

    # ---------- low level ----------
    def command(self, cmd, data=None):
        self.dc.value(0)
        self.cs.value(0)
        self.spi.write(bytes([cmd]))
        self.cs.value(1)
        if data is not None:
            self.data(data)

    def data(self, buf):
        self.dc.value(1)
        self.cs.value(0)
        self.spi.write(buf)
        self.cs.value(1)

    def wait_busy(self, timeout_ms=15000):
        print("e-Paper busy")
        start = time.ticks_ms()
        while self.busy.value() == 0:
            if time.ticks_diff(time.ticks_ms(), start) > timeout_ms:
                print("BUSY timeout: pin never went HIGH - check BUSY wire (GPIO 7)")
                break
            time.sleep_ms(10)
        print("e-Paper busy release after %d ms" % time.ticks_diff(time.ticks_ms(), start))
        time.sleep_ms(200)

    def reset(self):
        self.rst.value(1)
        time.sleep_ms(200)
        self.rst.value(0)
        time.sleep_ms(2)
        self.rst.value(1)
        time.sleep_ms(200)

    # ---------- panel commands (same sequence as the Waveshare driver) ----------
    def init(self):
        self.reset()
        self._flag = 0
        self.command(0x00, b"\xFF\x01")                  # panel setting
        self.command(0x01, b"\x03\x10\x3F\x3F\x03")      # power setting
        self.command(0x06, b"\x37\x3D\x3D")              # booster soft start
        self.command(0x60, b"\x22")                      # TCON
        self.command(0x82, b"\x07")                      # VCOM DC
        self.command(0x30, b"\x09")
        self.command(0xE3, b"\x88")                      # power saving
        self.command(0x61, b"\xF0\x01\x68")              # resolution 240 x 360
        self.command(0x50, b"\xB7")

    def lut_gc(self):
        self.command(0x20, _LUT_R20_GC[:56])             # vcom
        self.command(0x21, _LUT_R21_GC[:42])
        self.command(0x24, _LUT_R24_GC[:42])
        if self._flag == 0:
            self.command(0x22, _LUT_R22_GC[:56])
            self.command(0x23, _LUT_R23_GC[:42])
            self._flag = 1
        else:
            self.command(0x22, _LUT_R23_GC[:56])
            self.command(0x23, _LUT_R22_GC[:42])
            self._flag = 0

    def refresh(self):
        self.command(0x17, b"\xA5")
        self.wait_busy()
        time.sleep_ms(200)

    def send_image(self, buf):
        self.command(0x13, buf)

    def sleep(self):
        self.command(0x07, b"\xA5")

    # ---------- high level ----------
    def show(self, buf):
        """Wake the panel, show a 10,800-byte image, put the panel to sleep (~8 s)."""
        self.init()
        # Waveshare's start-up sequence: full white refresh, then data interval 0x17
        self.send_image(b"\xFF" * BUFFER_SIZE)
        self.lut_gc()
        self.refresh()
        self.command(0x50, b"\x17")

        self.send_image(buf)
        self.lut_gc()
        self.refresh()
        self.sleep()
