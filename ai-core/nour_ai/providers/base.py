from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Iterator, TypedDict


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

    def stream(self, messages: list[Message], system: str | None = None) -> Iterator[str]:
        """Yield the reply in pieces as it is written. Providers that cannot stream answer in one piece."""
        yield self.chat(messages, system)

    def available(self) -> bool:
        return True
