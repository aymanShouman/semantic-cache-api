"""Groq Cloud LLM provider with timeouts, safe error handling, and configurable model."""

import logging

from groq import APIConnectionError, APIStatusError, APITimeoutError, Groq, RateLimitError

from app.llm.base import LLMProvider, LLMProviderError, LLMResponse

logger = logging.getLogger(__name__)


class GroqLLMProvider(LLMProvider):
    def __init__(
        self,
        api_key: str,
        model: str = "qwen/qwen3.8-27b",
        timeout_seconds: float = 30.0,
        max_tokens: int = 1024,
        temperature: float = 0.2,
    ) -> None:
        if not api_key or api_key.startswith("your_"):
            raise ValueError("GROQ_API_KEY is not configured with a valid key.")
        self._model = model
        self._max_tokens = max_tokens
        self._temperature = temperature
        self._client = Groq(api_key=api_key, timeout=timeout_seconds, max_retries=1)

    @property
    def model_name(self) -> str:
        return self._model

    def generate(self, prompt: str, system_prompt: str | None = None) -> LLMResponse:
        messages = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": prompt})

        try:
            completion = self._client.chat.completions.create(
                model=self._model,
                messages=messages,
                max_tokens=self._max_tokens,
                temperature=self._temperature,
            )
            content = completion.choices[0].message.content or ""
            usage = getattr(completion, "usage", None)
            return LLMResponse(
                text=content,
                model=self._model,
                prompt_tokens=int(getattr(usage, "prompt_tokens", 0) or 0),
                completion_tokens=int(getattr(usage, "completion_tokens", 0) or 0),
            )
        except APITimeoutError as exc:
            logger.warning("Groq API request timed out: %s", type(exc).__name__)
            raise LLMProviderError("Upstream LLM request timed out.", status_code=504) from exc
        except RateLimitError as exc:
            logger.warning("Groq API rate limit reached")
            raise LLMProviderError("Upstream LLM rate limit reached. Please retry shortly.", status_code=429) from exc
        except APIConnectionError as exc:
            logger.warning("Groq API connection error: %s", type(exc).__name__)
            raise LLMProviderError("Unable to reach upstream LLM service.", status_code=502) from exc
        except APIStatusError as exc:
            logger.warning("Groq API returned status %s", getattr(exc, "status_code", "unknown"))
            raise LLMProviderError("Upstream LLM returned an error.", status_code=502) from exc
        except Exception as exc:
            logger.exception("Unexpected error during Groq LLM call: %s", type(exc).__name__)
            raise LLMProviderError("Upstream LLM call failed.", status_code=502) from exc
