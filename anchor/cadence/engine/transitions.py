"""Transition engine — priority 1. The product lives or dies here.

For each block:  HORIZON → APPROACH → BRINK → CUT(landing strip) → [ack?]
                                                    └─ no ack → DRIFT loop → cross-body escalation
A double-tap during DRIFT = "five more minutes": the next block is silently
shifted and the agent is told to reflow — routine autonomy in action.
`leave` blocks anchor the ramp to DEPARTURE time (start − location lead).
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import Any, Optional

from . import quiet_now

log = logging.getLogger("cadence.transitions")

STAGES = (("horizon", "HORIZON"), ("approach", "APPROACH"), ("brink", "BRINK"))


class TransitionEngine:
    def __init__(self, bus, store, metro, cfg) -> None:
        self.bus, self.store, self.metro, self.cfg = bus, store, metro, cfg
        self._awaiting: Optional[dict[str, Any]] = None  # the unacked CUT, if any
        bus.subscribe("input/tap", self._on_tap)

    # -- arming -----------------------------------------------------------------
    def arm_block(self, block: dict[str, Any]) -> None:
        t0 = datetime.fromisoformat(block["start"]).astimezone()
        if block.get("kind") == "leave":
            lead = int((self.cfg.get("locations") or {}).get(block.get("location", ""), 0))
            t0 -= timedelta(minutes=lead)

        ramp = (self.cfg.get("ramps") or {}).get(block.get("kind", "task")) \
            or {"horizon": 5, "approach": 2, "brink": 1}
        for stage, signal in STAGES:
            when = t0 - timedelta(minutes=int(ramp.get(stage, 0)))
            self.metro.at(when, self._fire_stage, signal, block,
                          job_id=f"{block['id']}-{stage}")
        self.metro.at(t0, self._cut, block, job_id=f"{block['id']}-cut")
        self.metro.at(datetime.fromisoformat(block["end"]).astimezone(),
                      self._wrap, block, job_id=f"{block['id']}-wrap")

    # -- stages -------------------------------------------------------------------
    def _fire_stage(self, signal: str, block: dict[str, Any]) -> None:
        if quiet_now(self.cfg):
            return
        nid = self.store.log_nudge(signal, block["id"])
        self.bus.publish("signal/fire", {"name": signal, "block": block["id"], "nudge": nid})

    def _cut(self, block: dict[str, Any]) -> None:
        nid = self.store.log_nudge("CUT", block["id"])
        self.bus.publish("signal/fire", {
            "name": "CUT", "block": block["id"], "nudge": nid,
            "speak": self.landing_strip(block),
        })
        self.bus.publish("block/active", {"block": block})
        self._awaiting = {"block": block, "nudges": [nid], "drifts": 0}
        ack_window = int(self.cfg.get("drift.ack_window_s", 60))
        self.metro.after(ack_window, self._drift_tick, job_id=f"{block['id']}-drift")

    def _drift_tick(self) -> None:
        ctx = self._awaiting
        if ctx is None:
            return
        ctx["drifts"] += 1
        block = ctx["block"]
        if ctx["drifts"] >= int(self.cfg.get("drift.escalate_after", 2)):
            # cross-body escalation: physically impossible to misattribute
            nid = self.store.log_nudge("CUT", block["id"])
            self.bus.publish("signal/fire", {"name": "CUT", "block": block["id"],
                                             "nudge": nid, "escalated": True})
        else:
            nid = self.store.log_nudge("DRIFT", block["id"])
            self.bus.publish("signal/fire", {"name": "DRIFT", "block": block["id"],
                                             "nudge": nid})
        ctx["nudges"].append(nid)
        self.metro.after(int(self.cfg.get("drift.interval_s", 75)),
                         self._drift_tick, job_id=f"{block['id']}-drift")

    def _wrap(self, block: dict[str, Any]) -> None:
        if not quiet_now(self.cfg):
            self.bus.publish("signal/fire", {"name": "WRAP", "block": block["id"]})
        self.bus.publish("block/active", {"block": None})

    # -- input ----------------------------------------------------------------------
    def _on_tap(self, _topic: str, payload: dict[str, Any]) -> None:
        ctx = self._awaiting
        if ctx is None:
            return
        block = ctx["block"]
        if payload.get("kind") == "double":
            self._five_more(block)
        elif payload.get("kind") == "tap":
            self._ack(block, ctx)

    def _ack(self, block: dict[str, Any], ctx: dict[str, Any]) -> None:
        self.metro.cancel(f"{block['id']}-drift")
        for nid in ctx["nudges"]:
            self.store.ack_nudge(nid)
        self._awaiting = None
        self.bus.publish("signal/fire", {"name": "OK"})
        log.info("transition into %r acked after %d drift(s)", block["title"], ctx["drifts"])

    def _five_more(self, block: dict[str, Any]) -> None:
        minutes = int(self.cfg.get("drift.five_more_minutes", 5))
        self.metro.cancel(f"{block['id']}-drift")
        self.store.shift_block(block["id"], minutes)
        # re-arm the shifted CUT; agent reflows whatever this displaces
        refreshed = next((b for b in self.store.blocks_between(
            datetime.now().astimezone().isoformat(),
            (datetime.now().astimezone() + timedelta(hours=12)).isoformat())
            if b["id"] == block["id"]), block)
        self.metro.at(datetime.fromisoformat(refreshed["start"]).astimezone(),
                      self._cut, refreshed, job_id=f"{block['id']}-cut")
        self._awaiting = None
        self.bus.publish("signal/fire", {"name": "OK"})
        self.bus.publish("agent/reflow", {"minutes": minutes, "block": block["id"],
                                          "reason": "five_more"})
        self.bus.publish("say", {"text": f"Okay — {minutes} more. I’ll move things."})

    # -- the landing strip ----------------------------------------------------------
    def landing_strip(self, block: dict[str, Any]) -> str:
        """One sentence: first physical motion + destination. Collapses the
        re-orientation cost that makes switching expensive."""
        title = block.get("title", "next block")
        kind = block.get("kind", "task")
        loc = block.get("location")
        if kind == "meeting":
            where = f"to {loc}" if loc else "to the call"
            return f"Stand up — laptop {where} — {title} now."
        if kind == "leave":
            return f"Shoes on, keys, phone — leave for {title}."
        motion = block.get("first_motion") or f"open {title}"
        return f"Hands off this — {motion} — {title}."
