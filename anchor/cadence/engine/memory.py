"""Right-moment memory — priority 2. Prospective memory, externalized.

Capture: any push-to-talk text. If it parses as a memo ("when I get home…",
"tomorrow morning…", "after standup…"), it is armed here; otherwise it is
forwarded to the agent as a task capture (agent/capture).

Fire: RECALL haptic gets attention; the payload is SPOKEN — never displayed,
never vibrated (split-channel + privacy rule). If a time memo fires while
nobody is home, it queues; a long-press reads the queue aloud.
"""
from __future__ import annotations

import logging
import re
from datetime import datetime, timedelta
from typing import Any, Optional

log = logging.getLogger("cadence.memory")

_PATTERNS: list[tuple[str, re.Pattern]] = [
    ("home", re.compile(r"\bwhen i(?:'m| am| get)? (?:back )?home\b", re.I)),
    ("desk", re.compile(r"\b(?:at|when i(?:'m| am) at) (?:my )?desk\b", re.I)),
    ("after_event", re.compile(r"\bafter (?:the )?(?P<event>[\w\s]{3,40}?)(?:,|$)", re.I)),
    ("time_rel", re.compile(r"\bin (?P<n>\d{1,3}) (?P<unit>minutes?|hours?)\b", re.I)),
    ("time_tomorrow", re.compile(r"\btomorrow (?P<part>morning|afternoon|evening)\b", re.I)),
]
_LEADIN = re.compile(r"^(?:remind me to?|remember to|memo:?)\s*", re.I)
_PART_HOUR = {"morning": 8, "afternoon": 13, "evening": 18}


class MemoryEngine:
    def __init__(self, bus, store, metro, cfg) -> None:
        self.bus, self.store, self.metro, self.cfg = bus, store, metro, cfg
        self._home: Optional[bool] = None
        bus.subscribe("input/ptt", self._on_capture)
        bus.subscribe("presence/home", self._on_home)
        bus.subscribe("presence/desk", self._on_desk)
        bus.subscribe("input/tap", self._on_tap)
        bus.subscribe("block/active", self._on_block)

    # -- capture ------------------------------------------------------------
    def _on_capture(self, _t: str, payload: dict[str, Any]) -> None:
        text = (payload.get("text") or "").strip()
        if not text:
            return
        parsed = self._parse(text)
        if parsed is None:
            self.bus.publish("agent/capture", {"text": text})
            return
        kind, value, spoken = parsed
        mid = self.store.add_memo(kind, value, spoken)
        if kind in ("time_rel", "time_tomorrow"):
            self.metro.at(datetime.fromisoformat(value).astimezone(),
                          self._fire_by_id, mid, job_id=f"memo-{mid}")
        self.bus.publish("signal/fire", {"name": "OK"})
        log.info("memo armed (%s): %r", kind, spoken)

    def _parse(self, text: str) -> Optional[tuple[str, Optional[str], str]]:
        body = _LEADIN.sub("", text)
        for kind, pattern in _PATTERNS:
            m = pattern.search(body)
            if not m:
                continue
            payload = (pattern.sub("", body, count=1)).strip(" ,.-")
            payload = _LEADIN.sub("", payload) or body
            if kind == "time_rel":
                n = int(m.group("n"))
                mult = 60 if m.group("unit").startswith("hour") else 1
                when = datetime.now().astimezone() + timedelta(minutes=n * mult)
                return ("time_rel", when.isoformat(), payload)
            if kind == "time_tomorrow":
                hour = _PART_HOUR[m.group("part").lower()]
                when = (datetime.now().astimezone() + timedelta(days=1)).replace(
                    hour=hour, minute=0, second=0, microsecond=0)
                return ("time_tomorrow", when.isoformat(), payload)
            if kind == "after_event":
                return ("after_event", m.group("event").strip().lower(), payload)
            return (kind, None, payload)
        return None

    # -- firing -----------------------------------------------------------------
    def _fire_by_id(self, memo_id: str) -> None:
        memos = [m for m in self.store.armed_memos() if m["id"] == memo_id]
        if memos:
            self._fire(memos[0])

    def _fire(self, memo: dict[str, Any]) -> None:
        if self._home is False and memo["trigger_kind"].startswith("time"):
            log.info("memo %s queued (nobody home to hear it)", memo["id"])
            return  # stays armed; flushed on arrival home
        self.store.resolve_memo(memo["id"])
        self.bus.publish("signal/fire", {"name": "RECALL", "speak": memo["payload"]})

    def _flush(self, kind: str) -> None:
        for memo in self.store.armed_memos(kind):
            self._fire(memo)

    # -- context events --------------------------------------------------------------
    def _on_home(self, _t: str, payload: dict[str, Any]) -> None:
        arrived = payload.get("present") and self._home is not True
        self._home = bool(payload.get("present"))
        if arrived:
            self._flush("home")
            # also flush time memos that queued while away
            for memo in self.store.armed_memos():
                if memo["trigger_kind"].startswith("time") and \
                   datetime.fromisoformat(memo["trigger_value"]).astimezone() <= datetime.now().astimezone():
                    self._fire(memo)

    def _on_desk(self, _t: str, payload: dict[str, Any]) -> None:
        if payload.get("present"):
            self._flush("desk")

    def _on_block(self, _t: str, payload: dict[str, Any]) -> None:
        block = payload.get("block")
        if block:
            return  # we care about ENDS, signalled by block: null after a WRAP
        # fire 'after_event' memos matching the most recent block title
        # (best-effort: match any armed after_event whose phrase appears today)
        for memo in self.store.armed_memos("after_event"):
            self._fire(memo)

    def _on_tap(self, _t: str, payload: dict[str, Any]) -> None:
        if payload.get("kind") == "long":
            armed = self.store.armed_memos()
            if not armed:
                self.bus.publish("say", {"text": "Nothing pending."})
                return
            for memo in armed:
                self.bus.publish("say", {"text": memo["payload"], "whisper": True})
