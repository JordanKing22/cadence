"""Recursive decomposition: vague capture → atomic actions ≤ N minutes,
each with a context, an energy cost, and a FIRST PHYSICAL MOTION — the
sentence the landing strip will speak when the atom's block hits CUT.
"""
from __future__ import annotations

import logging
from typing import Any

log = logging.getLogger("cadence.decompose")

SYSTEM = """You break tasks down for someone with ADHD. Return a JSON array of atoms:
[{"title": str, "minutes": int (<= {max_min}),
  "context": "@desk"|"@home"|"@errand",
  "energy": "deep"|"shallow"|"autopilot",
  "first_motion": str  // one concrete physical first move, imperative, <= 8 words
}]
Rules: every atom must be finishable in one sitting; no atom may be vague
("work on X" is banned — say what gets produced); 1-6 atoms per pass."""


def decompose(llm, text: str, *, max_minutes: int = 25, depth: int = 3) -> list[dict[str, Any]]:
    atoms = _pass(llm, text, max_minutes)
    out: list[dict[str, Any]] = []
    for atom in atoms:
        if atom.get("minutes", max_minutes) > max_minutes and depth > 1:
            out += decompose(llm, atom["title"], max_minutes=max_minutes, depth=depth - 1)
        else:
            atom["minutes"] = min(int(atom.get("minutes", max_minutes)), max_minutes)
            out.append(atom)
    return out


def _pass(llm, text: str, max_minutes: int) -> list[dict[str, Any]]:
    try:
        result = llm.json(SYSTEM.replace("{max_min}", str(max_minutes)), text)
        if isinstance(result, list) and result:
            return [a for a in result if isinstance(a, dict) and a.get("title")]
    except Exception:  # noqa: BLE001
        log.exception("decomposition failed; falling back to single atom")
    # heuristic fallback (NullLLM or model error): one honest atom
    return [{
        "title": text[:120], "minutes": max_minutes, "context": "@desk",
        "energy": "shallow", "first_motion": f"open a note titled {text[:40]!r}",
    }]
