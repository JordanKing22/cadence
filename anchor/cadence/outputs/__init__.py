"""Output hub: one subscriber that fans signals out to wrist, desk, ring, voice.

Every driver degrades to a printed sim line when its hardware or library is
absent, so the whole system runs identically on a laptop.
"""
from __future__ import annotations

import logging
import threading

from ..grammar import SIGNALS
from .desk_haptics import DeskHaptics
from .led_ring import LedRing
from .voice import Voice
from .wrist_ble import WristLink

log = logging.getLogger("cadence.outputs")


class OutputHub:
    def __init__(self, bus, cfg) -> None:
        self.bus = bus
        self.cfg = cfg
        self.voice = Voice(cfg)
        self.desk = DeskHaptics(cfg)
        self.ring = LedRing(cfg)
        self.wrist = WristLink(cfg, bus)

        bus.subscribe("signal/fire", self._on_signal)
        bus.subscribe("say", self._on_say)
        bus.subscribe("led", self._on_led)

    def start(self) -> None:
        self.wrist.start()

    # -- handlers -----------------------------------------------------------
    def _on_signal(self, _topic: str, payload: dict) -> None:
        name = payload.get("name", "")
        sig = SIGNALS.get(name)
        if not sig:
            log.warning("unknown signal %r", name)
            return
        # fire body channels in parallel: cross-body synchrony is the point
        threads = []
        if sig.wrist:
            threads.append(threading.Thread(target=self.wrist.play, args=(sig,), daemon=True))
        if sig.desk:
            threads.append(threading.Thread(target=self.desk.play, args=(sig,), daemon=True))
        for t in threads:
            t.start()
        if sig.earcon:
            self.voice.earcon(sig.earcon)
        if sig.led:
            self.ring.directive(sig.led)
        if sig.speaks_payload and payload.get("speak"):
            self.voice.say(payload["speak"])

    def _on_say(self, _topic: str, payload: dict) -> None:
        self.voice.say(payload.get("text", ""), whisper=payload.get("whisper", False))

    def _on_led(self, _topic: str, payload: dict) -> None:
        self.ring.directive(payload.get("directive", "clear"), **{
            k: v for k, v in payload.items() if k != "directive"
        })
