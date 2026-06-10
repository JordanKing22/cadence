"""The haptic grammar — Cadence's ten-word tactile vocabulary.

Design rules (docs/design-spec.md §3):
  * No pattern is reused for two meanings.
  * Urgency = cross-body synchrony (CUT fires wrist + desk at once).
  * Haptics carry CATEGORY; audio carries CONTENT; light is peripheral only.

Waveform integers index the DRV2605L's built-in ROM effect library
(TI DRV2605L datasheet, "Waveform Library Effects List", library 1-5).
The IDs below follow the common Adafruit/TI table — VERIFY ON SILICON
before you let muscle memory trust them:
    1  Strong Click 100%      2  Strong Click 60%     3  Strong Click 30%
    4  Sharp Click 100%       7  Soft Bump 100%       10 Double Click 100%
    14 Strong Buzz 100%       15 750 ms Alert 100%    16 1000 ms Alert 100%
    24 Sharp Tick 100%        82 Transition Ramp Down Long Smooth
A ("pause", ms) tuple inserts silence between effects.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional, Union

Step = Union[int, tuple]  # effect id | ("pause", ms)

P_SHORT = ("pause", 120)
P_BEAT = ("pause", 350)
P_LONG = ("pause", 600)


@dataclass(frozen=True)
class Signal:
    name: str
    meaning: str
    wrist: tuple[Step, ...] = ()
    desk: tuple[Step, ...] = ()
    earcon: Optional[str] = None      # wav name in audio.earcons_dir
    speaks_payload: bool = False      # TTS carries the content at fire time
    led: Optional[str] = None         # directive for the ring
    breaks_quiet_hours: bool = False


SIGNALS: dict[str, Signal] = {
    s.name: s
    for s in (
        Signal(
            "HORIZON", "a switch exists, ~10 min out",
            wrist=(15,),
        ),
        Signal(
            "APPROACH", "5 min out — two heartbeat pairs",
            wrist=(1, P_SHORT, 1, P_BEAT, 1, P_SHORT, 1),
        ),
        Signal(
            "BRINK", "1 min out — triple rising clicks",
            wrist=(3, P_SHORT, 2, P_SHORT, 1),
            led="amber",
        ),
        Signal(
            "CUT", "switch NOW — cross-body, impossible to misattribute",
            wrist=(4, P_SHORT, 4),
            desk=(14,),
            earcon="cut.wav",
            speaks_payload=True,          # the landing-strip sentence
            led="flash",
        ),
        Signal(
            "DRIFT", "you have overrun, unacknowledged",
            wrist=(24,),
            breaks_quiet_hours=True,
        ),
        Signal(
            "RECALL", "a memory is firing; audio has the payload",
            wrist=(15, P_SHORT, 4, P_SHORT, 4),   # long–short–short signature
            earcon="recall.wav",
            speaks_payload=True,
        ),
        Signal(
            "QUARTER", "25% of the current block has elapsed",
            desk=(7,),
        ),
        Signal(
            "WRAP", "block over — descending ramp",
            wrist=(82,),
            desk=(82,),
            earcon="wrap.wav",
            led="clear",
        ),
        Signal(
            "LAUNCH", "start ritual — 3·2·1 rising, then GO",
            wrist=(3, P_BEAT, 2, P_BEAT, 1, P_BEAT, 10),
        ),
        Signal(
            "OK", "acknowledged / received",
            wrist=(7,),
            desk=(7,),
        ),
    )
}


def sequence_ms(sig: Signal, site: str = "wrist") -> int:
    """Rough duration of a signal's pattern, for scheduling back-to-back fires."""
    total = 0
    for step in getattr(sig, site):
        total += step[1] if isinstance(step, tuple) else 180  # ~per ROM effect
    return total
