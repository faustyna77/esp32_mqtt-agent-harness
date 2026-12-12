"""Configuration is resolved independently of the current working directory."""
import os
from pathlib import Path

from dotenv import load_dotenv

ENV_FILE = Path(__file__).with_name(".env")


def load_configuration():
    load_dotenv(ENV_FILE, override=False)


def model_config():
    load_configuration()
    provider = os.getenv("LLM_PROVIDER", "openrouter").lower()
    defaults = {
        "openrouter": ("https://openrouter.ai/api/v1", "OPENROUTER_API_KEY", "OPENROUTER_MODEL"),
        "openai": ("https://api.openai.com/v1", "OPENAI_API_KEY", "OPENAI_MODEL"),
        "ollama": ("http://localhost:11434/v1", "", ""),
        "custom": ("", "", ""),
    }
    if provider not in defaults:
        raise ValueError("LLM_PROVIDER: openrouter, openai, ollama lub custom")
    default_url, key_variable, model_variable = defaults[provider]
    model = os.getenv("LLM_MODEL") or os.getenv(model_variable, "")
    base_url = os.getenv("LLM_BASE_URL") or default_url
    key = os.getenv("LLM_API_KEY") or os.getenv(key_variable, "")
    if not model:
        raise ValueError("Ustaw LLM_MODEL w agent/.env lub uruchom python configure.py")
    if not base_url.startswith(("http://", "https://")):
        raise ValueError("Ustaw poprawny LLM_BASE_URL")
    if provider in {"openrouter", "openai"} and not key:
        raise ValueError("Ustaw LLM_API_KEY w agent/.env")
    return {"provider": provider, "model": model, "base_url": base_url, "api_key": key or "local"}
