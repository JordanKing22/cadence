"""Approval queue + pattern reference (FastAPI, server-rendered, zero JS).

Approving/rejecting here is what moves the trust ladder: every clean approval
counts toward a playbook's promotion; every rejection demotes it.
"""
from __future__ import annotations

import json
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates

from ..agent.playbook import apply_action
from ..grammar import SIGNALS


def _strip(seq) -> list[dict]:
    """Render a waveform sequence as pulse-strip geometry (the signature
    element: the page draws the actual grammar data, not decoration)."""
    out = []
    for step in seq:
        if isinstance(step, tuple):
            out.append({"kind": "gap", "w": max(4, step[1] // 14)})
        else:
            out.append({"kind": "fx", "w": 16 if step in (15, 16, 82) else 7})
    return out


def create_app(store, trust, playbook_ids: list[str], bus) -> FastAPI:
    app = FastAPI(title="Cadence console", docs_url=None, redoc_url=None)
    templates = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))

    @app.get("/")
    def index(request: Request):
        signals = [{"name": s.name, "meaning": s.meaning,
                    "wrist": _strip(s.wrist), "desk": _strip(s.desk)}
                   for s in SIGNALS.values()]
        ladder = []
        for pid in sorted(playbook_ids):
            row = store.trust_row(pid)
            ladder.append({"playbook": pid, "level": row["level"],
                           "streak": row["streak"],
                           "target": trust.promote_after})
        return templates.TemplateResponse("index.html", {
            "request": request,
            "proposals": store.pending_proposals(),
            "signals": signals,
            "ladder": ladder,
        })

    @app.post("/approve/{pid}")
    def approve(pid: str):
        row = store.resolve_proposal(pid, "approved")
        if row:
            apply_action(store, json.loads(row["action"]))
            trust.record(row["playbook"], approved=True)
            _maybe_clear_led()
        return RedirectResponse("/", status_code=303)

    @app.post("/reject/{pid}")
    def reject(pid: str):
        row = store.resolve_proposal(pid, "rejected")
        if row:
            trust.record(row["playbook"], approved=False)
            _maybe_clear_led()
        return RedirectResponse("/", status_code=303)

    def _maybe_clear_led() -> None:
        if not store.pending_proposals():
            bus.publish("led", {"directive": "clear"})

    return app
