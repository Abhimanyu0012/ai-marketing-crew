"""Local-document and mock research providers (never fabricate external citations)."""

from __future__ import annotations

from typing import Any

from ..schemas import EvidenceRecord, stable_id, utc_now_iso
from .base import ResearchProvider


class LocalDocumentResearchProvider(ResearchProvider):
    """Collects traceable evidence strictly from user-supplied docs and competitor notes."""

    def collect_evidence(
        self,
        *,
        brand_name: str,
        category: str,
        audience: str,
        documents: list[dict[str, Any]] | None = None,
        competitors: list[dict[str, Any]] | None = None,
    ) -> tuple[list[EvidenceRecord], list[str]]:
        records: list[EvidenceRecord] = []
        limitations: list[str] = [
            "No live external web/API research provider configured; findings reflect only user-supplied documents and manual notes."
        ]

        for doc in documents or []:
            claim_text = str(doc.get("claim_text", "")).strip()
            source_ref = str(doc.get("source_ref", "")).strip() or "user_document"
            source_title = str(doc.get("source_title", "")).strip() or "User-Supplied Research Document"
            if not claim_text:
                continue
            records.append(
                EvidenceRecord(
                    claim_id=doc.get("claim_id") or stable_id("ev", f"{source_ref}:{claim_text}"),
                    claim_text=claim_text,
                    source_ref=source_ref,
                    source_title=source_title,
                    retrieved_at=str(doc.get("retrieved_at") or utc_now_iso()),
                    published_at=doc.get("published_at"),
                    excerpt=str(doc.get("excerpt", "")).strip(),
                    classification=doc.get("classification", "observed_fact"),
                    limitations=str(doc.get("limitations", "User-provided source; independently verify before external publication.")),
                )
            )

        for comp in competitors or []:
            comp_name = str(comp.get("name", "")).strip()
            note = str(comp.get("positioning", "")).strip() or str(comp.get("notes", "")).strip()
            if not comp_name or not note:
                continue
            source_ref = str(comp.get("source_ref", "")).strip() or f"manual_competitor:{comp_name.lower().replace(' ', '_')}"
            records.append(
                EvidenceRecord(
                    claim_id=stable_id("ev", f"{source_ref}:{note}"),
                    claim_text=f"{comp_name}: {note}",
                    source_ref=source_ref,
                    source_title=f"Manual Competitor Input — {comp_name}",
                    retrieved_at=str(comp.get("retrieved_at") or utc_now_iso()),
                    published_at=comp.get("published_at"),
                    excerpt=note,
                    classification=comp.get("classification", "interpretation"),
                    limitations="Manually supplied competitor observation.",
                )
            )

        if not records:
            limitations.append(
                f"No research documents or competitor notes were provided for '{brand_name}' ({category}). Returning partial report."
            )

        return records, limitations


class MockResearchProvider(ResearchProvider):
    """Deterministic research provider for automated tests."""

    def __init__(self, records: list[EvidenceRecord], limitations: list[str] | None = None) -> None:
        self._records = list(records)
        self._limitations = list(limitations or [])

    def collect_evidence(
        self,
        *,
        brand_name: str,
        category: str,
        audience: str,
        documents: list[dict[str, Any]] | None = None,
        competitors: list[dict[str, Any]] | None = None,
    ) -> tuple[list[EvidenceRecord], list[str]]:
        return list(self._records), list(self._limitations)
