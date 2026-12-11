"""Chooses where each request runs: on this machine or in a cloud service."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Iterator

from .providers.base import Message, Provider, ProviderError

SYSTEM_PROMPT = (
    "You are Nour, the assistant built into the Nour operating system. "
    "Answer in the user's language (Arabic or English). Be concise and practical."
)


@dataclass
class Answer:
    text: str
    provider: str
    local: bool


class Router:
    def __init__(self, mode: str, local: Provider, cloud: list[Provider], is_online: Callable[[], bool],
                 force_private: bool = False, on_answer: Callable[[Answer], None] | None = None):
        self.mode = mode
        self.force_private = force_private  # organization policy: nothing leaves the machine
        self.on_answer = on_answer          # audit hook
        self.local = local
        self.cloud = cloud
        self.is_online = is_online

    def candidates(self, private: bool = False, prefer: str | None = None) -> list[Provider]:
        """Ordered list of providers to try. private=True never leaves the machine."""
        if private or self.force_private or self.mode == "offline_only":
            return [self.local]
        cloud = [p for p in self.cloud if p.available()]
        if prefer:
            cloud = [p for p in cloud if p.name == prefer] + [p for p in cloud if p.name != prefer]
        if not cloud or not self.is_online():
            return [self.local]
        if self.mode == "prefer_cloud" or prefer:
            return cloud + [self.local]
        return [self.local] + cloud

    def ask(self, messages: list[Message], private: bool = False, prefer: str | None = None) -> Answer:
        errors = []
        for provider in self.candidates(private, prefer):
            try:
                answer = Answer(provider.chat(messages, SYSTEM_PROMPT), provider.name, provider.is_local)
                if self.on_answer:
                    self.on_answer(answer)
                return answer
            except ProviderError as e:
                errors.append(f"{provider.name}: {e}")
        raise ProviderError("no provider could answer: " + "; ".join(errors))

    def ask_stream(self, messages: list[Message], private: bool = False, prefer: str | None = None,
                   system: str | None = None) -> Iterator[dict]:
        """Yield {"provider", "local"} once a provider starts answering, then {"text": piece} as it writes.
        If a provider fails before its first piece, the next one is tried; after that the error is raised."""
        errors = []
        for provider in self.candidates(private, prefer):
            pieces: list[str] = []
            try:
                for piece in provider.stream(messages, system or SYSTEM_PROMPT):
                    if not pieces:
                        yield {"provider": provider.name, "local": provider.is_local}
                    pieces.append(piece)
                    yield {"text": piece}
            except ProviderError as e:
                if pieces:
                    raise
                errors.append(f"{provider.name}: {e}")
                continue
            if not pieces:
                errors.append(f"{provider.name}: empty answer")
                continue
            if self.on_answer:
                self.on_answer(Answer("".join(pieces), provider.name, provider.is_local))
            return
        raise ProviderError("no provider could answer: " + "; ".join(errors))
