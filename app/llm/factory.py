"""Thread-safe factory for the LLM provider."""

import threading

from app.config import Settings, get_settings
from app.llm.base import LLMProvider

_provider: LLMProvider | None = None
_lock = threading.Lock()


def create_llm_provider(settings: Settings | None = None) -> LLMProvider:
    cfg = settings or get_settings()
    if cfg.llm_provider == "groq":
        from app.llm.groq_provider import GroqLLMProvider

        return GroqLLMProvider(
            api_key=cfg.groq_api_key,
            model=cfg.groq_model,
            timeout_seconds=cfg.llm_timeout_seconds,
            max_tokens=cfg.llm_max_tokens,
            temperature=cfg.llm_temperature,
        )
    if cfg.llm_provider == "mock":
        from app.llm.mock_provider import MockLLMProvider

        return MockLLMProvider(model=cfg.groq_model or "mock-llm-v1")
    raise ValueError(f"Unsupported LLM provider: {cfg.llm_provider}")


def get_llm_provider() -> LLMProvider:
    global _provider
    if _provider is None:
        with _lock:
            if _provider is None:
                _provider = create_llm_provider()
    return _provider


def set_llm_provider(provider: LLMProvider | None) -> None:
    """Inject a custom/mock provider (used in tests)."""
    global _provider
    with _lock:
        _provider = provider
