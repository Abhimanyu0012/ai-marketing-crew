"""Phase 3: Intelligence-Powered Marketing Strategist (modular, evidence-linked, additive).

Preserves the existing Phase 0 CrewAI sequential strategist, all Phase 1–2 contracts,
and backward-compatible keys returned by ``build_intelligence_strategy()``.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

from .intelligence import MarketIntelligenceEngine, assess_evidence_completeness
from .providers.base import ResearchProvider
from .schemas import ClaimClass, EvidenceRecord, ResearchReport, stable_id, utc_now_iso

ConfidenceLevel = Literal["high", "medium", "low", "unverified"]

# Preserved for backward compatibility with existing Phase 3 tests/callers.
REQUIRED_INTELLIGENCE_STRATEGY_SECTIONS = (
    "Executive Summary",
    "Market Context",
    "Competitor Positioning",
    "Target Audience",
    "Customer Personas",
    "Brand Positioning",
    "Unique Value Proposition",
    "Content Pillars",
    "Channel Strategy",
    "Funnel Architecture",
    "Marketing Objectives",
    "KPI Framework",
    "Budget Considerations",
    "Execution Roadmap",
    "Risks and Assumptions",
)

ALL_STRATEGY_SECTIONS = REQUIRED_INTELLIGENCE_STRATEGY_SECTIONS + (
    "Differentiation Strategy",
    "Experimentation Roadmap",
    "Evidence and Source References",
)


class StrategicDecision(BaseModel):
    """A single evidence-linked marketing decision produced by the strategist."""

    decision_id: str = Field(default_factory=lambda: stable_id("dec"))
    area: str
    recommendation: str
    rationale: str
    supporting_evidence_ids: list[str] = Field(default_factory=list)
    evidence_classifications: list[ClaimClass] = Field(default_factory=list)
    confidence: ConfidenceLevel = "unverified"
    assumptions_or_limitations: str = ""
    validation_experiment: str = ""
    is_unsupported: bool = False


class IntelligenceStrategyOutput(BaseModel):
    """Structured Pydantic v2 output for an intelligence-powered strategy."""

    strategy_id: str = Field(default_factory=lambda: stable_id("strat"))
    brand_name: str
    project_id: str
    research_id: str
    is_illustrative: bool = False
    evidence_completeness_status: str = "EMPTY_PARTIAL"
    decisions: list[StrategicDecision] = Field(default_factory=list)
    evidence_ids_cited: list[str] = Field(default_factory=list)
    unsupported_recommendations: list[str] = Field(default_factory=list)
    missing_information: list[str] = Field(default_factory=list)
    conflicting_evidence: list[str] = Field(default_factory=list)
    source_limitations: list[str] = Field(default_factory=list)
    human_review_required: bool = True
    generated_at: str = Field(default_factory=utc_now_iso)


def _index_evidence(research: ResearchReport) -> dict[str, EvidenceRecord]:
    return {ev.claim_id: ev for ev in research.evidence_registry}


def _filter_valid_evidence(
    raw_ids: list[str],
    evidence_index: dict[str, EvidenceRecord],
) -> tuple[list[str], list[ClaimClass]]:
    valid: list[str] = []
    classes: list[ClaimClass] = []
    seen: set[str] = set()
    for eid in raw_ids:
        if eid in evidence_index and eid not in seen:
            seen.add(eid)
            valid.append(eid)
            classes.append(evidence_index[eid].classification)
    return valid, classes


def _is_illustrative_research(research: ResearchReport) -> bool:
    if any("fixture://" in e.source_ref.lower() or "illustrative" in e.source_title.lower() for e in research.evidence_registry):
        return True
    if any("fictional" in c.name.lower() for c in research.competitor_matrix):
        return True
    if research.evidence_registry and not any(e.classification == "observed_fact" for e in research.evidence_registry):
        return True
    return False


def classify_confidence(
    evidence_ids: list[str],
    evidence_index: dict[str, EvidenceRecord],
    *,
    has_conflict: bool = False,
) -> ConfidenceLevel:
    """Derive deterministic confidence from supporting evidence classifications."""
    valid_ids, classes = _filter_valid_evidence(evidence_ids, evidence_index)
    if not valid_ids:
        return "unverified"
    if has_conflict:
        return "low"
    if "observed_fact" in classes:
        return "high" if len(valid_ids) >= 2 else "medium"
    if "estimate" in classes or "interpretation" in classes:
        return "medium"
    return "low"


def prioritize_audience_segments(
    brief: dict[str, Any],
    research: ResearchReport,
    evidence_index: dict[str, EvidenceRecord],
) -> list[StrategicDecision]:
    """Rank audience segments by evidence support and brief alignment."""
    decisions: list[StrategicDecision] = []
    sorted_segs = sorted(
        research.audience_segments,
        key=lambda s: (len([e for e in s.evidence_ids if e in evidence_index]), len(s.pain_points)),
        reverse=True,
    )
    for rank, seg in enumerate(sorted_segs, start=1):
        valid_ids, classes = _filter_valid_evidence(seg.evidence_ids, evidence_index)
        conf = classify_confidence(valid_ids, evidence_index)
        decisions.append(
            StrategicDecision(
                area="audience_prioritization",
                recommendation=f"Priority {rank} segment: {seg.segment_name} — {seg.persona_summary}",
                rationale=(
                    f"Ranked #{rank} based on {len(valid_ids)} linked evidence record(s) "
                    f"and {len(seg.pain_points)} documented pain point(s)."
                ),
                supporting_evidence_ids=valid_ids,
                evidence_classifications=classes,
                confidence=conf,
                assumptions_or_limitations=seg.journey_stage_notes or "Validate segment size and buying power before paid scaling.",
                validation_experiment="Run a 2-hook audience message test and compare save/comment rate across segments.",
                is_unsupported=len(valid_ids) == 0,
            )
        )
    if not decisions:
        decisions.append(
            StrategicDecision(
                area="audience_prioritization",
                recommendation=f"Target brief audience provisionally: {brief['target_audience']}",
                rationale="No structured audience segments supplied in research report.",
                confidence="unverified",
                assumptions_or_limitations="Unvalidated brief assumption.",
                validation_experiment="Conduct 5-10 customer interviews or analyze organic post saves.",
                is_unsupported=True,
            )
        )
    return decisions


def develop_market_positioning(
    brief: dict[str, Any],
    research: ResearchReport,
    evidence_index: dict[str, EvidenceRecord],
) -> StrategicDecision:
    """Create a positioning statement grounded in available evidence and brand voice."""
    ev_ids = [ev.claim_id for ev in research.evidence_registry[:3]]
    valid_ids, classes = _filter_valid_evidence(ev_ids, evidence_index)
    conf = classify_confidence(valid_ids, evidence_index, has_conflict=bool(research.conflicting_evidence))
    statement = (
        f"For {brief['target_audience']}, {brief['brand_name']} ({brief['product_category']}) delivers "
        f"{brief['brand_description']} communicated in a {brief['brand_voice']} voice."
    )
    return StrategicDecision(
        area="positioning",
        recommendation=statement,
        rationale="Connects core brief identity directly to documented audience/market context without hype claims.",
        supporting_evidence_ids=valid_ids,
        evidence_classifications=classes,
        confidence=conf,
        assumptions_or_limitations="Requires human brand review and proof points (`[VERIFY SPECS]`) before external ads.",
        validation_experiment="A/B test two positioning headlines on landing page or Instagram bio.",
        is_unsupported=len(valid_ids) == 0,
    )


def develop_value_proposition(
    brief: dict[str, Any],
    research: ResearchReport,
    evidence_index: dict[str, EvidenceRecord],
) -> StrategicDecision:
    """Translate audience pain points into a testable value proposition."""
    linked_ids = [eid for seg in research.audience_segments for eid in seg.evidence_ids]
    valid_ids, classes = _filter_valid_evidence(linked_ids, evidence_index)
    top_pain = research.pain_points[0] if research.pain_points else "clarity and reliability in buying decisions"
    return StrategicDecision(
        area="value_proposition",
        recommendation=f"Address '{top_pain}' with clear, transparent {brief['product_category']} guidance.",
        rationale="Anchoring the UVP to the primary pain point makes creatives immediately relevant.",
        supporting_evidence_ids=valid_ids,
        evidence_classifications=classes,
        confidence=classify_confidence(valid_ids, evidence_index),
        assumptions_or_limitations="Value proposition is a strategic recommendation, not a proven performance claim.",
        validation_experiment="Compare CTR and saves of pain-point-led vs. feature-led creative hooks.",
        is_unsupported=len(valid_ids) == 0,
    )


def develop_competitor_differentiation(
    research: ResearchReport,
    evidence_index: dict[str, EvidenceRecord],
) -> list[StrategicDecision]:
    """Translate competitor observations into explicit differentiation moves."""
    decisions: list[StrategicDecision] = []
    for comp in research.competitor_matrix:
        valid_ids, classes = _filter_valid_evidence(comp.evidence_ids, evidence_index)
        move = comp.differentiation_opportunity or "[VERIFY DIFFERENTIATION GAP]"
        decisions.append(
            StrategicDecision(
                area="competitor_differentiation",
                recommendation=f"Differentiate vs. {comp.name}: {move}",
                rationale=f"Counter-positions against '{comp.positioning or 'unverified positioning'}'.",
                supporting_evidence_ids=valid_ids,
                evidence_classifications=classes,
                confidence=classify_confidence(valid_ids, evidence_index),
                assumptions_or_limitations=(
                    "Missing linked evidence — verify competitor positioning manually."
                    if not valid_ids
                    else "Based strictly on supplied competitor observation."
                ),
                validation_experiment=f"Review top 5 public ads/posts from {comp.name} and test counter-messaging hook.",
                is_unsupported=len(valid_ids) == 0,
            )
        )
    if not decisions:
        decisions.append(
            StrategicDecision(
                area="competitor_differentiation",
                recommendation="[VERIFY COMPETITORS] Collect at least 2 direct competitors before finalizing differentiation.",
                rationale="No competitor profiles were supplied in the research report.",
                confidence="unverified",
                assumptions_or_limitations="Cannot claim competitive advantage without competitor evidence.",
                validation_experiment="Audit public Meta Ad Library and Instagram profiles of 2-3 category peers.",
                is_unsupported=True,
            )
        )
    return decisions


def build_funnel_strategy(
    brief: dict[str, Any],
    research: ResearchReport,
    evidence_index: dict[str, EvidenceRecord],
) -> list[StrategicDecision]:
    """Define Awareness, Consideration, Conversion, and Retention actions."""
    trend_ids = [eid for tr in research.trends for eid in tr.evidence_ids]
    seg_ids = [eid for seg in research.audience_segments for eid in seg.evidence_ids]
    valid_trend, trend_cls = _filter_valid_evidence(trend_ids, evidence_index)
    valid_seg, seg_cls = _filter_valid_evidence(seg_ids, evidence_index)
    return [
        StrategicDecision(
            area="funnel_awareness",
            recommendation=f"Publish short problem-first hooks addressing {brief['target_audience']} on {', '.join(brief['platforms'])}.",
            rationale="Builds top-of-funnel reach around demand signals before asking for conversion.",
            supporting_evidence_ids=valid_trend,
            evidence_classifications=trend_cls,
            confidence=classify_confidence(valid_trend, evidence_index),
            validation_experiment="Track 3-second hook rate and non-follower reach across 3 Reels.",
            is_unsupported=len(valid_trend) == 0,
        ),
        StrategicDecision(
            area="funnel_consideration",
            recommendation="Use carousels and side-by-side comparisons answering buyer objections (`[VERIFY SPECS]`).",
            rationale="Reduces friction between initial curiosity and product inquiry.",
            supporting_evidence_ids=valid_seg,
            evidence_classifications=seg_cls,
            confidence=classify_confidence(valid_seg, evidence_index),
            validation_experiment="Compare save rate of checklist carousels vs. static explainers.",
            is_unsupported=len(valid_seg) == 0,
        ),
        StrategicDecision(
            area="funnel_conversion",
            recommendation="Drive inquiries via realistic CTAs (bio link / DM) using `[VERIFY PRICE]` and `[VERIFY CTA LINK]`.",
            rationale="Avoids unverified discounts or fake urgency while capturing qualified intent.",
            confidence="low",
            assumptions_or_limitations="No verified pricing/offer or landing-page conversion data supplied.",
            validation_experiment="Track bio link CTR and DM inquiries over 7 days before running paid ads.",
            is_unsupported=True,
        ),
        StrategicDecision(
            area="funnel_retention",
            recommendation="Run community polls and Q&A prompts to feed next sprint's educational topics.",
            rationale="Maintains engagement and gathers first-party audience signal cheaply.",
            confidence="low",
            validation_experiment="Measure comment reply rate and repeat poll participation.",
            is_unsupported=True,
        ),
    ]


def prioritize_channels(
    brief: dict[str, Any],
    research: ResearchReport,
    evidence_index: dict[str, EvidenceRecord],
) -> list[StrategicDecision]:
    """Prioritize channels strictly from brief platforms and available trend evidence."""
    valid_ids, classes = _filter_valid_evidence([eid for tr in research.trends for eid in tr.evidence_ids], evidence_index)
    decisions: list[StrategicDecision] = []
    for idx, ch in enumerate(brief["platforms"], start=1):
        decisions.append(
            StrategicDecision(
                area="channel_prioritization",
                recommendation=f"Channel #{idx}: {ch} (native formats and realistic CTAs).",
                rationale="Selected from the validated brand brief; tailor execution to native platform behavior.",
                supporting_evidence_ids=valid_ids,
                evidence_classifications=classes,
                confidence=classify_confidence(valid_ids, evidence_index),
                assumptions_or_limitations="Validate channel CPM/engagement via actual platform exports before scaling.",
                validation_experiment=f"Run a 7-day organic baseline sprint on {ch} and export analytics CSV.",
                is_unsupported=len(valid_ids) == 0,
            )
        )
    return decisions


def build_content_pillars(
    brief: dict[str, Any],
    research: ResearchReport,
    evidence_index: dict[str, EvidenceRecord],
) -> list[StrategicDecision]:
    """Map brief content pillars to research context and evidence."""
    all_valid, all_cls = _filter_valid_evidence([ev.claim_id for ev in research.evidence_registry], evidence_index)
    return [
        StrategicDecision(
            area="content_pillar",
            recommendation=pillar,
            rationale=f"Core editorial pillar supporting {brief['marketing_objective']}.",
            supporting_evidence_ids=all_valid[:2],
            evidence_classifications=all_cls[:2],
            confidence=classify_confidence(all_valid[:2], evidence_index),
            validation_experiment=f"Publish 2 posts under '{pillar}' and compare saves/shares vs. other pillars.",
            is_unsupported=len(all_valid) == 0,
        )
        for pillar in brief["content_pillars"]
    ]


def build_kpi_framework(brief: dict[str, Any], channels: list[str]) -> dict[str, list[str]]:
    """Return funnel-aligned KPIs consistent with declared channels (no invented targets)."""
    return {
        "awareness": ["3-second hook rate", "Reach", "Non-follower views"],
        "consideration": ["Save rate", "Share rate", "Carousel completion"],
        "conversion": [f"{', '.join(channels)} bio link CTR", "DM inquiries", "Verified landing-page events (GA4)"],
        "retention": ["Comment reply rate", "Repeat poll participation", "Net follower growth"],
    }


def build_risks_and_experiments(
    brief: dict[str, Any],
    research: ResearchReport,
    decisions: list[StrategicDecision],
) -> tuple[list[str], list[str]]:
    """Compile explicit risks, missing data, conflicts, and validation experiments."""
    risks: list[str] = []
    if research.is_partial:
        risks.append("Research report is partial (0 evidence records); strategy relies on brief assumptions.")
    if _is_illustrative_research(research):
        risks.append("Research contains illustrative/synthetic data — NOT verified real-world market intelligence.")
    if research.conflicting_evidence:
        risks.extend(f"Conflict: {c}" for c in research.conflicting_evidence)
    if research.unsupported_claims:
        risks.extend(f"Research gap: {u}" for u in research.unsupported_claims)
    if not brief.get("verified_info", {}).get("pricing"):
        risks.append("Verified product pricing missing (`[VERIFY PRICE]`).")
    experiments = list(dict.fromkeys(d.validation_experiment for d in decisions if d.validation_experiment))
    return risks, experiments


def build_intelligence_strategy(
    brief: dict[str, Any],
    research: ResearchReport,
    *,
    require_approved_research: bool = False,
) -> dict[str, Any]:
    """Generate a traceable 16-section strategy grounded in brief + ResearchReport."""
    if require_approved_research and not research.approved_by_human:
        raise ValueError(
            "ResearchReport must be approved by a human (approved_by_human=True) before strategy generation."
        )

    evidence_index = _index_evidence(research)
    is_illustrative = _is_illustrative_research(research)
    completeness_status = assess_evidence_completeness(research)

    audience_decisions = prioritize_audience_segments(brief, research, evidence_index)
    positioning_decision = develop_market_positioning(brief, research, evidence_index)
    uvp_decision = develop_value_proposition(brief, research, evidence_index)
    diff_decisions = develop_competitor_differentiation(research, evidence_index)
    funnel_decisions = build_funnel_strategy(brief, research, evidence_index)
    channel_decisions = prioritize_channels(brief, research, evidence_index)
    pillar_decisions = build_content_pillars(brief, research, evidence_index)

    all_decisions = (
        audience_decisions
        + [positioning_decision, uvp_decision]
        + diff_decisions
        + funnel_decisions
        + channel_decisions
        + pillar_decisions
    )

    unsupported_recs = [d.recommendation for d in all_decisions if d.is_unsupported]
    cited_ids = sorted({eid for d in all_decisions for eid in d.supporting_evidence_ids if eid in evidence_index})
    missing_info: list[str] = []
    if research.is_partial:
        missing_info.append("External market/competitor research sources not connected.")
    if not research.competitor_matrix:
        missing_info.append("Verified competitor profiles and pricing notes.")
    if not brief.get("verified_info", {}).get("pricing"):
        missing_info.append("Verified product pricing (`[VERIFY PRICE]`).")

    kpis = build_kpi_framework(brief, brief["platforms"])
    risks, experiments = build_risks_and_experiments(brief, research, all_decisions)
    channels = ", ".join(brief["platforms"])

    structured = IntelligenceStrategyOutput(
        brand_name=brief["brand_name"],
        project_id=research.project_id,
        research_id=research.research_id,
        is_illustrative=is_illustrative,
        evidence_completeness_status=completeness_status,
        decisions=all_decisions,
        evidence_ids_cited=cited_ids,
        unsupported_recommendations=unsupported_recs,
        missing_information=missing_info,
        conflicting_evidence=list(research.conflicting_evidence),
        source_limitations=list(research.source_limitations),
        human_review_required=True,
    )

    banner = (
        "> **Illustrative Strategy Notice:** Built from synthetic/illustrative research. Not verified real-world market intelligence."
        if is_illustrative
        else "> **Notice:** Strategic recommendations are separated from sourced facts. Unverified details require human sign-off."
    )
    comp_lines = [
        f"- **{c.name}:** {c.positioning or '[VERIFY POSITIONING]'} — Differentiation: {c.differentiation_opportunity or '[VERIFY GAP]'}"
        + (f" (Evidence: {', '.join(f'`{x}`' for x in c.evidence_ids if x in evidence_index)})" if any(x in evidence_index for x in c.evidence_ids) else " *(unverified — no linked evidence)*")
        for c in research.competitor_matrix
    ] or ["- No verified competitor profiles supplied yet (`[VERIFY COMPETITORS]`)."]

    persona_lines = [
        f"- **{seg.segment_name}:** {seg.persona_summary}"
        + (f" | Pain points: {', '.join(seg.pain_points)}" if seg.pain_points else "")
        for seg in research.audience_segments
    ]
    fact_citations = ", ".join(f"`{eid}`" for eid in cited_ids[:8]) if cited_ids else "none — `[VERIFY RESEARCH]`"
    ref_lines = [
        f"- `{ev.claim_id}` (`{ev.classification}`): {ev.claim_text} — *{ev.source_title}* (`{ev.source_ref}`)"
        for ev in research.evidence_registry
    ] or ["- No evidence records supplied."]

    md_sections = [
        f"# Intelligence-Powered Strategy — {brief['brand_name']}",
        "",
        banner,
        "",
        f"- **Strategy ID:** `{structured.strategy_id}`",
        f"- **Research ID:** `{research.research_id}`",
        f"- **Evidence Completeness:** `{completeness_status}`",
        f"- **Illustrative Data:** `{is_illustrative}`",
        "",
        "## Executive Summary",
        f"Strategy for **{brief['brand_name']}** ({brief['product_category']}) targeting {brief['target_audience']} on {channels}. Grounded in research `{research.research_id}` ({len(cited_ids)} cited evidence ID(s), {len(unsupported_recs)} recommendation(s) flagged unverified).",
        "",
        "## Market Context",
        f"- **Sourced Snapshot:** {research.market_overview} (Evidence: {fact_citations})",
        f"- **Market Sizing:** {research.market_sizing}",
        "",
        "## Competitor Positioning",
        *comp_lines,
        "",
        "## Differentiation Strategy",
        *(f"- [{d.confidence}] {d.recommendation} (Evidence: {', '.join(f'`{x}`' for x in d.supporting_evidence_ids) or 'none — unsupported'})" for d in diff_decisions),
        "",
        "## Target Audience",
        *(f"- [{d.confidence}] {d.recommendation}" for d in audience_decisions),
        "",
        "## Customer Personas",
        *persona_lines,
        "",
        "## Brand Positioning",
        f"- [{positioning_decision.confidence}] {positioning_decision.recommendation}",
        "",
        "## Unique Value Proposition",
        f"- [{uvp_decision.confidence}] {uvp_decision.recommendation}",
        "",
        "## Content Pillars",
        *(f"{i}. [{d.confidence}] {d.recommendation}" for i, d in enumerate(pillar_decisions, start=1)),
        "",
        "## Channel Strategy",
        *(f"- [{d.confidence}] {d.recommendation}" for d in channel_decisions),
        "",
        "## Funnel Architecture",
        *(f"- **{d.area.replace('funnel_', '').title()}** [{d.confidence}]: {d.recommendation}" for d in funnel_decisions),
        "",
        "## Marketing Objectives",
        f"- {brief['marketing_objective']} ({brief['campaign_duration']}).",
        "",
        "## KPI Framework",
        *(f"- **{stage.title()}:** {', '.join(metrics)}" for stage, metrics in kpis.items()),
        "",
        "## Budget Considerations",
        "- Budget not supplied (`[VERIFY BUDGET]`). Validate organic content pillars before committing paid spend.",
        "",
        "## Execution Roadmap",
        "- Week 1: Verify research & `[VERIFY ...]` placeholders; run 7-day pilot sprint.",
        "- Week 2-3: Review saves/shares/DMs; iterate top-performing pillar.",
        "- Week 4: Consolidate CSV analytics and plan next month's test matrix.",
        "",
        "## Experimentation Roadmap",
        *(f"- {exp}" for exp in experiments),
        "",
        "## Risks and Assumptions",
        *(f"- {r}" for r in (risks or ["No critical missing research fields recorded."])),
        "",
        "## Evidence and Source References",
        *ref_lines,
    ]

    strategy_md = "\n".join(md_sections) + "\n"
    return {
        "brand_name": brief["brand_name"],
        "research_id": research.research_id,
        "evidence_ids_cited": cited_ids,
        "missing_information": missing_info,
        "required_sections_present": all(s.lower() in strategy_md.lower() for s in REQUIRED_INTELLIGENCE_STRATEGY_SECTIONS),
        "strategy_md": strategy_md,
        "strategy_id": structured.strategy_id,
        "is_illustrative": is_illustrative,
        "evidence_completeness_status": completeness_status,
        "decisions": [d.model_dump() for d in all_decisions],
        "unsupported_recommendations": unsupported_recs,
        "structured_strategy": structured,
    }


def run_intelligence_workflow(
    brief: dict[str, Any],
    *,
    research_provider: ResearchProvider | None = None,
    documents: list[dict[str, Any]] | None = None,
    competitors: list[dict[str, Any]] | None = None,
    audience_notes: list[dict[str, Any]] | None = None,
    trends: list[dict[str, Any]] | None = None,
    require_approved_research: bool = False,
) -> dict[str, Any]:
    """Optional Phase 2 -> Phase 3 workflow entry point (leaves Phase 1 runner.py untouched)."""
    engine = MarketIntelligenceEngine(provider=research_provider)
    research = engine.run(
        brief,
        documents=documents,
        competitors=competitors,
        audience_notes=audience_notes,
        trends=trends,
    )
    strategy = build_intelligence_strategy(
        brief,
        research,
        require_approved_research=require_approved_research,
    )
    return {"brief": brief, "research": research, "strategy": strategy}
