"""The trust ladder: 'auto for routine, ask for new' as a self-adjusting property.

L0 = propose-only.  L1 = act silently, report in the morning brief.
A playbook promotes after `agent.trust_promote_after` consecutive UNEDITED
approvals. Any rejection or edit demotes it back to L0, streak zeroed.
"""
from __future__ import annotations

import logging

log = logging.getLogger("cadence.trust")


class TrustLadder:
    def __init__(self, store, cfg) -> None:
        self.store = store
        self.promote_after = int(cfg.get("agent.trust_promote_after", 5))

    def level(self, playbook: str) -> int:
        return int(self.store.trust_row(playbook)["level"])

    def seed(self, playbook: str, level: int) -> None:
        """Set a starting level (playbook YAML `autonomy:`) without touching streaks."""
        row = self.store.trust_row(playbook)
        if row["level"] < level:
            self.store.set_trust(playbook, level, row["streak"])

    def record(self, playbook: str, *, approved: bool, edited: bool = False) -> int:
        row = self.store.trust_row(playbook)
        if approved and not edited:
            streak = row["streak"] + 1
            level = 1 if streak >= self.promote_after else row["level"]
            if level > row["level"]:
                log.info("trust: %s PROMOTED to L1 after %d clean approvals",
                         playbook, streak)
        else:
            streak, level = 0, 0
            if row["level"] > 0:
                log.info("trust: %s demoted to L0 (correction)", playbook)
        self.store.set_trust(playbook, level, streak)
        return level
