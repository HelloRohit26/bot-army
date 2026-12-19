"""Gemini brain (Google Gen AI SDK). Set GEMINI_API_KEY (or add it in Settings) and pick the
exact model ID; GET /api/providers/gemini/models lists the models your key can use."""

import asyncio
import importlib
import json
import random

from google import genai
from google.genai import errors, types

from botarmy.brains.base import (Brain, BrainError, BrainSession, ToolCall, ToolResult, ToolSpec,
                                 Turn, Usage, loose_schema)

REFUSAL_REASONS = {"SAFETY", "PROHIBITED_CONTENT", "BLOCKLIST", "SPII", "RECITATION", "IMAGE_SAFETY"}


def _network_errors() -> tuple:
    """The SDK can run on any of these HTTP libraries; each has its own 'connection failed' class."""
    found = [OSError, asyncio.TimeoutError]
    for module, name in (("aiohttp", "ClientError"), ("httpx", "TransportError"), ("httpx2", "TransportError")):
        try:
            found.append(getattr(importlib.import_module(module), name))
        except (ImportError, AttributeError):
            pass
    return tuple(found)


NETWORK_ERRORS = _network_errors()


def _usage(meta) -> Usage:
    if not meta:
        return Usage()
    cached = meta.cached_content_token_count or 0
    return Usage(input_tokens=max(0, (meta.prompt_token_count or 0) - cached),
                 output_tokens=(meta.candidates_token_count or 0) + (meta.thoughts_token_count or 0),
                 cache_read_tokens=cached)


class GeminiBrain(Brain):
    provider = "gemini"
    retry_waits: tuple = (2, 4, 8, 16, 30, 30)  # seconds between tries

    def __init__(self, model: str, api_key: str | None = None, temperature: float | None = None,
                 max_output_tokens: int = 16000, client=None, price_in=None, price_out=None):
        super().__init__(price_in, price_out)
        if not model:
            raise BrainError("Gemini: no model selected. Set the Gemini model ID in Settings "
                             "(GET /api/providers/gemini/models lists the ones your key can use).")
        self.model = model
        self.temperature = temperature
        self.max_tokens = max_output_tokens
        try:
            self.client = client or (genai.Client(api_key=api_key) if api_key else genai.Client())
        except ValueError as e:  # no key in settings or env
            raise BrainError("Gemini: API key missing. Set GEMINI_API_KEY or add it in Settings.") from e

    def config(self, **extra) -> types.GenerateContentConfig:
        return types.GenerateContentConfig(temperature=self.temperature, max_output_tokens=self.max_tokens, **extra)

    async def generate(self, contents, config) -> types.GenerateContentResponse:
        """One request. When Google is busy, wait and try again for about a minute and a half:
        a bot that is halfway through a task should not lose it to a short spike."""
        waits = iter(self.retry_waits)
        while True:
            try:
                return await self.client.aio.models.generate_content(model=self.model, contents=contents, config=config)
            except errors.APIError as e:
                out_for_today = e.code == 429 and "perday" in str(e).lower()  # waiting cannot fix a daily quota
                wait = next(waits, None) if e.code in (429, 500, 502, 503, 504) and not out_for_today else None
                if wait is None:
                    raise self._explain(e, out_for_today) from e
            except NETWORK_ERRORS as e:
                wait = next(waits, None)
                if wait is None:
                    raise BrainError("Gemini: could not reach the API (network).") from e
            await asyncio.sleep(wait * random.uniform(0.8, 1.2))  # spread out, so bots don't all return at once

    def _explain(self, e: errors.APIError, out_for_today: bool) -> BrainError:
        if e.code in (401, 403):
            return BrainError("Gemini: API key missing, invalid or without access to this model.")
        if e.code == 404:
            return BrainError(f"Gemini: model '{self.model}' not found.")
        if out_for_today:
            return BrainError("Gemini: today's quota for this model is used up. Try another model, or again tomorrow.")
        if e.code == 429:
            return BrainError("Gemini: rate limited / quota exceeded. Lower 'parallel' or check your quota.")
        if e.code == 503:
            return BrainError(f"Gemini: '{self.model}' stayed overloaded even after waiting. Try again later or pick another model.")
        return BrainError(f"Gemini API error {e.code}: {e.message}")

    def start(self, system: str, tools: list[ToolSpec], hints=None) -> BrainSession:
        return GeminiSession(self, system, tools)

    async def complete_json(self, system: str, prompt: str, schema: dict) -> tuple[dict, Usage]:
        cfg = self.config(system_instruction=system, response_mime_type="application/json",
                          response_json_schema=loose_schema(schema))
        resp = await self.generate(prompt, cfg)
        _raise_if_blocked(resp)
        try:
            return json.loads(resp.text or ""), _usage(resp.usage_metadata)
        except json.JSONDecodeError as e:
            raise BrainError("Gemini returned invalid JSON.") from e

    async def complete_text(self, system: str, prompt: str) -> tuple[str, Usage]:
        resp = await self.generate(prompt, self.config(system_instruction=system))
        _raise_if_blocked(resp)
        return (resp.text or "").strip(), _usage(resp.usage_metadata)


