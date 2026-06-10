"""Configuration: YAML file + env overrides, dotted-path access.

Search order: $CADENCE_CONFIG, ./config.yaml, ./config.example.yaml
(relative to the anchor/ directory). CADENCE_SIM=1 forces sim mode.
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import yaml

ANCHOR_DIR = Path(__file__).resolve().parent.parent


class Config:
    def __init__(self, data: dict[str, Any]):
        self._data = data

    def get(self, dotted: str, default: Any = None) -> Any:
        node: Any = self._data
        for part in dotted.split("."):
            if not isinstance(node, dict) or part not in node:
                return default
            node = node[part]
        return node

    def __getitem__(self, dotted: str) -> Any:
        val = self.get(dotted, _MISSING)
        if val is _MISSING:
            raise KeyError(dotted)
        return val

    @property
    def sim(self) -> bool:
        if os.environ.get("CADENCE_SIM", "") not in ("", "0", "false"):
            return True
        return bool(self.get("sim", False))

    @property
    def data(self) -> dict[str, Any]:
        return self._data


_MISSING = object()


def load(path: str | None = None, *, force_sim: bool = False) -> Config:
    candidates = []
    if path:
        candidates.append(Path(path))
    if os.environ.get("CADENCE_CONFIG"):
        candidates.append(Path(os.environ["CADENCE_CONFIG"]))
    candidates += [ANCHOR_DIR / "config.yaml", ANCHOR_DIR / "config.example.yaml"]

    for cand in candidates:
        if cand and cand.exists():
            data = yaml.safe_load(cand.read_text()) or {}
            break
    else:  # pragma: no cover - example config ships with the repo
        data = {}

    if force_sim:
        data["sim"] = True
    return Config(data)
