"""The morning brief: one spoken paragraph, no screen.

What it reports: today's shape, the top three atoms, what the agent did on
its own overnight (L1 transparency), and how many decisions are waiting.
"""
from __future__ import annotations

from datetime import datetime


def _n(count: int, noun: str) -> str:
    return f"{count} {noun}{'' if count == 1 else 's'}"


def compose(store, notes: list[str] | None = None) -> str:
    now = datetime.now().astimezone()
    blocks = store.blocks_between(now.isoformat(),
                                  now.replace(hour=23, minute=59).isoformat())
    meetings = [b for b in blocks if b.get("kind") == "meeting"]
    leaves = [b for b in blocks if b.get("kind") == "leave"]

    parts: list[str] = []
    if blocks:
        first = blocks[0]
        first_t = datetime.fromisoformat(first["start"]).astimezone().strftime("%-H:%M")
        parts.append(f"{_n(len(blocks), 'block')} today, {_n(len(meetings), 'meeting')}."
                     f" First: {first['title']} at {first_t}.")
    else:
        parts.append("Open day — nothing on the calendar yet.")
    if leaves:
        parts.append(f"You leave the house for {leaves[0]['title']}.")

    atoms = store.open_atoms()[:3]
    if atoms:
        parts.append("Top three: " + "; ".join(a["title"] for a in atoms) + ".")

    autos = store.recent_auto_actions(24)
    if autos:
        parts.append(f"I handled {_n(len(autos), 'routine thing')} overnight.")
    pending = store.pending_proposals()
    if pending:
        parts.append(f"{_n(len(pending), 'decision')} waiting on the console.")
    for note in notes or []:
        parts.append(note)
    return " ".join(parts)
