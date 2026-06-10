"""Voice: Piper TTS + procedural earcons. Audio carries CONTENT (split-channel rule).

Sim mode prints. On the Pi, Piper streams raw PCM into aplay; earcons are
small wavs generated locally by scripts/make_earcons.py (stdlib sine blips —
no binary assets in the repo).
"""
from __future__ import annotations

import logging
import shutil
import subprocess
from pathlib import Path

from ..config import ANCHOR_DIR

log = logging.getLogger("cadence.voice")


class Voice:
    def __init__(self, cfg) -> None:
        self.sim = cfg.sim
        self.voice_model = cfg.get("audio.piper_voice", "en_US-lessac-medium")
        self.earcons_dir = ANCHOR_DIR / cfg.get("audio.earcons_dir", "assets/earcons")
        self._piper = shutil.which("piper")
        self._aplay = shutil.which("aplay")
        if not self.sim and not (self._piper and self._aplay):
            log.warning("piper/aplay missing; voice in sim mode")
            self.sim = True
        if not self.sim:
            self._ensure_earcons()

    def say(self, text: str, whisper: bool = False) -> None:
        if not text:
            return
        if self.sim:
            mark = "(whisper)" if whisper else "(voice)  "
            print(f"  [VOICE] {mark} “{text}”")
            return
        try:
            piper = subprocess.Popen(
                [self._piper, "--model", self.voice_model, "--output-raw"],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            )
            aplay = subprocess.Popen(
                [self._aplay, "-r", "22050", "-f", "S16_LE", "-t", "raw", "-q", "-"],
                stdin=piper.stdout,
            )
            piper.stdin.write(text.encode())
            piper.stdin.close()
            aplay.wait(timeout=60)
        except Exception:  # noqa: BLE001
            log.exception("TTS failed for %r", text)

    def earcon(self, name: str) -> None:
        if self.sim:
            print(f"  [VOICE] ♪ {name}")
            return
        wav = self.earcons_dir / name
        if wav.exists():
            subprocess.Popen([self._aplay, "-q", str(wav)])

    def _ensure_earcons(self) -> None:
        if not any(self.earcons_dir.glob("*.wav")):
            script = ANCHOR_DIR.parent / "scripts" / "make_earcons.py"
            if script.exists():
                subprocess.run(["python3", str(script), str(self.earcons_dir)], check=False)
