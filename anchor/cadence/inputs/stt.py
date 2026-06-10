"""Local STT: arecord while the button is held, then faster-whisper.

Privacy contract: audio is captured to a tmpfile, transcribed on-device,
and deleted. Nothing leaves the Pi — including when a cloud LLM is enabled
for text decomposition.
"""
from __future__ import annotations

import logging
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Callable

log = logging.getLogger("cadence.stt")


class Stt:
    def __init__(self, cfg) -> None:
        self.sim = cfg.sim
        self.model_size = cfg.get("audio.stt_model", "small")
        self.mic = cfg.get("audio.mic_device", "default")
        self._model = None

    def _load(self):
        if self._model is None:
            from faster_whisper import WhisperModel  # lazy: heavy import

            self._model = WhisperModel(self.model_size, device="cpu", compute_type="int8")
        return self._model

    def capture_while(self, held: Callable[[], bool], max_s: int = 15) -> str:
        """Record from the mic while `held()` is true, then transcribe."""
        if self.sim:
            return ""  # sim path uses the stdin 'm <text>' shortcut instead
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as f:
            wav = Path(f.name)
        proc = subprocess.Popen(
            ["arecord", "-D", self.mic, "-f", "S16_LE", "-r", "16000", "-c", "1",
             "-d", str(max_s), str(wav)],
            stderr=subprocess.DEVNULL,
        )
        try:
            while held() and proc.poll() is None:
                time.sleep(0.05)
        finally:
            if proc.poll() is None:
                proc.terminate()
                proc.wait(timeout=2)
        try:
            segments, _info = self._load().transcribe(str(wav), language="en", vad_filter=True)
            text = " ".join(s.text.strip() for s in segments).strip()
            log.info("ptt: %r", text)
            return text
        except Exception:  # noqa: BLE001
            log.exception("transcription failed")
            return ""
        finally:
            wav.unlink(missing_ok=True)
