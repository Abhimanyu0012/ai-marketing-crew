"""Market Intelligence Engine: market, competitor, audience, trend & evidence registry.

Note: Conflict detection and evidence validation here are deterministic heuristic checks
(word-boundary polarity matching, numeric/percentage comparison, and context scoping by
year/geography). They are NOT a full natural-language inference system and always require
human review for high-stakes marketing claims.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from .providers.base import ResearchProvider
from .providers.research_provider import LocalDocumentResearchProvider
from .schemas import (
    AudienceSegment,
    CompetitorProfile,
    EvidenceRecord,
    MarketTrend,
    ResearchReport,
    stable_id,
)

_STOP_WORDS = frozenset(
    {
        "about",
        "after",
        "their",
        "there",
        "these",
        "those",
        "which",
        "while",
        "where",
        "using",
        "based",
        "brand",
        "among",
        "across",
    }
)

_NEG_PATTERN = re.compile(r"\b(?:declin\w*|drop\w*|decreas\w*|shrink\w*|fall\w*|lower|low|not|no)\b", re.IGNORECASE)
_POS_PATTERN = re.compile(r"\b(?:grow\w*|increas\w*|rising|risen|surg\w*|higher|high|expand\w*)\b", re.IGNORECASE)
_PERCENT_PATTERN = re.compile(r"\b(\d+(?:\.\d+)?)\s*%")
_YEAR_PATTERN = re.compile(r"\b(20\d{2})\b")
_GEO_TOKENS = frozenset({"india", "indian", "metro", "urban", "rural", "tier", "usa", "us", "europe", "uk", "global", "delhi", "mumbai", "bengaluru"})
_POP_TOKENS = frozenset({"students", "student", "seniors", "senior", "retired", "women", "men", "teens", "adults", "parents", "commuters", "beginners", "professionals", "families", "kids", "children"})


def _topic_tokens(text: str) -> set[str]:
    return {
        w
        for w in re.findall(r"[a-z]{5,}", (text or "").lower())
        if w not in _STOP_WORDS
    }


def _geo_scope(text: str) -> set[str]:
    tokens = set(re.findall(r"[a-z]{2,}", (text or "").lower()))
    return tokens & _GEO_TOKENS


def _pop_scope(text: str) -> set[str]:
    tokens = set(re.findall(r"[a-z]{3,}", (text or "").lower()))
    return tokens & _POP_TOKENS


def _year_scope(text: str) -> set[str]:
    return set(_YEAR_PATTERN.findall(text or ""))


def deduplicate_evidence(records: list[EvidenceRecord]) -> list[EvidenceRecord]:
    """Deduplicate evidence records by normalized (source_ref, claim_text) and claim_id."""
    seen_content: set[tuple[str, str]] = set()
    seen_ids: set[str] = set()
    unique: list[EvidenceRecord] = []
    for rec in records:
        content_key = (rec.source_ref.strip().lower(), re.sub(r"\s+", " ", rec.claim_text.strip().lower()))
        if content_key in seen_content or rec.claim_id in seen_ids:
            continue
        seen_content.add(content_key)
        seen_ids.add(rec.claim_id)
        unique.append(rec)
    return unique


def detect_conflicting_evidence(records: list[EvidenceRecord]) -> list[str]:
    """Detect controlled negation/polarity and numeric percentage conflicts across records.

    Skips pairs referring to clearly different years (e.g. 2024 vs 2026) or distinct
    geographies/populations (e.g. India vs US, metro vs rural) to avoid false positives.
    """
    conflicts: list[str] = []
    for i in range(len(records)):
        for j in range(i + 1, len(records)):
            a, b = records[i], records[j]
            shared = _topic_tokens(a.claim_text) & _topic_tokens(b.claim_text)
            if len(shared) < 2:
                continue

            # Skip different time periods (when both specify explicit years with no overlap)
            years_a, years_b = _year_scope(a.claim_text), _year_scope(b.claim_text)
            if years_a and years_b and years_a.isdisjoint(years_b):
                continue

            # Skip different geographies (when both specify explicit geo tokens with no overlap)
            geo_a, geo_b = _geo_scope(a.claim_text), _geo_scope(b.claim_text)
            if geo_a and geo_b and geo_a.isdisjoint(geo_b):
                continue

            # Skip different populations/demographics (e.g. college students vs retired seniors)
            pop_a, pop_b = _pop_scope(a.claim_text), _pop_scope(b.claim_text)
            if pop_a and pop_b and pop_a.isdisjoint(pop_b):
                continue

            topic_label = ", ".join(sorted(shared)[:4])

            # 1. Numeric / percentage conflict check
            pct_a = [float(x) for x in _PERCENT_PATTERN.findall(a.claim_text)]
            pct_b = [float(x) for x in _PERCENT_PATTERN.findall(b.claim_text)]
            if pct_a and pct_b and pct_a[0] != pct_b[0]:
                conflicts.append(
                    f"[numeric_mismatch] {a.claim_id} ('{a.claim_text}') vs {b.claim_id} ('{b.claim_text}'): "
                    f"conflicting percentages {pct_a[0]:g}% vs {pct_b[0]:g}% on shared topic ({topic_label})."
                )
                continue

            # 2. Word-boundary polarity / negation conflict check
            a_neg = bool(_NEG_PATTERN.search(a.claim_text))
            b_neg = bool(_NEG_PATTERN.search(b.claim_text))
            a_pos = bool(_POS_PATTERN.search(a.claim_text))
            b_pos = bool(_POS_PATTERN.search(b.claim_text))
            if (a_neg and b_pos and not a_pos) or (a_pos and b_neg and not b_pos):
                conflicts.append(
                    f"[negation_polarity] {a.claim_id} ('{a.claim_text}') vs {b.claim_id} ('{b.claim_text}'): "
                    f"opposing directional claims on shared topic ({topic_label})."
                )
    return conflicts


def _validate_entity_evidence_ids(
    entity_label: str,
    raw_ids: list[Any],
    valid_ids: set[str],
    unsupported: list[str],
    referenced_ids: set[str],
) -> list[str]:
    """Validate evidence IDs for an entity without silently discarding invalid references."""
    kept: list[str] = []
    seen_local: set[str] = set()
    for raw in raw_ids:
        eid = str(raw).strip()
        if not eid:
            continue
        if eid in seen_local:
            unsupported.append(f"{entity_label}: duplicate evidence reference '{eid}'.")
            continue
        seen_local.add(eid)
        if eid not in valid_ids:
            unsupported.append(f"{entity_label}: invalid or nonexistent evidence reference '{eid}'.")
            continue
        kept.append(eid)
        referenced_ids.add(eid)
    return kept


class MarketIntelligenceEngine:
    """Transforms a brand brief and optional sources into a traceable ResearchReport."""

    def __init__(self, provider: ResearchProvider | None = None) -> None:
        self.provider = provider or LocalDocumentResearchProvider()

    def run(
        self,
        brief: dict[str, Any],
        *,
        documents: list[dict[str, Any]] | None = None,
        competitors: list[dict[str, Any]] | None = None,
        trends: list[dict[str, Any]] | None = None,
        audience_notes: list[dict[str, Any]] | None = None,
    ) -> ResearchReport:
        brand_name = str(brief["brand_name"])
        category = str(brief["product_category"])
        audience = str(brief["target_audience"])
        project_id = str(brief.get("project_id") or stable_id("proj", brand_name.lower()))

        raw_records, limitations = self.provider.collect_evidence(
            brand_name=brand_name,
            category=category,
            audience=audience,
            documents=documents,
            competitors=competitors,
        )
        # Track duplicate IDs explicitly before deduplicating
        dup_id_warnings: list[str] = []
        seen_raw_ids: set[str] = set()
        for rec in raw_records:
            if rec.claim_id in seen_raw_ids:
                dup_id_warnings.append(f"Duplicate evidence claim_id '{rec.claim_id}' encountered and deduplicated.")
            seen_raw_ids.add(rec.claim_id)

        evidence = deduplicate_evidence(raw_records)
        valid_ids = {e.claim_id for e in evidence}
        conflicts = detect_conflicting_evidence(evidence)
        is_partial = len(evidence) == 0

        unsupported: list[str] = list(dup_id_warnings)
        referenced_ids: set[str] = set()

        # Competitor Matrix
        competitor_matrix: list[CompetitorProfile] = []
        for comp in competitors or []:
            comp_name = str(comp.get("name", "")).strip()
            if not comp_name:
                continue
            explicit_ids = comp.get("evidence_ids")
            if explicit_ids is not None:
                matched_ids = _validate_entity_evidence_ids(
                    f"Competitor '{comp_name}'",
                    list(explicit_ids),
                    valid_ids,
                    unsupported,
                    referenced_ids,
                )
            else:
                matched_ids = [r.claim_id for r in evidence if comp_name.lower() in r.claim_text.lower()]
                referenced_ids.update(matched_ids)
            if not matched_ids:
                unsupported.append(f"Competitor '{comp_name}': has no linked supporting evidence record.")
            competitor_matrix.append(
                CompetitorProfile(
                    name=comp_name,
                    positioning=str(comp.get("positioning", "")).strip(),
                    product_pricing_notes=str(comp.get("product_pricing_notes", "")).strip(),
                    messaging_themes=[str(x).strip() for x in comp.get("messaging_themes", []) if str(x).strip()],
                    content_themes=[str(x).strip() for x in comp.get("content_themes", []) if str(x).strip()],
                    differentiation_opportunity=str(comp.get("differentiation_opportunity", "")).strip(),
                    evidence_ids=matched_ids,
                )
            )

        # Audience Segments & Pain Points
        audience_segments: list[AudienceSegment] = []
        pain_points: list[str] = []
        for seg in audience_notes or []:
            seg_name = str(seg.get("segment_name", "")).strip()
            if not seg_name:
                continue
            seg_pains = [str(x).strip() for x in seg.get("pain_points", []) if str(x).strip()]
            pain_points.extend(seg_pains)
            seg_ids = _validate_entity_evidence_ids(
                f"Audience segment '{seg_name}'",
                list(seg.get("evidence_ids", [])),
                valid_ids,
                unsupported,
                referenced_ids,
            )
            if seg_pains and not seg_ids:
                unsupported.append(
                    f"Audience segment '{seg_name}': pain points ({len(seg_pains)}) lack linked supporting evidence."
                )
            audience_segments.append(
                AudienceSegment(
                    segment_name=seg_name,
                    persona_summary=str(seg.get("persona_summary", "")).strip(),
                    pain_points=seg_pains,
                    buying_motivations=[str(x).strip() for x in seg.get("buying_motivations", []) if str(x).strip()],
                    objections=[str(x).strip() for x in seg.get("objections", []) if str(x).strip()],
                    journey_stage_notes=str(seg.get("journey_stage_notes", "")).strip(),
                    purchase_triggers=[str(x).strip() for x in seg.get("purchase_triggers", []) if str(x).strip()],
                    evidence_ids=seg_ids,
                )
            )
        if not audience_segments:
            audience_segments.append(
                AudienceSegment(
                    segment_name="Primary Target Audience (Unvalidated Hypothesis)",
                    persona_summary=f"Target group from brand brief: {audience}",
                    pain_points=[],
                    journey_stage_notes="Requires interview or analytics evidence before finalizing persona claims.",
                )
            )

        # Trends
        trend_models: list[MarketTrend] = []
        for tr in trends or []:
            topic = str(tr.get("topic", "")).strip()
            if not topic:
                continue
            tr_ids = _validate_entity_evidence_ids(
                f"Trend '{topic}'",
                list(tr.get("evidence_ids", [])),
                valid_ids,
                unsupported,
                referenced_ids,
            )
            if not tr_ids:
                unsupported.append(f"Trend '{topic}': has no linked supporting evidence record.")
            trend_models.append(
                MarketTrend(
                    topic=topic,
                    signal_type=str(tr.get("signal_type", "content_demand")),
                    description=str(tr.get("description", "")).strip(),
                    relevance=tr.get("relevance", "medium"),
                    freshness=str(tr.get("freshness", "")).strip(),
                    content_opportunity=str(tr.get("content_opportunity", "")).strip(),
                    evidence_ids=tr_ids,
                )
            )

        # Note unreferenced evidence records
        unreferenced = [e.claim_id for e in evidence if e.claim_id not in referenced_ids]
        final_limitations = list(limitations)
        if unreferenced:
            final_limitations.append(
                f"Unreferenced evidence record(s) present in registry: {', '.join(unreferenced)}."
            )

        estimates = [e for e in evidence if e.classification == "estimate"]
        market_overview = (
            f"Research snapshot for {brand_name} ({category}) targeting {audience}. "
            f"Captured {len(evidence)} unique evidence record(s) "
            f"({sum(1 for e in evidence if e.classification == 'observed_fact')} observed fact(s), {len(estimates)} estimate(s))."
        )
        if is_partial:
            market_overview += " External research credentials/documents were unavailable; returning an honest partial report."

        return ResearchReport(
            project_id=project_id,
            brand_name=brand_name,
            is_partial=is_partial,
            market_overview=market_overview,
            market_developments=[e.claim_text for e in evidence if e.classification == "observed_fact"][:5],
            demand_signals=[t.topic for t in trend_models],
            competitor_matrix=competitor_matrix,
            audience_segments=audience_segments,
            pain_points=list(dict.fromkeys(pain_points)),
            trends=trend_models,
            opportunities=[c.differentiation_opportunity for c in competitor_matrix if c.differentiation_opportunity]
            + [t.content_opportunity for t in trend_models if t.content_opportunity],
            risks=conflicts + (["Partial research — external sources unavailable."] if is_partial else []),
            evidence_registry=evidence,
            conflicting_evidence=conflicts,
            unsupported_claims=unsupported,
            source_limitations=final_limitations,
            human_review_required=True,
            approved_by_human=False,
        )


def load_research_fixture(path: str | Path) -> dict[str, Any]:
    """Load a structured illustrative research fixture JSON file."""
    return json.loads(Path(path).read_text(encoding="utf-8"))


def assess_evidence_completeness(report: ResearchReport) -> str:
    """Distinguish execution completion from evidence completeness (non-breaking helper)."""
    if report.is_partial or not report.evidence_registry:
        return "EMPTY_PARTIAL"
    if report.unsupported_claims:
        return "INCOMPLETE_UNSUPPORTED_CLAIMS"
    if report.conflicting_evidence:
        return "COMPLETE_WITH_CONFLICTS"
    if not any(e.classification == "observed_fact" for e in report.evidence_registry):
        return "ILLUSTRATIVE_OR_ESTIMATE_ONLY"
    return "EVIDENCE_LINKED_NEEDS_REVIEW"


def format_research_markdown(report: ResearchReport) -> str:
    """Render every ResearchReport section cleanly as traceable Markdown."""
    completeness = assess_evidence_completeness(report)
    lines = [
        f"# Market Intelligence Report — {report.brand_name}",
        "",
        f"- **Research ID:** `{report.research_id}`",
        f"- **Project ID:** `{report.project_id}`",
        f"- **Partial Report (execution):** `{report.is_partial}`",
        f"- **Evidence Completeness Status:** `{completeness}`",
        f"- **Evidence Records:** `{len(report.evidence_registry)}`",
        f"- **Human Review Required:** `{report.human_review_required}` (`approved_by_human: {report.approved_by_human}`)",
        "",
        "## Overview",
        report.market_overview,
        "",
        "## Competitor Matrix",
    ]
    if report.competitor_matrix:
        lines.extend(
            [
                "",
                "| Competitor | Positioning | Pricing Notes | Differentiation Opportunity | Evidence IDs |",
                "|---|---|---|---|---|",
            ]
        )
        for comp in report.competitor_matrix:
            ev_str = ", ".join(f"`{eid}`" for eid in comp.evidence_ids) if comp.evidence_ids else "*None linked*"
            lines.append(
                f"| **{comp.name}** | {comp.positioning or 'N/A'} | {comp.product_pricing_notes or '[VERIFY]'} | "
                f"{comp.differentiation_opportunity or 'N/A'} | {ev_str} |"
            )
    else:
        lines.append("- None supplied.")

    lines.extend(["", "## Audience Segments"])
    if report.audience_segments:
        for seg in report.audience_segments:
            ev_str = ", ".join(f"`{eid}`" for eid in seg.evidence_ids) if seg.evidence_ids else "*None linked*"
            lines.append(f"- **{seg.segment_name}:** {seg.persona_summary} (Evidence: {ev_str})")
            if seg.buying_motivations:
                lines.append(f"  - Motivations: {', '.join(seg.buying_motivations)}")
            if seg.objections:
                lines.append(f"  - Objections: {', '.join(seg.objections)}")
            if seg.purchase_triggers:
                lines.append(f"  - Triggers: {', '.join(seg.purchase_triggers)}")
            if seg.journey_stage_notes:
                lines.append(f"  - Journey: {seg.journey_stage_notes}")
    else:
        lines.append("- None supplied.")

    lines.extend(["", "## Pain Points"])
    if report.pain_points:
        lines.extend(f"- {p}" for p in report.pain_points)
    else:
        lines.append("- None recorded.")

    lines.extend(["", "## Trends"])
    if report.trends:
        for tr in report.trends:
            ev_str = ", ".join(f"`{eid}`" for eid in tr.evidence_ids) if tr.evidence_ids else "*None linked*"
            lines.append(
                f"- **{tr.topic}** (`{tr.relevance}` relevance · `{tr.signal_type}`): {tr.description or 'No description.'} "
                f"[Opportunity: {tr.content_opportunity or 'N/A'}] (Evidence: {ev_str})"
            )
    else:
        lines.append("- None supplied.")

    lines.extend(["", "## Opportunities"])
    if report.opportunities:
        lines.extend(f"- {opp}" for opp in report.opportunities)
    else:
        lines.append("- None recorded.")

    lines.extend(["", "## Risks"])
    if report.risks:
        lines.extend(f"- {risk}" for risk in report.risks)
    else:
        lines.append("- None recorded.")

    lines.extend(["", "## Evidence Registry"])
    if report.evidence_registry:
        lines.extend(["", "| Claim ID | Classification | Claim | Source | Retrieved |", "|---|---|---|---|---|"])
        for ev in report.evidence_registry:
            lines.append(
                f"| `{ev.claim_id}` | `{ev.classification}` | {ev.claim_text} | "
                f"{ev.source_title} (`{ev.source_ref}`) | {ev.retrieved_at[:10]} |"
            )
    else:
        lines.append("- None supplied.")

    lines.extend(["", "## Conflicts"])
    if report.conflicting_evidence:
        lines.extend(f"- {c}" for c in report.conflicting_evidence)
    else:
        lines.append("- None detected.")

    lines.extend(["", "## Unsupported Claims"])
    if report.unsupported_claims:
        lines.extend(f"- {u}" for u in report.unsupported_claims)
    else:
        lines.append("- None flagged.")

    lines.extend(["", "## Source Limitations"])
    lines.extend(f"- {lim}" for lim in (report.source_limitations or ["None recorded."]))

    return "\n".join(lines) + "\n"
