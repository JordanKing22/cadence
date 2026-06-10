"""Gap-fill scheduler: open atoms → free calendar gaps, energy-matched.

Produces `add_block` ACTIONS (not blocks) so the trust ladder decides whether
they auto-apply or wait in the approval queue.
"""
from __future__ import annotations

from datetime import datetime, time as dtime, timedelta
from typing import Any


def free_gaps(blocks: list[dict[str, Any]], day_start: str, day_end: str,
              now: datetime) -> list[tuple[datetime, datetime]]:
    start = max(now, now.replace(hour=int(day_start[:2]), minute=int(day_start[3:5]),
                                 second=0, microsecond=0))
    end = now.replace(hour=int(day_end[:2]), minute=int(day_end[3:5]),
                      second=0, microsecond=0)
    busy = sorted(
        (datetime.fromisoformat(b["start"]).astimezone(),
         datetime.fromisoformat(b["end"]).astimezone())
        for b in blocks
    )
    gaps, cursor = [], start
    for b_start, b_end in busy:
        if b_start > cursor:
            gaps.append((cursor, min(b_start, end)))
        cursor = max(cursor, b_end)
        if cursor >= end:
            break
    if cursor < end:
        gaps.append((cursor, end))
    return [(a, b) for a, b in gaps if (b - a) >= timedelta(minutes=15)]


def plan(store, energy, cfg, now: datetime | None = None) -> list[dict[str, Any]]:
    """Return add_block actions for as many open atoms as fit today."""
    now = now or datetime.now().astimezone()
    blocks = store.blocks_between(now.replace(hour=0, minute=0).isoformat(),
                                  now.replace(hour=23, minute=59).isoformat())
    gaps = free_gaps(blocks, cfg.get("calendar.day_start", "08:00"),
                     cfg.get("calendar.day_end", "22:00"), now)
    order = {"deep": 0, "shallow": 1, "autopilot": 2}
    atoms = sorted(store.open_atoms(), key=lambda a: order.get(a["energy"], 1))

    actions: list[dict[str, Any]] = []
    for atom in atoms:
        need = timedelta(minutes=int(atom["minutes"] or 25))
        for i, (g_start, g_end) in enumerate(gaps):
            if g_end - g_start < need or not energy.fits(g_start.hour, atom["energy"]):
                continue
            actions.append({
                "op": "add_block",
                "block": {
                    "title": atom["title"], "start": g_start.isoformat(),
                    "end": (g_start + need).isoformat(), "kind": "task",
                    "energy": atom["energy"], "source": "agent",
                    "first_motion": atom.get("first_motion"),
                },
                "task_id": atom["id"],
            })
            gaps[i] = (g_start + need, g_end)
            break
    return actions
