"""Desk tactile input: one button + rotary encoder (gpiozero).

Gestures → bus:
    press            input/tap   {"site": "desk", "kind": "tap"}        ACK
    double press     input/tap   {"kind": "double"}                      "five more"
    hold >= 0.8 s    push-to-talk: record while held, transcribe, publish input/ptt
    encoder turn     input/encoder {"delta": ±1}                         scrub/select

Sim mode runs a stdin loop so the demo is interactive on any machine:
    [Enter] = tap · 5 = double ("five more") · m <text> = speak a memo capture
"""
from __future__ import annotations

import logging
import threading
import time

log = logging.getLogger("cadence.buttons")


class DeskInputs:
    def __init__(self, cfg, bus, stt) -> None:
        self.cfg, self.bus, self.stt = cfg, bus, stt
        self.sim = cfg.sim
        self._last_press = 0.0

    def start(self) -> None:
        if self.sim:
            threading.Thread(target=self._stdin_loop, daemon=True, name="sim-input").start()
            return
        try:
            from gpiozero import Button, RotaryEncoder
        except Exception:  # noqa: BLE001
            log.warning("gpiozero unavailable; desk inputs in sim mode")
            self.sim = True
            return self.start()

        a, b = self.cfg.get("desk.encoder_pins", [17, 27])
        self._encoder = RotaryEncoder(a, b, wrap=False)
        self._encoder.when_rotated_clockwise = lambda: self._turn(+1)
        self._encoder.when_rotated_counter_clockwise = lambda: self._turn(-1)

        self._button = Button(self.cfg.get("desk.button_pin", 22), hold_time=0.8)
        self._button.when_held = self._ptt
        self._button.when_released = self._release

    # -- hardware handlers ------------------------------------------------
    def _turn(self, delta: int) -> None:
        self.bus.publish("input/encoder", {"delta": delta})

    def _release(self) -> None:
        if getattr(self._button, "was_held", False):
            self._button.was_held = False
            return
        now = time.monotonic()
        kind = "double" if now - self._last_press < 0.45 else "tap"
        self._last_press = now
        self.bus.publish("input/tap", {"site": "desk", "kind": kind})

    def _ptt(self) -> None:
        self._button.was_held = True
        text = self.stt.capture_while(lambda: self._button.is_pressed,
                                      max_s=int(self.cfg.get("desk.ptt_seconds_max", 15)))
        if text:
            self.bus.publish("input/ptt", {"text": text})

    # -- sim ----------------------------------------------------------------
    def _stdin_loop(self) -> None:
        print("  [INPUT] sim controls: [Enter]=ACK tap · 5=double · m <text>=voice memo · q=quit hint")
        while True:
            try:
                line = input()
            except (EOFError, KeyboardInterrupt):
                return
            line = line.strip()
            if line == "":
                self.bus.publish("input/tap", {"site": "desk", "kind": "tap"})
            elif line == "5":
                self.bus.publish("input/tap", {"site": "desk", "kind": "double"})
            elif line.startswith("m "):
                self.bus.publish("input/ptt", {"text": line[2:]})
            elif line == "q":
                print("  [INPUT] (Ctrl-C to stop)")
