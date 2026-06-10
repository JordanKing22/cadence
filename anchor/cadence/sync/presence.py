"""Phone-on-WiFi presence: the @home trigger.

Polls the ARP neighbor table for the phone's IP or MAC every `presence.poll_s`
seconds (pinging first so the entry stays fresh). Publishes presence/home only
on CHANGE. Entirely local — no cloud location services.
"""
from __future__ import annotations

import logging
import subprocess
import threading
import time
from typing import Optional

log = logging.getLogger("cadence.presence")


class PresenceWatcher:
    def __init__(self, cfg, bus) -> None:
        self.cfg, self.bus = cfg, bus
        self.ip = (cfg.get("presence.phone_ip") or "").strip()
        self.mac = (cfg.get("presence.phone_mac") or "").strip().lower()
        self.poll = int(cfg.get("presence.poll_s", 30))
        self.sim = cfg.sim or not (self.ip or self.mac)
        self._present: Optional[bool] = None

    def start(self) -> None:
        if self.sim:
            log.info("presence: sim/disabled (set presence.phone_ip in config)")
            return
        threading.Thread(target=self._loop, daemon=True, name="presence").start()

    def _loop(self) -> None:
        while True:
            present = self._check()
            if present != self._present:
                self._present = present
                self.bus.publish("presence/home", {"present": present})
                log.info("presence/home -> %s", present)
            time.sleep(self.poll)

    def _check(self) -> bool:
        if self.ip:
            ping = subprocess.run(["ping", "-c", "1", "-W", "1", self.ip],
                                  capture_output=True)
            if ping.returncode == 0:
                return True
        try:
            neigh = subprocess.run(["ip", "neigh"], capture_output=True, text=True,
                                   timeout=5).stdout.lower()
        except Exception:  # noqa: BLE001
            return False
        for line in neigh.splitlines():
            hit = (self.ip and line.startswith(self.ip + " ")) or \
                  (self.mac and self.mac in line)
            if hit and ("reachable" in line or "delay" in line or "stale" in line):
                return True
        return False
