"""Pick a brain from a BrainConfig + settings."""

import os

from botarmy.brains.base import Brain, BrainError, ToolCall, ToolResult, ToolSpec, Turn, Usage  # noqa: F401
from botarmy.models import BrainConfig

# Listed here, not in claude.py, so the settings page does not have to load the SDK (it takes seconds).
CLAUDE_MODELS = ["claude-opus-5-5", "claude-sonnet-5-5", "claude-haiku-5-5", "claude-fable-5-2"]

PROVIDERS = {
    "claude": {"label": "Claude (Anthropic)", "uses_ai": True, "key_env": "ANTHROPIC_API_KEY"},
    "gemini": {"label": "Gemini (Google)", "uses_ai": True, "key_env": "GEMINI_API_KEY"},
    "monkey": {"label": "Monkey (no AI, free)", "uses_ai": False, "key_env": None},
}


def get_brain(cfg: BrainConfig, settings: dict, seed: int | None = None) -> Brain:
    if cfg.provider == "claude":
        from botarmy.brains.claude import ClaudeBrain

        return ClaudeBrain(
            model=cfg.model or settings.get("claude_model") or "claude-opus-5-5",
            api_key=settings.get("anthropic_api_key") or None,
            effort=cfg.effort or settings.get("claude_effort") or None,
            max_output_tokens=cfg.max_output_tokens,
            price_in=cfg.price_input_per_mtok, price_out=cfg.price_output_per_mtok,
        )
    if cfg.provider == "gemini":
        from botarmy.brains.gemini import GeminiBrain

        model = cfg.model or settings.get("gemini_model") or os.getenv("BOTARMY_GEMINI_MODEL", "")
        pricing = (settings.get("pricing") or {}).get(model, {})
        return GeminiBrain(
            model=model,
            api_key=settings.get("gemini_api_key") or None,
            temperature=cfg.temperature,
            max_output_tokens=cfg.max_output_tokens,
            price_in=cfg.price_input_per_mtok if cfg.price_input_per_mtok is not None else pricing.get("input"),
            price_out=cfg.price_output_per_mtok if cfg.price_output_per_mtok is not None else pricing.get("output"),
        )
    if cfg.provider == "monkey":
        from botarmy.brains.monkey import MonkeyBrain

        return MonkeyBrain(seed=seed)
    raise BrainError(f"Unknown provider: {cfg.provider}")


def key_configured(provider: str, settings: dict) -> bool:
    if provider == "claude":
        return bool(settings.get("anthropic_api_key") or os.getenv("ANTHROPIC_API_KEY") or os.getenv("ANTHROPIC_AUTH_TOKEN"))
    if provider == "gemini":
        return bool(settings.get("gemini_api_key") or os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY"))
    return True