def _raise_if_blocked(resp) -> None:
    if not resp.candidates:
        raise BrainError("Gemini blocked this request.")
    reason = resp.candidates[0].finish_reason
    if reason is not None and getattr(reason, "value", str(reason)) in REFUSAL_REASONS:
        raise BrainError(f"Gemini blocked this request ({reason.value}).")


class GeminiSession(BrainSession):
    def __init__(self, brain: GeminiBrain, system: str, tools: list[ToolSpec]):
        self.brain = brain
        decls = [types.FunctionDeclaration(name=t.name, description=t.description,
                                           parameters_json_schema=loose_schema(t.parameters)) for t in tools]
        self.cfg = brain.config(
            system_instruction=system,
            tools=[types.Tool(function_declarations=decls)],
            automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
        )
        self.history: list[types.Content] = []
        self._n = 0

    async def _step(self) -> Turn:
        resp = await self.brain.generate(self.history, self.cfg)
        turn = Turn(usage=_usage(resp.usage_metadata))
        if not resp.candidates:
            turn.stop = "refusal"
            return turn
        cand = resp.candidates[0]
        if cand.content:
            # Append the model's content unchanged (keeps thought signatures valid).
            self.history.append(cand.content)
            for part in cand.content.parts or []:
                if part.text and not part.thought:
                    turn.text += part.text
                if part.function_call:
                    self._n += 1
                    fc = part.function_call
                    turn.tool_calls.append(ToolCall(id=fc.id or f"gemini_call_{self._n}", name=fc.name,
                                                    args=dict(fc.args or {})))
        reason = getattr(cand.finish_reason, "value", None)
        if reason in REFUSAL_REASONS:
            turn.stop = "refusal"
        elif reason == "MAX_TOKENS":
            turn.stop = "max_tokens"
        elif turn.tool_calls:
            turn.stop = "tool_use"
        return turn

    async def send_user(self, text: str) -> Turn:
        self.history.append(types.Content(role="user", parts=[types.Part.from_text(text=text)]))
        return await self._step()

    async def send_tool_results(self, results: list[ToolResult], note: str | None = None) -> Turn:
        parts: list[types.Part] = []
        for r in results:
            payload = {"error": r.content} if r.is_error else {"result": r.content}
            call_id = None if r.call.id.startswith("gemini_call_") else r.call.id
            parts.append(types.Part.from_function_response(name=r.call.name, response=payload, id=call_id))
        for r in results:
            if r.image_jpeg:
                parts.append(types.Part.from_bytes(data=r.image_jpeg, mime_type="image/jpeg"))
        if note:
            parts.append(types.Part.from_text(text=note))
        self.history.append(types.Content(role="user", parts=parts))
        return await self._step()


async def list_models(api_key: str | None = None) -> list[dict]:
    client = genai.Client(api_key=api_key) if api_key else genai.Client()
    out = []
    pager = await client.aio.models.list()
    async for m in pager:
        actions = m.supported_actions or []
        if "generateContent" in actions:
            out.append({"id": (m.name or "").removeprefix("models/"), "name": m.display_name,
                        "input_token_limit": m.input_token_limit})
    return out
