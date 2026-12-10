from .base import Provider, ProviderError, Message
from .local import LocalProvider
from .openai_compatible import OpenAICompatibleProvider

__all__ = ["Provider", "ProviderError", "Message", "LocalProvider", "OpenAICompatibleProvider", "build"]


def build(spec):
    """Create a cloud provider from a config.CloudProvider."""
    if spec.kind == "claude":
        from .claude import ClaudeProvider  # optional dependency
        return ClaudeProvider(spec)
    if spec.kind == "openai_compatible":
        return OpenAICompatibleProvider(spec)
    raise ValueError(f"unknown provider kind {spec.kind!r}")
