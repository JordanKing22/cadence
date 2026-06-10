"""Playbooks: YAML-defined routines the agent runs — and earns autonomy on.

Step ops (one key per step):
    fetch: gcal.today | stats     pull context into ctx
    rule: <name>                  run a built-in rule -> proposals
    say: "<template>"             speak (supports {ctx} keys)
    signal: <NAME>                fire a grammar signal
    emit: brief.note              move this run's notes into the next morning brief
    brief: speak                  compose + speak the morning brief now

A rule returns Proposal objects. Whether they apply silently or wait in the
approval queue is the trust ladder's call (docs/design-spec.md §8) — never
the rule's. `routine=False` proposals ALWAYS queue, even at L1.
"""
from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Callable

import yaml

from .scheduler import plan

log = logging.getLogger("cadence.playbook")


@dataclass
class Proposal:
    summary: str
    action: dict[str, Any]
    routine: bool = True


@dataclass
class Playbook:
    id: str
    trigger: str = "manual"          # cron expr | on_capture | manual
    autonomy: int = 0                # starting trust level (can only seed upward)
    steps: list[dict[str, Any]] = field(default_factory=list)


def load_playbooks(directory: Path) -> dict[str, Playbook]:
    books: dict[str, Playbook] = {}
    for path in sorted(Path(directory).glob("*.yaml")):
        data = yaml.safe_load(path.read_text()) or {}
        pb = Playbook(id=data.get("id", path.stem),
                      trigger=str(data.get("trigger", "manual")),
                      autonomy=int(data.get("autonomy", 0)),
                      steps=data.get("steps", []) or [])
        books[pb.id] = pb
    return books


# -- actions -------------------------------------------------------------------
def apply_action(store, action: dict[str, Any]) -> None:
    op = action.get("op")
    if op == "add_block":
        store.upsert_block(dict(action["block"]))
        if action.get("task_id"):
            store.set_task_status(action["task_id"], "scheduled")
    elif op == "shift_block":
        store.shift_block(action["block_id"], int(action["minutes"]))
    elif op == "set_task_status":
        store.set_task_status(action["task_id"], action["status"])
    elif op == "note":
        log.info("note action: %s", action.get("text", ""))
    else:
        log.warning("unknown action op %r", op)


# -- rules ---------------------------------------------------------------------
def _today_blocks(store) -> list[dict[str, Any]]:
    now = datetime.now().astimezone()
    return store.blocks_between(now.replace(hour=0, minute=0).isoformat(),
                                now.replace(hour=23, minute=59).isoformat())


def _rule_insert_buffers(ctx, r) -> list[Proposal]:
    today = ctx.get("today") or _today_blocks(r.store)
    props: list[Proposal] = []
    meetings = [b for b in today if b.get("kind") == "meeting"]
    for m in meetings:
        m_end = datetime.fromisoformat(m["end"]).astimezone()
        crowded = any(
            b["id"] != m["id"]
            and timedelta(0) <= datetime.fromisoformat(b["start"]).astimezone() - m_end
            < timedelta(minutes=10)
            for b in today
        )
        if crowded:
            props.append(Proposal(
                f"Insert 10-min buffer after “{m['title']}”",
                {"op": "add_block", "block": {
                    "title": "buffer", "kind": "rest", "source": "agent",
                    "start": m_end.isoformat(),
                    "end": (m_end + timedelta(minutes=10)).isoformat(),
                }},
            ))
    return props


def _rule_flag_overload(ctx, r) -> list[Proposal]:
    today = ctx.get("today") or _today_blocks(r.store)
    meetings = [b for b in today if b.get("kind") == "meeting"]
    if len(meetings) <= 5:
        return []
    softest = meetings[-1]["title"]
    ctx.setdefault("notes", []).append(f"{len(meetings)} meetings today — heavy.")
    # declining a meeting is consequential and NEVER auto-applies (routine=False)
    return [Proposal(
        f"{len(meetings)} meetings today. Draft a decline for “{softest}”?",
        {"op": "note", "text": f"decline suggested: {softest}"},
        routine=False,
    )]


