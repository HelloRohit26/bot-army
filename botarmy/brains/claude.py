"""Claude brain (Anthropic API)."""

import base64
import json

import anthropic

from botarmy.brains.base import (Brain, BrainError, BrainSession, ToolResult, ToolSpec, Turn,
                                 ToolCall, Usage, strict_schema)

FALLBACK_BETA = "server-side-fallback-2026-07-01"
# Models that accept server-side refusal fallbacks (a declined step is retried on a fallback model).
FALLBACK_MODELS = {"claude-opus-5-5", "claude-opus-5", "claude-sonnet-5-5", "claude-fable-5-2", "claude-fable-5-1"}

# USD per 1M tokens: (input, output, cache read). Estimates for the cost meter.
PRICES = {
    "claude-opus-5-5": (4.0, 20.0, 0.20),
    "claude-sonnet-5-5": (2.0, 10.0, 0.10),
    "claude-haiku-5-5": (0.10, 0.50, None),
    "claude-fable-5-2": (8.0, 40.0, 0.20),
    "claude-opus-5": (5.0, 25.0, None),
    "claude-sonnet-5": (2.0, 10.0, None),
}


def _usage(u) -> Usage:
    return Usage(input_tokens=u.input_tokens or 0, output_tokens=u.output_tokens or 0,
                 cache_read_tokens=getattr(u, "cache_read_input_tokens", 0) or 0,
                 cache_write_tokens=getattr(u, "cache_creation_input_tokens", 0) or 0)


class ClaudeBrain(Brain):
    provider = "claude"

    def __init__(self, model: str, api_key: str | None = None, effort: str | None = "medium",
                 max_output_tokens: int = 16000, client=None, price_in=None, price_out=None):
        known = PRICES.get(model, (None, None, None))
        super().__init__(price_in if price_in is not None else known[0],
                         price_out if price_out is not None else known[1], known[2])
        self.model = model
        self.effort = effort
        self.max_tokens = max_output_tokens
        try:
            self.client = client or (anthropic.AsyncAnthropic(api_key=api_key) if api_key else anthropic.AsyncAnthropic())
        except anthropic.AnthropicError as e:
            raise BrainError("Claude: no credentials. Set ANTHROPIC_API_KEY or add the key in Settings.") from e

    def _extra(self) -> dict:
        kw: dict = {}
        if self.effort:
            kw["output_config"] = {"effort": self.effort}
        if self.model in FALLBACK_MODELS:
            kw["betas"] = [FALLBACK_BETA]
            kw["fallbacks"] = "default"
        return kw

    async def _create(self, **kwargs):
        try:
            return await self.client.beta.messages.create(model=self.model, max_tokens=self.max_tokens, **kwargs)
        except anthropic.AuthenticationError as e:
            raise BrainError("Claude: API key missing or invalid. Set ANTHROPIC_API_KEY or add it in Settings.") from e
        except anthropic.PermissionDeniedError as e:
            raise BrainError(f"Claude: permission denied ({e.message}).") from e
        except anthropic.NotFoundError as e:
            raise BrainError(f"Claude: model '{self.model}' not found.") from e
        except anthropic.RateLimitError as e:
            raise BrainError("Claude: rate limited even after retries. Lower 'parallel' or try later.") from e
        except anthropic.BadRequestError as e:
            raise BrainError(f"Claude: bad request ({e.message}).") from e
        except anthropic.APIStatusError as e:
            raise BrainError(f"Claude API error {e.status_code}: {e.message}") from e
        except anthropic.APIConnectionError as e:
            raise BrainError("Claude: could not reach the API (network).") from e
        except anthropic.AnthropicError as e:
            raise BrainError(f"Claude: {e}") from e

    def start(self, system: str, tools: list[ToolSpec], hints=None) -> BrainSession:
        return ClaudeSession(self, system, tools)

    async def complete_json(self, system: str, prompt: str, schema: dict) -> tuple[dict, Usage]:
        kw = self._extra()
        kw["output_config"] = {**kw.get("output_config", {}),
                               "format": {"type": "json_schema", "schema": strict_schema(schema)}}
        resp = await self._create(system=system, messages=[{"role": "user", "content": prompt}], **kw)
        if resp.stop_reason == "refusal":
            raise BrainError("Claude declined this request.")
        text = "".join(b.text for b in resp.content if b.type == "text")
        try:
            return json.loads(text), _usage(resp.usage)
        except json.JSONDecodeError as e:
            raise BrainError(f"Claude returned invalid JSON (stop: {resp.stop_reason}).") from e

    async def complete_text(self, system: str, prompt: str) -> tuple[str, Usage]:
        resp = await self._create(system=system, messages=[{"role": "user", "content": prompt}], **self._extra())
        if resp.stop_reason == "refusal":
            raise BrainError("Claude declined this request.")
        return "".join(b.text for b in resp.content if b.type == "text").strip(), _usage(resp.usage)


class ClaudeSession(BrainSession):
    def __init__(self, brain: ClaudeBrain, system: str, tools: list[ToolSpec]):
        self.brain = brain
        self.system = system
        self.tools = [{"name": t.name, "description": t.description,
                       "input_schema": strict_schema(t.parameters), "strict": True} for t in tools]
        self.messages: list[dict] = []

    async def _step(self) -> Turn:
        resp = await self.brain._create(
            system=self.system, tools=self.tools, messages=self.messages,
            cache_control={"type": "ephemeral"},  # history is re-sent every step: cache it
            **self.brain._extra())
        # Keep the full content (thinking blocks included) so the next turn stays valid.
        self.messages.append({"role": "assistant", "content": resp.content})
        turn = Turn(usage=_usage(resp.usage))
        for block in resp.content:
            if block.type == "text":
                turn.text += block.text
            elif block.type == "tool_use":
                turn.tool_calls.append(ToolCall(id=block.id, name=block.name, args=dict(block.input or {})))
        turn.stop = {"tool_use": "tool_use", "max_tokens": "max_tokens", "refusal": "refusal"}.get(resp.stop_reason, "end")
        return turn

    async def send_user(self, text: str) -> Turn:
        self.messages.append({"role": "user", "content": text})
        return await self._step()

    async def send_tool_results(self, results: list[ToolResult], note: str | None = None) -> Turn:
        blocks: list[dict] = []
        for r in results:
            content: list[dict] = [{"type": "text", "text": r.content or "(empty)"}]
            if r.image_jpeg:
                content.append({"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                                            "data": base64.standard_b64encode(r.image_jpeg).decode()}})
            blocks.append({"type": "tool_result", "tool_use_id": r.call.id, "content": content, "is_error": r.is_error})
        if note:
            blocks.append({"type": "text", "text": note})
        self.messages.append({"role": "user", "content": blocks})
        return await self._step()
