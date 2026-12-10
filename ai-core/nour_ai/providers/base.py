from __future__ import annotations

from abc import ABC, abstractmethod
from typing import TypedDict


class Message(TypedDict):
    role: str      # "user" or "assistant"
    content: str


class ProviderError(RuntimeError):
    pass


class Provider(ABC):
    name: str
    is_local: bool = False

    @abstractmethod
    def chat(self, messages: list[Message], system: str | None = None) -> str:
        """Return the assistant's reply text. Raise ProviderError on failure."""

    def available(self) -> bool:
        return True
