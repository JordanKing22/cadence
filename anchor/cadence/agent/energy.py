"""Energy model: where deep work should land.

Seeded with a chronotype curve (hour → 0..1), then blended 50/50 with a
curve LEARNED from nudge acknowledgment latency: slow acks at 2 pm are
evidence of a trough, so the scheduler stops putting deep work there.
"""
from __future__ import annotations


def _curve(points: dict[int, float]) -> list[float]:
    """Linear-interpolate sparse {hour: weight} into 24 hourly weights."""
    hours = sorted(points)
    out = []
    for h in range(24):
        prev = max((x for x in hours if x <= h), default=hours[-1] - 24)
        nxt = min((x for x in hours if x > h), default=hours[0] + 24)
        p, n = points[prev % 24], points[nxt % 24]
        span = (nxt - prev) or 1
        out.append(p + (n - p) * ((h - prev) / span))
    return out


SEEDS = {
    # dolphin: light/irregular sleeper — alert late morning & early evening,
    # pronounced early-afternoon trough.
    "dolphin": _curve({6: 0.25, 9: 0.55, 11: 0.95, 14: 0.35, 17: 0.85, 19: 0.7, 22: 0.3}),
    "lark":    _curve({6: 0.7, 9: 0.95, 13: 0.6, 16: 0.5, 20: 0.25, 23: 0.1}),
    "owl":     _curve({7: 0.15, 10: 0.4, 13: 0.6, 17: 0.8, 21: 0.95, 24 % 24: 0.5}),
}

ENERGY_FLOOR = {"deep": 0.7, "shallow": 0.4, "autopilot": 0.0}


class EnergyModel:
    def __init__(self, store, cfg) -> None:
        self.store = store
        self.seed = SEEDS.get(cfg.get("agent.energy_seed", "dolphin"), SEEDS["dolphin"])

    def score(self, hour: int) -> float:
        learned = self._learned()
        base = self.seed[hour % 24]
        if learned and learned[hour % 24] is not None:
            return 0.5 * base + 0.5 * learned[hour % 24]
        return base

    def fits(self, hour: int, energy: str) -> bool:
        return self.score(hour) >= ENERGY_FLOOR.get(energy, 0.4)

    def _learned(self) -> list[float | None]:
        rows = self.store.ack_latencies_by_hour()
        if len(rows) < 4:  # not enough evidence yet
            return []
        latencies = {h: lat for h, lat in rows}
        lo, hi = min(latencies.values()), max(latencies.values())
        spread = (hi - lo) or 1.0
        # fast ack = high energy
        return [
            (1.0 - (latencies[h] - lo) / spread) if h in latencies else None
            for h in range(24)
        ]
