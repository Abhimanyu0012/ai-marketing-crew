"""Pydantic v2 domain contracts for projects, research, strategy, campaigns, and governance."""

from __future__ import annotations

import hashlib
import uuid
from datetime import datetime, timezone
from typing import Any, Literal

from pydantic import BaseModel, Field


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def stable_id(prefix: str, seed: str | None = None) -> str:
    """Create a deterministic ID when ``seed`` is provided, otherwise a random UUID4-backed ID."""
    if seed:
        digest = hashlib.sha256(seed.encode("utf-8")).hexdigest()[:12]
        return f"{prefix}_{digest}"
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


class VerifiedInfoModel(BaseModel):
    pricing: list[str] = Field(default_factory=list)
    discount_codes: list[str] = Field(default_factory=list)
    stock_levels: list[str] = Field(default_factory=list)
    influencer_partnerships: list[str] = Field(default_factory=list)
    customer_testimonials: list[str] = Field(default_factory=list)
    specifications: list[str] = Field(default_factory=list)
    guarantees: list[str] = Field(default_factory=list)
    deadlines: list[str] = Field(default_factory=list)
    notes: str = ""


class BrandBriefModel(BaseModel):
    project_id: str = Field(default_factory=lambda: stable_id("proj"))
    brand_name: str = Field(min_length=1)
    brand_description: str = Field(min_length=1)
    product_category: str = Field(min_length=1)
    target_audience: str = Field(min_length=1)
    marketing_objective: str = Field(min_length=1)
    brand_voice: str = Field(min_length=1)
    content_pillars: list[str] = Field(min_length=1)
    platforms: list[str] = Field(min_length=1)
    campaign_duration: str = Field(min_length=1)
    verified_info: VerifiedInfoModel = Field(default_factory=VerifiedInfoModel)


ClaimClass = Literal["observed_fact", "estimate", "interpretation", "hypothesis"]


class EvidenceRecord(BaseModel):
    claim_id: str = Field(default_factory=lambda: stable_id("ev"))
    claim_text: str = Field(min_length=1)
    source_ref: str = Field(min_length=1, description="Source URL or document ID")
    source_title: str = Field(min_length=1)
    retrieved_at: str = Field(default_factory=utc_now_iso)
    published_at: str | None = None
    excerpt: str = ""
    classification: ClaimClass = "observed_fact"
    limitations: str = ""


class CompetitorProfile(BaseModel):
    name: str
    positioning: str = ""
    product_pricing_notes: str = ""
    messaging_themes: list[str] = Field(default_factory=list)
    content_themes: list[str] = Field(default_factory=list)
    differentiation_opportunity: str = ""
    evidence_ids: list[str] = Field(default_factory=list)


class AudienceSegment(BaseModel):
    segment_name: str
    persona_summary: str
    pain_points: list[str] = Field(default_factory=list)
    buying_motivations: list[str] = Field(default_factory=list)
    objections: list[str] = Field(default_factory=list)
    journey_stage_notes: str = ""
    purchase_triggers: list[str] = Field(default_factory=list)
    evidence_ids: list[str] = Field(default_factory=list)


class MarketTrend(BaseModel):
    topic: str
    signal_type: str = "content_demand"
    description: str
    relevance: Literal["high", "medium", "low"] = "medium"
    freshness: str = ""
    content_opportunity: str = ""
    evidence_ids: list[str] = Field(default_factory=list)


class ResearchReport(BaseModel):
    research_id: str = Field(default_factory=lambda: stable_id("res"))
    project_id: str
    brand_name: str
    is_partial: bool = False
    market_overview: str = ""
    market_developments: list[str] = Field(default_factory=list)
    demand_signals: list[str] = Field(default_factory=list)
    market_sizing: str = "Not quantified — insufficient verified evidence."
    competitor_matrix: list[CompetitorProfile] = Field(default_factory=list)
    audience_segments: list[AudienceSegment] = Field(default_factory=list)
    pain_points: list[str] = Field(default_factory=list)
    trends: list[MarketTrend] = Field(default_factory=list)
    opportunities: list[str] = Field(default_factory=list)
    risks: list[str] = Field(default_factory=list)
    evidence_registry: list[EvidenceRecord] = Field(default_factory=list)
    conflicting_evidence: list[str] = Field(default_factory=list)
    unsupported_claims: list[str] = Field(default_factory=list)
    source_limitations: list[str] = Field(default_factory=list)
    human_review_required: bool = True
    approved_by_human: bool = False
    created_at: str = Field(default_factory=utc_now_iso)


ApprovalState = Literal["draft", "pending_review", "approved", "rejected", "needs_revision"]


class ReviewHistoryEntry(BaseModel):
    timestamp: str = Field(default_factory=utc_now_iso)
    reviewer: str
    state: ApprovalState
    reason: str = ""


class WorkflowRunRecord(BaseModel):
    run_id: str = Field(default_factory=lambda: stable_id("run"))
    project_id: str
    workflow_name: str = "marketing_crew_sequential"
    status: Literal["pending", "running", "completed", "failed", "cancelled"] = "pending"
    approval_state: ApprovalState = "draft"
    started_at: str = Field(default_factory=utc_now_iso)
    completed_at: str | None = None
    error: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)
