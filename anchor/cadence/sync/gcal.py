"""Calendar providers.

GcalCalendar  — Google Calendar API, readonly, token cached on-device.
                Setup: put a Desktop-app OAuth `client_secret.json` in anchor/,
                then run `python -m cadence gcal-auth` once.
FixtureCalendar — fixtures/sim_calendar.yaml mapped onto today's date (sim).
"""
from __future__ import annotations

import logging
from datetime import datetime
from pathlib import Path
from typing import Any

import yaml

from ..config import ANCHOR_DIR

log = logging.getLogger("cadence.gcal")

SCOPES = ["https://www.googleapis.com/auth/calendar.readonly"]
CLIENT_SECRET = ANCHOR_DIR / "client_secret.json"
TOKEN = ANCHOR_DIR / "token.json"


class FixtureCalendar:
    def __init__(self, cfg) -> None:
        self.path = ANCHOR_DIR / cfg.get("calendar.fixture", "fixtures/sim_calendar.yaml")

    def today_blocks(self) -> list[dict[str, Any]]:
        if not self.path.exists():
            return []
        data = yaml.safe_load(self.path.read_text()) or {}
        today = datetime.now().astimezone().date()
        blocks = []
        for i, ev in enumerate(data.get("events", [])):
            start = datetime.combine(today, datetime.strptime(ev["start"], "%H:%M").time()).astimezone()
            end = datetime.combine(today, datetime.strptime(ev["end"], "%H:%M").time()).astimezone()
            blocks.append({
                "id": f"fixture-{i}", "title": ev.get("title", "block"),
                "start": start.isoformat(), "end": end.isoformat(),
                "kind": ev.get("kind", "task"), "location": ev.get("location"),
                "energy": ev.get("energy", "shallow"), "source": "calendar",
            })
        return blocks


class GcalCalendar:
    def __init__(self, cfg) -> None:
        self.cfg = cfg
        self._service = None

    def auth(self) -> None:
        """Run the OAuth flow once (prints a URL on a headless Pi)."""
        from google_auth_oauthlib.flow import InstalledAppFlow

        flow = InstalledAppFlow.from_client_secrets_file(str(CLIENT_SECRET), SCOPES)
        creds = flow.run_local_server(port=0, open_browser=False)
        TOKEN.write_text(creds.to_json())
        print(f"token saved to {TOKEN}")

    def _svc(self):
        if self._service is None:
            from google.auth.transport.requests import Request
            from google.oauth2.credentials import Credentials
            from googleapiclient.discovery import build

            creds = Credentials.from_authorized_user_file(str(TOKEN), SCOPES)
            if creds.expired and creds.refresh_token:
                creds.refresh(Request())
                TOKEN.write_text(creds.to_json())
            self._service = build("calendar", "v3", credentials=creds,
                                  cache_discovery=False)
        return self._service

    def today_blocks(self) -> list[dict[str, Any]]:
        now = datetime.now().astimezone()
        day_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        day_end = now.replace(hour=23, minute=59, second=59, microsecond=0)
        events = self._svc().events().list(
            calendarId="primary", timeMin=day_start.isoformat(),
            timeMax=day_end.isoformat(), singleEvents=True, orderBy="startTime",
        ).execute().get("items", [])

        blocks = []
        for ev in events:
            start = ev.get("start", {}).get("dateTime")
            end = ev.get("end", {}).get("dateTime")
            if not start or not end:
                continue  # skip all-day events: they aren't transitions
            kind = "meeting" if (ev.get("attendees") or ev.get("hangoutLink")) else "task"
            if ev.get("location") and kind != "meeting":
                kind = "leave"
            blocks.append({
                "id": f"gcal-{ev['id'][:20]}", "title": ev.get("summary", "(untitled)"),
                "start": start, "end": end, "kind": kind,
                "location": ev.get("location"), "energy": "shallow",
                "source": "calendar",
            })
        return blocks


def make_calendar(cfg):
    if cfg.sim or cfg.get("calendar.provider", "gcal") == "fixture":
        return FixtureCalendar(cfg)
    if not TOKEN.exists():
        log.warning("no Google token (run `cadence gcal-auth`); using fixture calendar")
        return FixtureCalendar(cfg)
    try:
        return GcalCalendar(cfg)
    except Exception:  # noqa: BLE001
        log.exception("gcal init failed; using fixture calendar")
        return FixtureCalendar(cfg)
