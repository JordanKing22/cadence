"""Engines: metronome (clock), transitions (priority 1), time texture (3), memory (2)."""
from __future__ import annotations

from datetime import datetime, time as dtime


def quiet_now(cfg, now: datetime | None = None) -> bool:
    """True inside configured quiet hours (only DRIFT may break them)."""
    window = cfg.get("quiet_hours") or []
    if len(window) != 2:
        return False
    now_t = (now or datetime.now()).time()
    start = dtime.fromisoformat(window[0])
    end = dtime.fromisoformat(window[1])
    if start <= end:
        return start <= now_t < end
    return now_t >= start or now_t < end  # crosses midnight
