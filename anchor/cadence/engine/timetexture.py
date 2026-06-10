"""Time texture — priority 3. Elapsed time, made felt, never read.

Per block: QUARTER tick at 25/50/75 %, and an LED arc refresh every minute.
('Time noise' — the generative soundscape that thins as the block empties —
is a Phase 2 item; the hook is `_arc`, which already knows the fraction.)
"""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from . import quiet_now


class TimeTexture:
    def __init__(self, bus, metro, cfg) -> None:
        self.bus, self.metro, self.cfg = bus, metro, cfg

    def arm_block(self, block: dict[str, Any]) -> None:
        start = datetime.fromisoformat(block["start"]).astimezone()
        end = datetime.fromisoformat(block["end"]).astimezone()
        span = (end - start).total_seconds()
        if span <= 0:
            return
        for q in (0.25, 0.50, 0.75):
            self.metro.at(start + timedelta(seconds=span * q), self._quarter, block,
                          job_id=f"{block['id']}-q{int(q * 100)}")
        minutes = max(1, int(span // 60))
        for m in range(0, minutes + 1):
            t = start + timedelta(minutes=m)
            self.metro.at(t, self._arc, block, min(1.0, (m * 60) / span),
                          job_id=f"{block['id']}-arc{m}")

    def _quarter(self, block: dict[str, Any]) -> None:
        if quiet_now(self.cfg):
            return
        self.bus.publish("signal/fire", {"name": "QUARTER", "block": block["id"]})

    def _arc(self, _block: dict[str, Any], fraction: float) -> None:
        self.bus.publish("led", {"directive": "arc", "fraction": fraction})
