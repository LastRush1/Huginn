from __future__ import annotations

import os
from pathlib import Path
from dotenv import load_dotenv, set_key

BASE_DIR = Path(__file__).resolve().parent.parent
ENV_PATH = BASE_DIR / ".env"
DATA_DIR = BASE_DIR / "data"
DB_PATH = DATA_DIR / "huginn.db"
STATIC_DIR = BASE_DIR / "static"

DATA_DIR.mkdir(parents=True, exist_ok=True)
if ENV_PATH.exists():
    load_dotenv(ENV_PATH, override=True)


def get_env(key: str, default: str = "") -> str:
    if ENV_PATH.exists():
        load_dotenv(ENV_PATH, override=True)
    return os.getenv(key, default).strip()


def update_env_values(updates: dict[str, str]) -> None:
    if not ENV_PATH.exists():
        ENV_PATH.write_text("", encoding="utf-8")
    for key, value in updates.items():
        clean = value.strip()
        set_key(str(ENV_PATH), key, clean, quote_mode="never")
        os.environ[key] = clean


def get_github_token() -> str:
    return get_env("GITHUB_TOKEN")


def get_llm_provider() -> str:
    provider = get_env("LLM_PROVIDER", "gemini").lower()
    if provider not in ("gemini", "openai_compatible", "ollama"):
        return "gemini"
    return provider


def get_gemini_api_key() -> str:
    return get_env("GEMINI_API_KEY")


def get_gemini_model() -> str:
    return get_env("GEMINI_MODEL", "gemini-2.5-flash") or "gemini-2.5-flash"


def get_llm_base_url() -> str:
    return (
        get_env("LLM_BASE_URL", "https://openrouter.ai/api/v1")
        or "https://openrouter.ai/api/v1"
    ).rstrip("/")


def get_llm_api_key() -> str:
    return get_env("LLM_API_KEY")


def get_llm_model() -> str:
    return (
        get_env("LLM_MODEL", "google/gemini-2.0-flash-exp:free")
        or "google/gemini-2.0-flash-exp:free"
    )


def get_ollama_url() -> str:
    return (
        get_env("OLLAMA_URL", "http://127.0.0.1:11434") or "http://127.0.0.1:11434"
    ).rstrip("/")


def get_ollama_model() -> str:
    return get_env("OLLAMA_MODEL", "qwen2.5:7b") or "qwen2.5:7b"


def is_llm_configured() -> bool:
    provider = get_llm_provider()
    if provider == "gemini":
        return bool(get_gemini_api_key())
    if provider == "ollama":
        return bool(get_ollama_url() and get_ollama_model())
    if provider == "openai_compatible":
        base = get_llm_base_url()
        # Local OpenAI-compatible servers (LM Studio, vLLM, llama.cpp) don't require an API key
        is_local = any(h in base for h in ("127.0.0.1", "localhost", "0.0.0.0"))
        return bool(base and get_llm_model() and (is_local or get_llm_api_key()))
    return False


def get_host() -> str:
    return get_env("HUGINN_HOST", "127.0.0.1") or "127.0.0.1"


def get_port() -> int:
    raw = get_env("HUGINN_PORT") or get_env("PORT", "8000") or "8000"
    try:
        return int(raw)
    except ValueError:
        return 8000


def get_scan_interval_hours() -> int:
    raw = get_env("SCAN_INTERVAL_HOURS", "24")
    try:
        return max(0, int(raw))
    except ValueError:
        return 24


def get_telegram_bot_token() -> str:
    return get_env("TELEGRAM_BOT_TOKEN")


def get_telegram_chat_id() -> str:
    return get_env("TELEGRAM_CHAT_ID")


def is_telegram_configured() -> bool:
    return bool(get_telegram_bot_token() and get_telegram_chat_id())


def get_user_hardware() -> str:
    return get_env("USER_HARDWARE")
