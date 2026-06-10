"""LLM adapters. Local-first: Ollama by default; the Anthropic API is opt-in
(set ANTHROPIC_API_KEY and llm.provider: anthropic) and receives TEXT ONLY —
audio never leaves the device. Current API model strings:
https://docs.claude.com/en/api/overview

NullLLM keeps the whole agent functional with no model installed: captures
become single atoms instead of decomposed plans.
"""
from __future__ import annotations

import json
import logging
import os
import re
from typing import Any

import httpx

log = logging.getLogger("cadence.llm")

_FENCE = re.compile(r"^```(?:json)?|```$", re.M)


def _parse_json(text: str) -> Any:
    return json.loads(_FENCE.sub("", text).strip())


class NullLLM:
    name = "null"

    def complete(self, system: str, user: str) -> str:  # noqa: ARG002
        return ""

    def json(self, system: str, user: str) -> Any:  # noqa: ARG002
        return None


class OllamaLLM(NullLLM):
    name = "ollama"

    def __init__(self, url: str, model: str) -> None:
        self.url, self.model = url.rstrip("/"), model

    def complete(self, system: str, user: str) -> str:
        r = httpx.post(f"{self.url}/api/chat", timeout=120, json={
            "model": self.model, "stream": False,
            "messages": [{"role": "system", "content": system},
                         {"role": "user", "content": user}],
        })
        r.raise_for_status()
        return r.json()["message"]["content"]

    def json(self, system: str, user: str) -> Any:
        return _parse_json(self.complete(system + " Respond with JSON only.", user))


class AnthropicLLM(NullLLM):
    name = "anthropic"

    def __init__(self, model: str) -> None:
        self.model = model
        self.key = os.environ["ANTHROPIC_API_KEY"]

    def complete(self, system: str, user: str) -> str:
        r = httpx.post(
            "https://api.anthropic.com/v1/messages", timeout=60,
            headers={"x-api-key": self.key, "anthropic-version": "2023-06-01",
                     "content-type": "application/json"},
            json={"model": self.model, "max_tokens": 1024, "system": system,
                  "messages": [{"role": "user", "content": user}]},
        )
        r.raise_for_status()
        return "".join(b.get("text", "") for b in r.json()["content"])

    def json(self, system: str, user: str) -> Any:
        return _parse_json(self.complete(
            system + " Respond with JSON only — no prose, no code fences.", user))


def make_llm(cfg):
    provider = cfg.get("llm.provider", "ollama")
    if provider == "anthropic" and os.environ.get("ANTHROPIC_API_KEY"):
        return AnthropicLLM(cfg.get("llm.anthropic_model", "claude-sonnet-4-6"))
    if provider == "ollama":
        url = cfg.get("llm.ollama_url", "http://localhost:11434")
        try:
            httpx.get(f"{url}/api/tags", timeout=2).raise_for_status()
            return OllamaLLM(url, cfg.get("llm.ollama_model", "qwen2.5:7b"))
        except Exception:  # noqa: BLE001
            log.warning("Ollama unreachable at %s; agent in heuristic mode", url)
    return NullLLM()
