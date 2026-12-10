"""Local model through the Ollama runtime shipped on the ISO. Never uses the network."""
from __future__ import annotations

from ._http import get_ok, post_json
from .base import Message, Provider, ProviderError


class LocalProvider(Provider):
    is_local = True

    def __init__(self, url: str, model: str):
        self.url = url.rstrip("/")
        self.model = model
        self.name = f"local:{model}"

    def available(self) -> bool:
        return get_ok(f"{self.url}/api/tags")

    def chat(self, messages: list[Message], system: str | None = None) -> str:
        msgs = ([{"role": "system", "content": system}] if system else []) + list(messages)
        data = post_json(f"{self.url}/api/chat", {"model": self.model, "messages": msgs, "stream": False})
        try:
            return data["message"]["content"]
        except (KeyError, TypeError) as e:
            raise ProviderError(f"unexpected local response: {data!r}"[:300]) from e
