"""LED ring: peripheral-vision state only — never required reading.

Directives:
    arc       fill `fraction` (0..1) of the ring in dim teal (block progress)
    amber     whole ring low amber (BRINK)
    flash     two white pulses (CUT)
    agent     single pixel violet breathing (a proposal is waiting)
    clear     off

Pi 5 note: classic PWM rpi_ws281x is unreliable on the RP1 chip — drive the
ring over SPI (MOSI = GPIO10) instead. The driver below uses raw spidev
encoding; in sim it prints a one-line bar.
"""
from __future__ import annotations

import logging

log = logging.getLogger("cadence.led")

COLORS = {"teal": (0, 60, 50), "amber": (80, 40, 0), "white": (90, 90, 90),
          "violet": (50, 0, 70), "off": (0, 0, 0)}


class LedRing:
    def __init__(self, cfg) -> None:
        self.n = int(cfg.get("desk.led_count", 12))
        self.sim = cfg.sim
        self._spi = None
        if not self.sim:
            try:
                import spidev

                self._spi = spidev.SpiDev()
                self._spi.open(0, 0)
                self._spi.max_speed_hz = 2_400_000  # 3 SPI bits per WS2812 bit
            except Exception:  # noqa: BLE001
                log.warning("SPI unavailable; LED ring in sim mode")
                self.sim = True

    def directive(self, name: str, fraction: float = 0.0, **_kw) -> None:
        if name == "arc":
            lit = round(max(0.0, min(1.0, fraction)) * self.n)
            frame = [COLORS["teal"]] * lit + [COLORS["off"]] * (self.n - lit)
        elif name == "amber":
            frame = [COLORS["amber"]] * self.n
        elif name == "flash":
            frame = [COLORS["white"]] * self.n
        elif name == "agent":
            frame = [COLORS["violet"]] + [COLORS["off"]] * (self.n - 1)
        else:
            frame = [COLORS["off"]] * self.n

        if self.sim or self._spi is None:
            bar = "".join("●" if px != COLORS["off"] else "·" for px in frame)
            print(f"  [RING ] {name:<6} {bar}")
            return
        self._write(frame)
        if name == "flash":  # second pulse
            import time

            time.sleep(0.12)
            self._write([COLORS["off"]] * self.n)
            time.sleep(0.12)
            self._write(frame)
            time.sleep(0.12)
            self._write([COLORS["off"]] * self.n)

    # WS2812 over SPI: each color bit -> 3 SPI bits (110 = 1, 100 = 0)
    def _write(self, frame) -> None:
        bits = []
        for r, g, b in frame:
            for byte in (g, r, b):  # WS2812 is GRB
                for i in range(7, -1, -1):
                    bits.append(0b110 if (byte >> i) & 1 else 0b100)
        out, acc, nbits = bytearray(), 0, 0
        for triplet in bits:
            acc = (acc << 3) | triplet
            nbits += 3
            while nbits >= 8:
                nbits -= 8
                out.append((acc >> nbits) & 0xFF)
        if nbits:
            out.append((acc << (8 - nbits)) & 0xFF)
        self._spi.writebytes2(bytes(out) + b"\x00" * 8)  # latch
