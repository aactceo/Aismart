"""Claude through the official Anthropic SDK."""
from __future__ import annotations

import os

import anthropic

from .base import Message, Provider, ProviderError


class ClaudeProvider(Provider):
    def __init__(self, spec):
        self.name = spec.name
        self.model = spec.model or "claude-opus-5-5"
        self.api_key_env = spec.api_key_env or "ANTHROPIC_API_KEY"
        # An organization's AI gateway: it holds the real key, machines hold none.
        self.base_url = spec.base_url
        self._client: anthropic.Anthropic | None = None

    def available(self) -> bool:
        return bool(os.environ.get(self.api_key_env)) or bool(self.base_url)

    def _get_client(self) -> anthropic.Anthropic:
        if self._client is None:
            self._client = anthropic.Anthropic(api_key=os.environ.get(self.api_key_env) or "via-gateway",
                                               base_url=self.base_url)
        return self._client

    def _params(self, messages: list[Message], system: str | None) -> dict:
        return dict(
            model=self.model,
            max_tokens=16000,
            thinking={"type": "adaptive"},
            output_config={"effort": "medium"},
            # On a policy decline, the API re-runs the request on a suitable fallback model.
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            messages=list(messages),
            **({"system": system} if system else {}),
        )

    def stream(self, messages: list[Message], system: str | None = None):
        try:
            with self._get_client().beta.messages.stream(**self._params(messages, system)) as stream:
                got = False
                for text in stream.text_stream:
                    got = got or bool(text)
                    yield text
                final = stream.get_final_message()
        except anthropic.AuthenticationError as e:
            raise ProviderError("Claude: invalid API key") from e
        except anthropic.RateLimitError as e:
            raise ProviderError("Claude: rate limited, try again later") from e
        except anthropic.APIStatusError as e:
            raise ProviderError(f"Claude: API error {e.status_code}") from e
        except anthropic.APIConnectionError as e:
            raise ProviderError("Claude: network error") from e
        if final.stop_reason == "refusal" and not got:
            raise ProviderError("Claude declined this request")

    def chat(self, messages: list[Message], system: str | None = None) -> str:
        try:
            response = self._get_client().beta.messages.create(**self._params(messages, system))
        except anthropic.AuthenticationError as e:
            raise ProviderError("Claude: invalid API key") from e
        except anthropic.RateLimitError as e:
            raise ProviderError("Claude: rate limited, try again later") from e
        except anthropic.APIStatusError as e:
            raise ProviderError(f"Claude: API error {e.status_code}") from e
        except anthropic.APIConnectionError as e:
            raise ProviderError("Claude: network error") from e

        if response.stop_reason == "refusal":
            raise ProviderError("Claude declined this request")
        text = "".join(b.text for b in response.content if b.type == "text")
        if not text:
            raise ProviderError("Claude returned no text")
        return text
