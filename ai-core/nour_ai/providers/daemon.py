"""Reaches a cloud provider through the system service (nour-aid). User programs cannot read the
cloud API keys (root-only), so they send cloud requests through the service, which holds them."""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.request

from ._http import post_json
from .base import Message, Provider, ProviderError


class DaemonCloudProvider(Provider):
    is_local = False

    def __init__(self, name: str, api_listen: str, cache_seconds: float = 30):
        self.name = name
        self.base = f"http://{api_listen}"
        self._cache = (0.0, False)
        self._ttl = cache_seconds

    def available(self) -> bool:
        checked, ready = self._cache
        if time.monotonic() - checked < self._ttl:
            return ready
        try:
            with urllib.request.urlopen(f"{self.base}/status", timeout=2) as r:
                status = json.loads(r.read())
            ready = any(p["name"] == self.name and p["ready"] for p in status.get("cloud", []))
        except (urllib.error.URLError, OSError, ValueError, KeyError):
            ready = False
        self._cache = (time.monotonic(), ready)
        return ready

    def chat(self, messages: list[Message], system: str | None = None) -> str:
        data = post_json(f"{self.base}/ask", {"messages": list(messages), "provider": self.name, "private": False})
        if "text" not in data:
            raise ProviderError(data.get("error", "no answer from the Nour service"))
        return data["text"]