def _rule_defer_stale(ctx, r) -> list[Proposal]:
    props = []
    for t in r.store.stale_tasks(7):
        age = max(1, int((datetime.now().timestamp() - t["updated_at"]) // 86400))
        props.append(Proposal(
            f"Drop stale task “{t['title']}” (untouched {age}d)",
            {"op": "set_task_status", "task_id": t["id"], "status": "dropped"},
        ))
    if props:
        ctx.setdefault("notes", []).append(f"{len(props)} stale task(s) swept.")
    return props


def _rule_schedule_atoms(ctx, r) -> list[Proposal]:
    props = []
    for action in plan(r.store, r.energy, r.cfg):
        start = datetime.fromisoformat(action["block"]["start"]).strftime("%H:%M")
        props.append(Proposal(
            f"Schedule “{action['block']['title']}” at {start}", action))
    return props


RULES: dict[str, Callable] = {
    "insert_buffers": _rule_insert_buffers,
    "flag_overload": _rule_flag_overload,
    "defer_stale": _rule_defer_stale,
    "schedule_atoms": _rule_schedule_atoms,
}


# -- runner --------------------------------------------------------------------
class PlaybookRunner:
    def __init__(self, bus, store, cfg, llm, energy, trust) -> None:
        self.bus, self.store, self.cfg = bus, store, cfg
        self.llm, self.energy, self.trust = llm, energy, trust
        self.brief_notes: list[str] = []   # accumulated until the next brief

    def run(self, pb: Playbook) -> None:
        log.info("playbook %s (L%d)", pb.id, self.trust.level(pb.id))
        ctx: dict[str, Any] = {"notes": []}
        proposals: list[Proposal] = []
        for step in pb.steps:
            if not isinstance(step, dict) or len(step) != 1:
                log.warning("%s: malformed step %r", pb.id, step)
                continue
            op, arg = next(iter(step.items()))
            try:
                proposals += self._step(pb, ctx, op, arg) or []
            except Exception:  # noqa: BLE001
                log.exception("%s: step %s failed", pb.id, op)
        if proposals:
            self.settle(pb.id, proposals)

    def _step(self, pb: Playbook, ctx, op: str, arg) -> list[Proposal] | None:
        if op == "fetch":
            if arg == "gcal.today":
                ctx["today"] = _today_blocks(self.store)
                ctx["meetings"] = len([b for b in ctx["today"] if b["kind"] == "meeting"])
            elif arg == "stats":
                ctx["open"] = len(self.store.open_atoms())
                ctx["pending"] = len(self.store.pending_proposals())
        elif op == "rule":
            fn = RULES.get(str(arg))
            if fn is None:
                log.warning("%s: unknown rule %r", pb.id, arg)
                return None
            return fn(ctx, self)
        elif op == "say":
            try:
                text = str(arg).format(**ctx)
            except (KeyError, IndexError):
                text = str(arg)
            self.bus.publish("say", {"text": text})
        elif op == "signal":
            self.bus.publish("signal/fire", {"name": str(arg)})
        elif op == "emit":
            self.brief_notes += ctx.get("notes", [])
            ctx["notes"] = []
        elif op == "brief":
            from .brief import compose

            self.bus.publish("say", {"text": compose(self.store, self.brief_notes)})
            self.brief_notes = []
        return None

    def settle(self, playbook_id: str, proposals: list[Proposal]) -> None:
        """The trust ladder's gate: L1 + routine -> apply silently; else queue."""
        level = self.trust.level(playbook_id)
        queued = 0
        for p in proposals:
            if level >= 1 and p.routine:
                apply_action(self.store, p.action)
                self.store.add_proposal(playbook_id, p.summary, p.action, auto=True)
            else:
                pid = self.store.add_proposal(playbook_id, p.summary, p.action)
                self.bus.publish("agent/proposal",
                                 {"id": pid, "playbook": playbook_id, "summary": p.summary})
                queued += 1
        if queued:
            self.bus.publish("led", {"directive": "agent"})  # one violet pixel, breathing
            log.info("%s: %d proposal(s) waiting for approval", playbook_id, queued)
