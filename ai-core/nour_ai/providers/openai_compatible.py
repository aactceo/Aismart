"""Generic provider for the many cloud and on-premise services that expose a
chat-completions style endpoint (for non-Claude vendors)."""
from __future__ import annotations

import os

from ._http import post_json
from .base import Message, Provider, ProviderError


class OpenAICompatibleProvider(Provider):
    def __init__(self, spec):
        if not spec.base_url:
            raise ValueError(f"provider {spec.name}: base_url is required")
        self.name = spec.name
        self.model = spec.model
        self.base_url = spec.base_url.rstrip("/")
        self.api_key_env = spec.api_key_env

    def available(self) -> bool:
        return not self.api_key_env or bool(os.environ.get(self.api_key_env))

    def chat(self, messages: list[Message], system: str | None = None) -> str:
        headers = {}
        if self.api_key_env:
            key = os.environ.get(self.api_key_env)
            if not key:
                raise ProviderError(f"{self.name}: {self.api_key_env} is not set")
            headers["Authorization"] = f"Bearer {key}"
        msgs = ([{"role": "system", "content": system}] if system else []) + list(messages)
        data = post_json(f"{self.base_url}/chat/completions", {"model": self.model, "messages": msgs}, headers)
        try:
            return data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as e:
            raise ProviderError(f"{self.name}: unexpected response") from e
