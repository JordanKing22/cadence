"""Desk haptics: DRV2605L + LRA on the Pi's I2C bus."""
from __future__ import annotations

import logging
import time

from ..grammar import Signal

log = logging.getLogger("cadence.desk")


class DeskHaptics:
    def __init__(self, cfg) -> None:
        self.sim = cfg.sim
        self._drv = None
        if not self.sim:
            try:
                import board  # adafruit-blinka
                import busio
                import adafruit_drv2605

                i2c = busio.I2C(board.SCL, board.SDA)
                self._drv = adafruit_drv2605.DRV2605(i2c)
                self._drv.use_LRM()  # LRA motor mode
            except Exception:  # noqa: BLE001
                log.warning("DRV2605L not found on I2C; desk haptics in sim mode")
                self.sim = True

    def play(self, sig: Signal) -> None:
        if self.sim or self._drv is None:
            print(f"  [DESK ] ⟪{sig.name}⟫ {_render(sig.desk)}")
            return
        import adafruit_drv2605

        for step in sig.desk:
            if isinstance(step, tuple):
                time.sleep(step[1] / 1000)
                continue
            self._drv.sequence[0] = adafruit_drv2605.Effect(step)
            self._drv.play()
            time.sleep(0.18)
        self._drv.stop()


def _render(seq) -> str:
    return " ".join(f"·{s[1]}ms" if isinstance(s, tuple) else f"fx{s}" for s in seq)
