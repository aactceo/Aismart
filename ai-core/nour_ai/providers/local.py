"""Local model through the Ollama runtime shipped on the ISO. Never uses the network."""
from __future__ import annotations

import threading
from typing import Iterator

from ._http import get_ok, post_json, post_ndjson
from .base import Message, Provider, ProviderError

# Keep the model in memory between questions: loading it again costs far more than any answer.
KEEP_ALIVE = "2h"
# The context the assistant needs; a larger one costs memory and time on every request.
OPTIONS = {"num_ctx": 4096}
# Longest wait for the next piece of an answer (the first one includes loading the model from disk).
READ_TIMEOUT = 240


class LocalProvider(Provider):
    is_local = True

    def __init__(self, url: str, model: str):
        self.url = url.rstrip("/")
        self.model = model
        self.name = f"local:{model}"
        self._warming = threading.Lock()

    def available(self) -> bool:
        return get_ok(f"{self.url}/api/tags")

    def _body(self, messages: list[Message], system: str | None, stream: bool) -> dict:
        msgs = ([{"role": "system", "content": system}] if system else []) + list(messages)
        body = {"model": self.model, "messages": msgs, "stream": stream, "keep_alive": KEEP_ALIVE, "options": OPTIONS}
        if self.model.startswith("qwen3"):
            body["think"] = False  # answer directly: no hidden reasoning to wait for
        return body

    def chat(self, messages: list[Message], system: str | None = None) -> str:
        data = post_json(f"{self.url}/api/chat", self._body(messages, system, False), timeout=READ_TIMEOUT * 2)
        try:
            return data["message"]["content"]
        except (KeyError, TypeError) as e:
            raise ProviderError(f"unexpected local response: {data!r}"[:300]) from e

    def stream(self, messages: list[Message], system: str | None = None) -> Iterator[str]:
        for d in post_ndjson(f"{self.url}/api/chat", self._body(messages, system, True), timeout=READ_TIMEOUT):
            if d.get("error"):
                raise ProviderError(f"local model: {d['error']}")
            piece = (d.get("message") or {}).get("content", "")
            if piece:
                yield piece
            if d.get("done"):
                return

    def loaded(self) -> bool:
        """True when the model is already in memory, so an answer can start at once."""
        try:
            import json
            import urllib.request
            with urllib.request.urlopen(f"{self.url}/api/ps", timeout=2) as r:
                return any(m.get("name", "").split(":latest")[0] == self.model.split(":latest")[0]
                           or m.get("model") == self.model for m in json.loads(r.read()).get("models", []))
        except (OSError, ValueError):
            return False

    def warm(self) -> bool:
        """Load the model into memory ahead of the first question. Safe to call repeatedly."""
        if not self._warming.acquire(blocking=False):
            return False
        try:
            post_json(f"{self.url}/api/generate", {"model": self.model, "prompt": "", "keep_alive": KEEP_ALIVE},
                      timeout=READ_TIMEOUT * 2)
            return True
        except ProviderError:
            return False
        finally:
            self._warming.release()
