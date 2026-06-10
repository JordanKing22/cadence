#!/usr/bin/env python3
"""Generate Cadence's three earcons as small WAVs — stdlib only, so the repo
ships no binary audio. Run: python3 scripts/make_earcons.py [outdir]

    cut.wav     two short high blips      (the moment of switching)
    recall.wav  rising low→high chirp     (a memory surfacing)
    wrap.wav    three descending tones    (the block closing)
"""
import math
import struct
import sys
import wave
from pathlib import Path

RATE = 22050


def tone(freq: float, ms: int, vol: float = 0.5) -> bytes:
    n = int(RATE * ms / 1000)
    out = bytearray()
    for i in range(n):
        env = min(1.0, i / (RATE * 0.005)) * (1.0 - i / n) ** 1.5  # attack + decay
        sample = vol * env * math.sin(2 * math.pi * freq * i / RATE)
        out += struct.pack("<h", int(sample * 32767))
    return bytes(out)


def silence(ms: int) -> bytes:
    return b"\x00\x00" * int(RATE * ms / 1000)


EARCONS = {
    "cut.wav": [(1318, 70), (None, 40), (1318, 70)],          # E6 · E6
    "recall.wav": [(523, 90), (None, 30), (1046, 150)],       # C5 → C6
    "wrap.wav": [(880, 110), (659, 110), (440, 170)],         # A5 E5 A4
}


def main() -> None:
    outdir = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("anchor/assets/earcons")
    outdir.mkdir(parents=True, exist_ok=True)
    for name, segments in EARCONS.items():
        pcm = b"".join(silence(ms) if f is None else tone(f, ms) for f, ms in segments)
        with wave.open(str(outdir / name), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(RATE)
            w.writeframes(pcm)
        print(f"wrote {outdir / name}")


if __name__ == "__main__":
    main()
