"""LLM provider for the script-drafting stage (Bible §4 Stage 1).

Uses the official `anthropic` SDK (pip install anthropic) with credentials from the
environment (ANTHROPIC_API_KEY, or `ant auth login`). Server-side refusal fallbacks
are on, per the model guidance for claude-opus-5-5.
"""
from __future__ import annotations

from typing import Any

from ..util import PipelineError


class AnthropicLLM:
    name = "anthropic"

    def __init__(self, cfg: dict, client: Any = None):
        self.cfg = cfg
        self._client = client

    def _get_client(self) -> Any:
        if self._client is None:
            try:
                import anthropic
            except ImportError as e:
                raise PipelineError("llm provider needs `pip install anthropic`") from e
            self._client = anthropic.Anthropic()
        return self._client

    def complete(self, system: str, user: str) -> str:
        c = self._get_client()
        resp = c.beta.messages.create(
            model=self.cfg.get("model", "claude-opus-5-5"),
            max_tokens=int(self.cfg.get("max_tokens", 16000)),
            thinking={"type": "adaptive"},
            output_config={"effort": self.cfg.get("effort", "high")},
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            system=system,
            messages=[{"role": "user", "content": user}],
        )
        if getattr(resp, "stop_reason", None) == "refusal":
            raise PipelineError("the model declined this request (stop_reason=refusal) — soften or rephrase the outline")
        if getattr(resp, "stop_reason", None) == "max_tokens":
            raise PipelineError("draft was cut off at max_tokens — draft fewer beats per scene or raise llm.max_tokens")
        text = "".join(b.text for b in resp.content if getattr(b, "type", "") == "text")
        if not text.strip():
            raise PipelineError("model returned no text")
        return text
