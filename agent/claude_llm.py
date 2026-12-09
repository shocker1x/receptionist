"""Claude as the LLM, through LiveKit's Anthropic plugin.

Two things the stock plugin (livekit-plugins-anthropic 1.9.1) doesn't do for current Claude models:

1. Thinking. Claude Haiku 5.5 runs adaptive thinking at "medium" effort by default, which adds
   time to first token. A receptionist doesn't need it, so we turn it off (or pick the lowest
   setting the model accepts) on every request.
2. Prefill. Claude 4.6+ models reject a conversation that ends on an assistant turn. The plugin
   only knows this for the 4.6 models, so we widen its check to every Claude model; for older
   models the extra "." user turn it appends is harmless.
"""

from __future__ import annotations

from typing import Any

from livekit.agents.types import NOT_GIVEN, NotGivenOr
from livekit.agents.utils import is_given
from livekit.plugins import anthropic as lk_anthropic
from livekit.plugins.anthropic import llm as _plugin_llm

_plugin_llm._NO_PREFILL_PATTERNS = ("claude-",)


def _thinking_kwargs(model: str, thinking: str) -> dict[str, Any]:
    """Request fields for CLAUDE_THINKING = off | low | medium | high | default."""
    if thinking == "default":
        return {}
    if thinking != "off":
        return {"output_config": {"effort": thinking}}
    # "off": each family spells it differently, and some can't turn it off at all.
    if model.startswith("claude-opus-5-5"):
        return {"output_config": {"effort": "low"}}  # thinking can't be disabled; low is closest
    if model.startswith("claude-sonnet-5-5"):
        return {"thinking": {"type": "between_tools"}}
    return {"thinking": {"type": "disabled"}}  # Haiku 5.5 / older models


class ClaudeLLM(lk_anthropic.LLM):
    def __init__(self, *, model: str, thinking: str = "off", **kwargs: Any) -> None:
        # caching="ephemeral" marks the system prompt, tools and history for prompt caching.
        kwargs.setdefault("caching", "ephemeral")
        kwargs.setdefault("max_tokens", 512)  # voice replies are a sentence or two
        super().__init__(model=model, **kwargs)
        self._thinking = _thinking_kwargs(model, thinking)

    def chat(self, *, extra_kwargs: NotGivenOr[dict[str, Any]] = NOT_GIVEN, **kwargs: Any):
        merged = dict(self._thinking)
        if is_given(extra_kwargs):
            merged.update(extra_kwargs)
        return super().chat(extra_kwargs=merged, **kwargs)
