"""The common brain interface. Every AI provider (and the no-AI monkey) implements it,
so the rest of Bot Army never cares which model is thinking.

    brain = get_brain(BrainConfig(provider="gemini", model="..."), settings)
    session = brain.start(system_prompt, tools)
    turn = await session.send_user("Your task: ...")
    while turn.tool_calls:
        results = [run_tool(c) for c in turn.tool_calls]
        turn = await session.send_tool_results(results)
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any


class BrainError(Exception):
    """A provider call failed (bad key, no credits, network, refusal...)."""


@dataclass
class ToolSpec:
    name: str
    description: str
    parameters: dict  # JSON Schema (object)


@dataclass
class ToolCall:
    id: str
    name: str
    args: dict


@dataclass
class ToolResult:
    call: ToolCall
    content: str
    is_error: bool = False
    image_jpeg: bytes | None = None


@dataclass
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0

    def add(self, other: "Usage") -> None:
        self.input_tokens += other.input_tokens
        self.output_tokens += other.output_tokens
        self.cache_read_tokens += other.cache_read_tokens
        self.cache_write_tokens += other.cache_write_tokens

    @property
    def total(self) -> int:
        return self.input_tokens + self.output_tokens + self.cache_read_tokens + self.cache_write_tokens

    def as_dict(self) -> dict:
        return {"input_tokens": self.input_tokens, "output_tokens": self.output_tokens,
                "cache_read_tokens": self.cache_read_tokens, "cache_write_tokens": self.cache_write_tokens}


@dataclass
class Turn:
    text: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)
    usage: Usage = field(default_factory=Usage)
    stop: str = "end"  # end | tool_use | max_tokens | refusal


class BrainSession(ABC):
    @abstractmethod
    async def send_user(self, text: str) -> Turn: ...

    @abstractmethod
    async def send_tool_results(self, results: list[ToolResult], note: str | None = None) -> Turn: ...


class Brain(ABC):
    provider: str = "base"
    model: str = ""
    uses_ai: bool = True

    def __init__(self, price_in: float | None = None, price_out: float | None = None,
                 price_cache_read: float | None = None):
        self.price_in = price_in
        self.price_out = price_out
        self.price_cache_read = price_cache_read

    @abstractmethod
    def start(self, system: str, tools: list[ToolSpec], hints: dict[str, Any] | None = None) -> BrainSession: ...

    @abstractmethod
    async def complete_json(self, system: str, prompt: str, schema: dict) -> tuple[dict, Usage]: ...

    @abstractmethod
    async def complete_text(self, system: str, prompt: str) -> tuple[str, Usage]: ...

    def cost_usd(self, usage: Usage) -> float | None:
        """Estimated cost; None when the price of this model is unknown."""
        if self.price_in is None or self.price_out is None:
            return None
        cache_read = self.price_cache_read if self.price_cache_read is not None else self.price_in * 0.1
        return round((usage.input_tokens * self.price_in
                      + usage.cache_write_tokens * self.price_in * 1.25
                      + usage.cache_read_tokens * cache_read
                      + usage.output_tokens * self.price_out) / 1_000_000, 4)

    def describe(self) -> dict:
        return {"provider": self.provider, "model": self.model, "uses_ai": self.uses_ai}


def strict_schema(schema: dict) -> dict:
    """Make every object closed and every property required (what strict tool use needs)."""
    s = dict(schema)
    if s.get("type") == "object":
        props = {k: strict_schema(v) for k, v in s.get("properties", {}).items()}
        s["properties"] = props
        s["required"] = list(props)
        s["additionalProperties"] = False
    if s.get("type") == "array" and isinstance(s.get("items"), dict):
        s["items"] = strict_schema(s["items"])
    return s


def loose_schema(schema: dict) -> dict:
    """Drop keywords some providers reject (additionalProperties) while keeping the shape."""
    s = {k: v for k, v in schema.items() if k != "additionalProperties"}
    if "properties" in s:
        s["properties"] = {k: loose_schema(v) for k, v in s["properties"].items()}
    if isinstance(s.get("items"), dict):
        s["items"] = loose_schema(s["items"])
    return s
