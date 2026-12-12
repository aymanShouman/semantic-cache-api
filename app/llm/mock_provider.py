"""Deterministic mock LLM provider for automated tests and local evaluations."""

from app.llm.base import LLMProvider, LLMProviderError, LLMResponse


class MockLLMProvider(LLMProvider):
    def __init__(self, model: str = "mock-llm-v1", should_fail: bool = False) -> None:
        self._model = model
        self._should_fail = should_fail
        self.call_count = 0

    @property
    def model_name(self) -> str:
        return self._model

    def generate(self, prompt: str, system_prompt: str | None = None) -> LLMResponse:
        self.call_count += 1
        if self._should_fail:
            raise LLMProviderError("Simulated upstream LLM failure.", status_code=502)
        answer = f"[MockAnswer #{self.call_count}] Response for: {prompt[:120]}"
        prompt_tokens = max(1, len(prompt.split()))
        completion_tokens = max(1, len(answer.split()))
        return LLMResponse(
            text=answer,
            model=self._model,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
        )
