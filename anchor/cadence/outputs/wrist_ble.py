"""Wrist link: BLE GATT client for the Pulse unit (firmware/pulse-wrist).

GATT contract (mirrored in firmware/pulse-wrist/src/main.cpp):
    Service        6e400001-cade-4ace-9c3a-c0dec0de0001
    PATTERN (write) 6e400002-...   bytes: [step0, step1, ...] where
                                   0x01-0x7B = ROM effect id, 0x80+n = pause n*100ms
    EVENTS (notify) 6e400003-...   1 byte: 0x01 tap, 0x02 double, 0x03 long

Runs its own asyncio loop in a thread; reconnects forever; publishes
presence/desk from RSSI; falls back to sim printing when BLE is absent.
"""
from __future__ import annotations

import logging
import threading
import time

from ..grammar import Signal

log = logging.getLogger("cadence.wrist")

SERVICE_UUID = "6e400001-cade-4ace-9c3a-c0dec0de0001"
PATTERN_UUID = "6e400002-cade-4ace-9c3a-c0dec0de0001"
EVENTS_UUID = "6e400003-cade-4ace-9c3a-c0dec0de0001"

EVENT_NAMES = {1: "tap", 2: "double", 3: "long"}


def encode(sig: Signal) -> bytes:
    out = bytearray()
    for step in sig.wrist:
        if isinstance(step, tuple):
            out.append(0x80 + max(1, min(0x7F - 0x00, step[1] // 100)))
        else:
            out.append(step & 0x7F)
    return bytes(out)


class WristLink:
    def __init__(self, cfg, bus) -> None:
        self.cfg = cfg
        self.bus = bus
        self.sim = cfg.sim or not cfg.get("wrist.enabled", True)
        self._client = None
        self._loop = None

    # -- lifecycle ------------------------------------------------------------
    def start(self) -> None:
        if self.sim:
            return
        try:
            import asyncio
            import bleak  # noqa: F401
        except ImportError:
            log.warning("bleak not installed; wrist in sim mode (pip install -e '.[ble]')")
            self.sim = True
            return
        threading.Thread(target=self._run_loop, daemon=True, name="wrist-ble").start()

    def _run_loop(self) -> None:
        import asyncio

        self._loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self._loop)
        self._loop.run_until_complete(self._maintain())

    async def _maintain(self) -> None:
        import asyncio
        from bleak import BleakClient, BleakScanner

        name = self.cfg.get("wrist.ble_name", "CadencePulse")
        mac = self.cfg.get("wrist.ble_mac") or None
        threshold = int(self.cfg.get("wrist.rssi_desk_threshold", -65))
        at_desk: bool | None = None

        while True:
            try:
                device = None
                if mac:
                    device = await BleakScanner.find_device_by_address(mac, timeout=10)
                else:
                    device = await BleakScanner.find_device_by_name(name, timeout=10)
                if device is None:
                    await asyncio.sleep(15)
                    continue

                rssi = getattr(device, "rssi", None)
                if rssi is not None:
                    near = rssi >= threshold
                    if near != at_desk:
                        at_desk = near
                        self.bus.publish("presence/desk", {"present": near, "rssi": rssi})

                async with BleakClient(device) as client:
                    self._client = client
                    await client.start_notify(EVENTS_UUID, self._on_event)
                    log.info("wrist connected (%s)", device.address)
                    while client.is_connected:
                        await asyncio.sleep(2)
            except Exception as exc:  # noqa: BLE001
                log.debug("wrist loop: %s", exc)
            finally:
                self._client = None
            await asyncio.sleep(5)  # backoff, then rescan

    # -- IO -----------------------------------------------------------------
    def _on_event(self, _char, data: bytearray) -> None:
        kind = EVENT_NAMES.get(data[0] if data else 0, "tap")
        self.bus.publish("input/tap", {"site": "wrist", "kind": kind})

    def play(self, sig: Signal) -> None:
        if self.sim or self._client is None or self._loop is None:
            print(f"  [WRIST] ⟪{sig.name}⟫ {_render(sig.wrist)}")
            return
        import asyncio

        fut = asyncio.run_coroutine_threadsafe(
            self._client.write_gatt_char(PATTERN_UUID, encode(sig), response=False),
            self._loop,
        )
        try:
            fut.result(timeout=3)
        except Exception:  # noqa: BLE001
            log.warning("wrist write failed; pattern %s dropped", sig.name)


def _render(seq) -> str:
    return " ".join(f"·{s[1]}ms" if isinstance(s, tuple) else f"fx{s}" for s in seq)


# tiny self-check used by `python -m cadence signal`
if __name__ == "__main__":  # pragma: no cover
    from ..grammar import SIGNALS

    for s in SIGNALS.values():
        print(s.name, encode(s).hex(" "))
