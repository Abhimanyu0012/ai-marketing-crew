"""Structured application configuration with safe secret handling."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from .errors import ConfigError


class RetryPolicy(BaseModel):
    """Bounded retry and timeout settings for external providers."""

    max_retries: int = Field(default=2, ge=0, le=5)
    timeout_seconds: float = Field(default=30.0, gt=0.0, le=300.0)
    backoff_seconds: float = Field(default=0.25, ge=0.0, le=10.0)


class AppConfig(BaseModel):
    """Typed runtime configuration loaded safely from environment variables."""

    env: Literal["development", "test", "production"] = "development"
    model: str = "groq/openai/gpt-oss-120b"
    groq_api_key: str | None = Field(default=None, repr=False)
    research_provider: Literal["local", "mock", "public"] = "local"
    storage_dir: Path = Path("outputs")
    log_level: str = "INFO"
    tracing_enabled: bool = False
    retry: RetryPolicy = Field(default_factory=RetryPolicy)

    def has_llm_credentials(self) -> bool:
        return bool(self.groq_api_key and self.groq_api_key.strip())

    def masked_summary(self) -> dict[str, object]:
        """Return a safe config snapshot with secrets masked."""
        return {
            "env": self.env,
            "model": self.model,
            "groq_api_key_set": self.has_llm_credentials(),
            "research_provider": self.research_provider,
            "storage_dir": str(self.storage_dir),
            "log_level": self.log_level,
            "tracing_enabled": self.tracing_enabled,
            "retry": self.retry.model_dump(),
        }

    @classmethod
    def from_env(cls, environ: dict[str, str] | None = None) -> "AppConfig":
        """Build configuration from environment mapping without exposing secrets."""
        env_map = environ if environ is not None else dict(os.environ)
        raw_env = env_map.get("APP_ENV", "development").strip().lower()
        if raw_env not in ("development", "test", "production"):
            raise ConfigError(f"Unsupported APP_ENV value: '{raw_env}'")

        try:
            max_retries = int(env_map.get("PROVIDER_MAX_RETRIES", "2"))
            timeout_seconds = float(env_map.get("PROVIDER_TIMEOUT_SECONDS", "30.0"))
        except ValueError as exc:
            raise ConfigError(f"Invalid numeric retry/timeout setting: {exc}") from exc

        return cls(
            env=raw_env,  # type: ignore[arg-type]
            model=env_map.get("MODEL", "groq/openai/gpt-oss-120b").strip() or "groq/openai/gpt-oss-120b",
            groq_api_key=env_map.get("GROQ_API_KEY") or None,
            research_provider=env_map.get("RESEARCH_PROVIDER", "local").strip().lower() or "local",  # type: ignore[arg-type]
            storage_dir=Path(env_map.get("STORAGE_DIR", "outputs")),
            log_level=env_map.get("LOG_LEVEL", "INFO").upper(),
            tracing_enabled=env_map.get("CREWAI_TRACING_ENABLED", "false").lower() in ("1", "true", "yes"),
            retry=RetryPolicy(max_retries=max_retries, timeout_seconds=timeout_seconds),
        )
