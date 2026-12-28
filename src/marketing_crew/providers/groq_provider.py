"""Groq LLM provider backed by LiteLLM (preserves groq/openai/gpt-oss-120b default)."""

from __future__ import annotations

from ..config import AppConfig
from ..errors import ProviderError, ProviderUnavailableError, with_retry
from .base import LLMProvider


class GroqLiteLLMProvider(LLMProvider):
    """Initial LLM provider preserving the repository's Groq + LiteLLM configuration."""

    def __init__(self, config: AppConfig | None = None) -> None:
        self.config = config or AppConfig.from_env()

    def generate(self, prompt: str, *, system_prompt: str = "", timeout_seconds: float | None = None) -> str:
        if not self.config.has_llm_credentials():
            raise ProviderUnavailableError(
                "GROQ_API_KEY is not configured. Set GROQ_API_KEY in .env or inject a mocked LLMProvider for offline runs."
            )

        try:
            import litellm  # type: ignore[import-not-found]
        except ImportError as exc:
            raise ProviderUnavailableError("litellm is required for GroqLiteLLMProvider.") from exc

        messages = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": prompt})

        timeout = timeout_seconds or self.config.retry.timeout_seconds

        def _call() -> str:
            try:
                resp = litellm.completion(
                    model=self.config.model,
                    messages=messages,
                    api_key=self.config.groq_api_key,
                    timeout=timeout,
                )
                return str(resp["choices"][0]["message"]["content"])
            except Exception as exc:
                raise ProviderError(f"Groq/LiteLLM request failed: {exc}") from exc

        return with_retry(
            _call,
            max_retries=self.config.retry.max_retries,
            backoff_seconds=self.config.retry.backoff_seconds,
        )
