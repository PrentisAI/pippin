"""Multi-provider LLM abstraction layer for Pippin.

Provides a unified async interface across Anthropic (Claude), OpenAI (GPT),
Google (Gemini), and DeepSeek models.  The :class:`LLMRouter` maps each
:class:`~pippin.config.PipelineStage` to the correct provider and model
so that agents never instantiate providers directly.
"""

from __future__ import annotations

from pippin.llm.base import (
    LLMAuthenticationError,
    LLMError,
    LLMProvider,
    LLMRateLimitError,
    LLMResponse,
    LLMResponseParseError,
    LLMTimeoutError,
    Message,
    MessageRole,
    TokenUsage,
    UsageTracker,
)
from pippin.llm.mock import MockProvider
from pippin.llm.router import LLMRouter

__all__ = [
    "LLMProvider",
    "LLMResponse",
    "LLMRouter",
    "Message",
    "MessageRole",
    "MockProvider",
    "TokenUsage",
    "UsageTracker",
    "LLMError",
    "LLMAuthenticationError",
    "LLMRateLimitError",
    "LLMTimeoutError",
    "LLMResponseParseError",
]
