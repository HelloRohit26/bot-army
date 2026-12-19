"""Paths, limits and constants. Runtime settings (API keys, defaults) live in the database."""

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.getenv("BOTARMY_DATA_DIR", ROOT / "data"))
DB_PATH = DATA_DIR / "botarmy.db"
ARTIFACTS_DIR = DATA_DIR / "artifacts"
DEMO_SITE_DIR = ROOT / "demo_site"

# Every request the bots make carries these, so site owners can filter bot traffic.
BOT_UA_TAG = "BotArmy-Tester/1.0 (+synthetic test traffic)"
BOT_HEADER = "X-Bot-Army"

# Hard caps: protect the user's servers and wallet. Settings can lower, never raise, these.
HARD_LIMITS = {
    "max_smart_bots": 500,
    "max_parallel_browsers": 25,
    "max_steps": 150,
    "max_load_users": 50_000,
    "max_load_workers": 16,
    "max_load_duration_s": 6 * 3600,
    "max_chat_cases": 2000,
}

# Defaults the settings page can change.
DEFAULT_SETTINGS = {
    "default_provider": "claude",
    "claude_model": "claude-opus-5-5",
    "claude_effort": "medium",
    "gemini_model": "",               # set the exact Gemini model ID you want to use
    "max_concurrent_runs": 3,
    "keep_screenshots": True,
    "allowed_origins": ["http://localhost:5173", "http://localhost:3000", "http://127.0.0.1:5173"],
    # optional price overrides in USD per 1M tokens: {"model-id": {"input": 1.0, "output": 2.0}}
    "pricing": {},
    # API keys may come from env vars instead (ANTHROPIC_API_KEY, GEMINI_API_KEY).
    "anthropic_api_key": "",
    "gemini_api_key": "",
}

SECRET_SETTINGS = {"anthropic_api_key", "gemini_api_key"}


def ensure_dirs() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    ARTIFACTS_DIR.mkdir(parents=True, exist_ok=True)
