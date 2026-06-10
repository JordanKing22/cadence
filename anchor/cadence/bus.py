"""Internal message bus.

Topics (the whole system speaks through these):
    signal/fire          {"name": "CUT", "payload": {...}}        grammar signals
    say                  {"text": "...", "whisper": bool}          TTS requests
    led                  {"directive": "arc", ...}                 ring directives
    input/tap            {"site": "wrist|desk", "kind": "tap|double|long"}
    input/ptt            {"text": "..."}                           transcribed capture
    presence/home        {"present": bool}
    presence/desk        {"present": bool, "rssi": int}
    agent/proposal       {"id": ..., "playbook": ..., "summary": ...}
    agent/reflow         {"minutes": 5, "reason": "five_more"}
    block/active         {"block": {...}} | {"block": null}

The default bus is in-process (zero deps). MQTT backend exists for
multi-process setups (e.g. console on a different host).
"""
from __future__ import annotations

import fnmatch
import logging
import threading
from collections import defaultdict
from typing import Any, Callable

log = logging.getLogger("cadence.bus")

Handler = Callable[[str, dict[str, Any]], None]


class LocalBus:
    """Thread-safe in-process pub/sub with '*' suffix wildcards."""

    def __init__(self) -> None:
        self._subs: dict[str, list[Handler]] = defaultdict(list)
        self._lock = threading.Lock()

    def subscribe(self, pattern: str, handler: Handler) -> None:
        with self._lock:
            self._subs[pattern].append(handler)

    def publish(self, topic: str, payload: dict[str, Any] | None = None) -> None:
        payload = payload or {}
        with self._lock:
            matched = [
                h
                for pattern, handlers in self._subs.items()
                for h in handlers
                if fnmatch.fnmatch(topic, pattern)
            ]
        for handler in matched:
            try:
                handler(topic, payload)
            except Exception:  # noqa: BLE001 - one bad handler must not stall the loop
                log.exception("handler failed for %s", topic)


class MqttBus(LocalBus):
    """Bridges the local bus onto MQTT under the 'cadence/' prefix."""

    def __init__(self, host: str = "localhost", port: int = 1883) -> None:
        super().__init__()
        import paho.mqtt.client as mqtt  # lazy: optional extra

        self._client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
        self._client.on_message = self._on_mqtt
        self._client.connect(host, port)
        self._client.subscribe("cadence/#")
        self._client.loop_start()

    def publish(self, topic: str, payload: dict[str, Any] | None = None) -> None:
        import json

        super().publish(topic, payload)
        self._client.publish(f"cadence/{topic}", json.dumps(payload or {}))

    def _on_mqtt(self, _client, _userdata, msg) -> None:
        import json

        topic = msg.topic.removeprefix("cadence/")
        try:
            payload = json.loads(msg.payload.decode() or "{}")
        except ValueError:
            payload = {"raw": msg.payload.decode(errors="replace")}
        # publish only locally to avoid an echo loop
        LocalBus.publish(self, topic, payload)


def make_bus(cfg) -> LocalBus:
    if cfg.get("bus.kind", "local") == "mqtt" and not cfg.sim:
        try:
            return MqttBus(cfg.get("bus.mqtt_host", "localhost"), int(cfg.get("bus.mqtt_port", 1883)))
        except Exception:  # noqa: BLE001
            log.warning("MQTT unavailable, falling back to in-process bus")
    return LocalBus()
