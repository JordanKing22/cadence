"""The agent: CAPTURE → DECOMPOSE → SCHEDULE → EXECUTE → REPORT.

Wiring: registers each playbook's cron with the metronome, seeds its starting
trust level, and listens for captures (push-to-talk text that wasn't a memo)
and reflow requests (the "five more minutes" double-tap).
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta
from functools import partial
from typing import Any

from ..config import ANCHOR_DIR
from .decompose import decompose
from .energy import EnergyModel
from .llm import make_llm
from .playbook import PlaybookRunner, Proposal, load_playbooks
from .scheduler import plan
from .trust import TrustLadder

log = logging.getLogger("cadence.agent")


def _is_cron(expr: str) -> bool:
    return len(expr.split()) == 5


class Agent:
    def __init__(self, bus, store, metro, cfg) -> None:
        self.bus, self.store, self.metro, self.cfg = bus, store, metro, cfg
        self.llm = make_llm(cfg)
        self.trust = TrustLadder(store, cfg)
        self.energy = EnergyModel(store, cfg)
        self.playbooks = load_playbooks(ANCHOR_DIR / "playbooks")
        self.runner = PlaybookRunner(bus, store, cfg, self.llm, self.energy, self.trust)

        for pb in self.playbooks.values():
            self.trust.seed(pb.id, pb.autonomy)
            if _is_cron(pb.trigger):
                self.metro.cron(pb.trigger, partial(self.run, pb.id), job_id=f"pb-{pb.id}")
        log.info("agent: %d playbook(s) loaded, llm=%s",
                 len(self.playbooks), self.llm.name)

        bus.subscribe("agent/capture", self._on_capture)
        bus.subscribe("agent/reflow", self._on_reflow)

    def run(self, playbook_id: str) -> None:
        pb = self.playbooks.get(playbook_id)
        if pb:
            self.runner.run(pb)

    # -- capture: voice dump -> atoms -> scheduled blocks ---------------------
    def _on_capture(self, _t: str, payload: dict[str, Any]) -> None:
        text = (payload.get("text") or "").strip()
        if not text:
            return
        atoms = decompose(self.llm, text,
                          max_minutes=int(self.cfg.get("agent.atom_max_minutes", 25)),
                          depth=int(self.cfg.get("agent.decompose_depth", 3)))
        for atom in atoms:
            self.store.add_task(atom)
        self.bus.publish("say", {"text": f"Captured — {len(atoms)} step(s)."})

        # scheduling those atoms runs under decompose_inbox's earned trust
        proposals = [
            Proposal(
                f"Schedule “{a['block']['title']}” at "
                f"{datetime.fromisoformat(a['block']['start']).strftime('%H:%M')}", a)
            for a in plan(self.store, self.energy, self.cfg)
        ]
        if proposals:
            self.runner.settle("decompose_inbox", proposals)

    # -- five more minutes: silently absorb the slip ----------------------------
    def _on_reflow(self, _t: str, payload: dict[str, Any]) -> None:
        minutes = int(payload.get("minutes", 5))
        pivot = payload.get("block")
        now = datetime.now().astimezone()
        moved = 0
        for b in self.store.blocks_between(now.isoformat(),
                                           (now + timedelta(hours=12)).isoformat()):
            if b["id"] == pivot or b.get("source") != "agent":
                continue  # never silently move the calendar, only our own blocks
            self.store.shift_block(b["id"], minutes)
            moved += 1
        self.store.add_proposal(
            "reflow", f"Absorbed a {minutes}-min overrun: shifted {moved} agent block(s)",
            {"op": "note", "text": "five_more reflow"}, auto=True)
        log.info("reflow: +%d min across %d agent block(s)", minutes, moved)
