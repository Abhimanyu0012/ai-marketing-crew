"""Structured application errors and bounded retry policy."""

from __future__ import annotations

import time
from typing import Callable, TypeVar

T = TypeVar("T")


class MarketingCrewError(Exception):
    """Base error for AI Marketing Crew."""


class ConfigError(MarketingCrewError):
    """Raised when application or environment configuration is invalid."""


class ProviderError(MarketingCrewError):
    """Raised when an external or injected provider fails."""


class ProviderUnavailableError(ProviderError):
    """Raised when provider credentials or dependencies are unavailable."""


class SchemaValidationError(MarketingCrewError):
    """Raised when domain schema validation fails."""


class ResearchError(MarketingCrewError):
    """Raised when market intelligence processing fails."""


def with_retry(
    func: Callable[[], T],
    *,
    max_retries: int = 2,
    backoff_seconds: float = 0.05,
    retryable: tuple[type[BaseException], ...] = (ProviderError, TimeoutError, ConnectionError),
) -> T:
    """Execute ``func`` with bounded retries and linear backoff."""
    attempts = max(0, max_retries) + 1
    last_exc: BaseException | None = None
    for attempt in range(attempts):
        try:
            return func()
        except retryable as exc:
            last_exc = exc
            if attempt + 1 >= attempts:
                break
            if backoff_seconds > 0:
                time.sleep(backoff_seconds * (attempt + 1))
    assert last_exc is not None
    raise last_exc
