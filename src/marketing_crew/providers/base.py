"""Provider-independent interfaces (Protocols / ABCs) for DI."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

from ..schemas import EvidenceRecord


class LLMProvider(ABC):
    """Abstract interface for text-generation LLM backends."""

    @abstractmethod
    def generate(self, prompt: str, *, system_prompt: str = "", timeout_seconds: float = 30.0) -> str:
        """Generate text from the configured LLM."""


class ResearchProvider(ABC):
    """Abstract interface for evidence-backed market research sources."""

    @abstractmethod
    def collect_evidence(
        self,
        *,
        brand_name: str,
        category: str,
        audience: str,
        documents: list[dict[str, Any]] | None = None,
        competitors: list[dict[str, Any]] | None = None,
    ) -> tuple[list[EvidenceRecord], list[str]]:
        """Return ``(evidence_records, source_limitations)`` without fabricating findings."""


class StorageProvider(ABC):
    """Abstract interface for persisting workflow artifacts."""

    @abstractmethod
    def save_text(self, key: str, content: str) -> str:
        """Persist UTF-8 text and return its storage path or URI."""

    @abstractmethod
    def save_json(self, key: str, payload: dict[str, Any]) -> str:
        """Persist JSON payload and return its storage path or URI."""

    @abstractmethod
    def load_text(self, key: str) -> str:
        """Load previously saved UTF-8 text."""


class AnalyticsProvider(ABC):
    """Abstract interface for loading campaign analytics records."""

    @abstractmethod
    def load_records(self, source: str) -> list[dict[str, Any]]:
        """Load tabular campaign performance records from ``source``."""
