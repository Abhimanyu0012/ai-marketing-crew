"""Phase 6: Multi-Channel Campaign & Content Studio (preserves Instagram 7-day calendar)."""

from __future__ import annotations

import json
import math
from typing import Any

from pydantic import BaseModel, Field

from .schemas import ResearchReport, stable_id

SUPPORTED_CHANNELS = ("instagram", "facebook", "linkedin", "email", "blog", "ad_copy", "landing_page")


class ChannelSpec(BaseModel):
    channel: str
    formats: list[str]
    primary_cta_style: str
    required_elements: list[str]
    notes: str = ""


CHANNEL_SPECS: dict[str, ChannelSpec] = {
    "instagram": ChannelSpec(
        channel="instagram",
        formats=["Reel", "Carousel", "Static"],
        primary_cta_style="Comment / Save / DM / Bio link",
        required_elements=["hook", "caption", "hashtags", "visual_direction", "cta"],
        notes="Avoid deprecated Swipe Up CTAs.",
    ),
    "facebook": ChannelSpec(
        channel="facebook",
        formats=["Short Video", "Single Image", "Carousel"],
        primary_cta_style="Comment / Message / Link click",
        required_elements=["hook", "body_copy", "cta", "visual_direction"],
    ),
    "linkedin": ChannelSpec(
        channel="linkedin",
        formats=["Text Post", "Document Carousel", "Native Video"],
        primary_cta_style="Comment / Save / Profile visit",
        required_elements=["opening_line", "insight_body", "cta", "hashtags"],
        notes="Keep tone practical and credible; avoid engagement bait.",
    ),
    "email": ChannelSpec(
        channel="email",
        formats=["Welcome", "Educational", "Offer Draft"],
        primary_cta_style="Single clear button link [VERIFY CTA LINK]",
        required_elements=["subject_line", "preview_text", "body", "cta", "unsubscribe_note"],
    ),
    "blog": ChannelSpec(
        channel="blog",
        formats=["How-To Guide", "Buyer Checklist", "Comparison"],
        primary_cta_style="Internal resource link / checklist download",
        required_elements=["title", "meta_description", "outline", "cta"],
    ),
    "ad_copy": ChannelSpec(
        channel="ad_copy",
        formats=["Meta Primary Text", "Google RSA"],
        primary_cta_style="Learn More / Shop Details [VERIFY OFFER]",
        required_elements=["headlines", "primary_text", "cta", "compliance_note"],
        notes="Never invent prices, discounts, stock scarcity, or guarantees.",
    ),
    "landing_page": ChannelSpec(
        channel="landing_page",
        formats=["Hero + Benefits + FAQ"],
        primary_cta_style="Primary CTA matching ad promise [VERIFY CTA LINK]",
        required_elements=["hero_headline", "subheadline", "proof_section", "faq", "cta"],
    ),
}


class CreativeAsset(BaseModel):
    channel: str
    hooks: list[str] = Field(default_factory=list)
    caption_variants: list[str] = Field(default_factory=list)
    cta_variants: list[str] = Field(default_factory=list)
    creative_direction: str = ""
    status: str = "draft_requires_human_review"


def build_campaign_brief(
    brief: dict[str, Any],
    *,
    channels: list[str],
    funnel_stage: str = "Awareness → Consideration → Conversion",
    timeline: str = "7-day pilot sprint",
) -> dict[str, Any]:
    """Generate a structured multi-channel campaign brief from the brand brief."""
    return {
        "brand_name": brief["brand_name"],
        "objective": brief["marketing_objective"],
        "target_audience": brief["target_audience"],
        "funnel_stage": funnel_stage,
        "channels": channels,
        "creative_requirements": [f"{ch}: {', '.join(CHANNEL_SPECS[ch].formats)}" for ch in channels],
        "kpi_definitions": ["CTR", "Saves/Shares", "Profile Visits", "DM/Link Inquiries"],
        "timeline": timeline,
        "ready_to_publish": False,
    }


def generate_channel_asset(brief: dict[str, Any], channel: str) -> CreativeAsset:
    """Create a channel-native draft asset without inventing commercial claims."""
    ch = channel.lower()
    if ch not in CHANNEL_SPECS:
        raise ValueError(f"Unsupported studio channel: '{channel}'")
    spec = CHANNEL_SPECS[ch]
    brand = brief["brand_name"]
    category = brief["product_category"]
    audience = brief["target_audience"]
    voice = brief["brand_voice"]
    pillar = brief["content_pillars"][0] if brief.get("content_pillars") else category

    hooks = [
        f"{brand} practical tip for {audience} ({pillar})",
        f"3 common mistakes {audience} make in {category}",
    ]
    captions = [
        f"[{ch.upper()} DRAFT · {voice}] {hooks[0]}. Details & pricing: [VERIFY PRICE] [VERIFY SPECS].",
        f"[{ch.upper()} DRAFT · {voice}] {hooks[1]}. Check fitment/suitability before buying [VERIFY DETAILS].",
    ]
    ctas = [
        spec.primary_cta_style,
        "Save this guide",
        "Comment with your question",
        "Tap link in bio [VERIFY CTA LINK]",
    ]
    return CreativeAsset(
        channel=ch,
        hooks=hooks,
        caption_variants=captions,
        cta_variants=ctas[:3],
        creative_direction=f"Use native {', '.join(spec.formats)} format matching {brand}'s '{voice}' voice.",
        status="draft_requires_human_review",
    )


def build_ab_test_plan(
    *,
    brand_name: str,
    hypothesis: str,
    primary_metric: str = "CTR",
    guardrail_metrics: list[str] | None = None,
    audience: str = "Core target segment",
) -> dict[str, Any]:
    """Generate a structured A/B testing specification (no fabricated outcomes)."""
    return {
        "brand_name": brand_name,
        "hypothesis": hypothesis,
        "variants": ["Control (A): Benefit-led hook", "Variant (B): Problem-agitation hook"],
        "primary_metric": primary_metric,
        "guardrail_metrics": guardrail_metrics or ["CPC", "Landing Page View Rate", "Negative Feedback Rate"],
        "audience_setup": f"Even 50/50 split within: {audience}",
        "success_criteria": f"Statistically meaningful lift in {primary_metric} over a minimum 7-day test window without violating guardrails.",
        "decision_rules": "Pause loser after minimum sample size is reached; verify unit economics before scaling winner.",
        "status": "planned_not_run",
    }


def build_budget_scenarios(total_budget_inr: float, channels: list[str]) -> dict[str, Any]:
    """Return transparent scenario-based budget allocations (never predictive guarantees)."""
    if not math.isfinite(total_budget_inr) or total_budget_inr <= 0 or not channels:
        raise ValueError("total_budget_inr must be positive and channels must be non-empty.")
    per_channel = round(total_budget_inr / len(channels), 2)
    return {
        "is_simulation": True,
        "disclaimer": "Illustrative allocation assumptions only — not predicted or guaranteed campaign performance.",
        "total_budget_inr": round(total_budget_inr, 2),
        "even_split": {ch: per_channel for ch in channels},
        "scenarios": {
            "conservative_test": round(total_budget_inr * 0.5, 2),
            "baseline_plan": round(total_budget_inr, 2),
            "scale_reserve": round(total_budget_inr * 1.25, 2),
        },
    }


def build_campaign_package(
    brief: dict[str, Any],
    *,
    strategy_md: str,
    instagram_calendar_md: str,
    channels: list[str] | None = None,
    total_budget_inr: float = 10000.0,
    research: ResearchReport | None = None,
    strategy: dict[str, Any] | None = None,
    governance_record: dict[str, Any] | None = None,
    analytics_recommendations: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Assemble a unified multi-channel CampaignPackage integrated with Phases 2–5."""
    selected = [c.lower() for c in (channels or brief.get("platforms", ["instagram"]))]
    unsupported = [c for c in selected if c not in SUPPORTED_CHANNELS]
    if unsupported:
        raise ValueError(f"Unsupported studio channel(s): {unsupported}")

    brand = brief["brand_name"]
    audience = brief["target_audience"]
    voice = brief["brand_voice"]
    creative_variants = {ch: generate_channel_asset(brief, ch).model_dump() for ch in selected}

    # Phase 2/3 evidence traceability (never invent IDs)
    valid_ev_ids = {ev.claim_id for ev in research.evidence_registry} if research else set()
    raw_cited = list((strategy or {}).get("evidence_ids_cited", []))
    evidence_ids_cited = (
        [eid for eid in raw_cited if eid in valid_ev_ids] if research else raw_cited
    )
    is_illustrative = bool(
        (strategy or {}).get("is_illustrative", False)
        or (
            research is not None
            and any("fixture://" in e.source_ref.lower() for e in research.evidence_registry)
        )
    )

    # Phase 4 governance state propagation (never auto-publish)
    gov_status = str((governance_record or {}).get("governance_status", "DRAFT"))
    approval_eligible = bool((governance_record or {}).get("approval_eligible", False))
    ready_to_publish = (gov_status == "APPROVED") and approval_eligible

    # Phase 5 analytics optimization inputs
    opt_inputs = [
        str(r.get("issue_or_opportunity", r)) if isinstance(r, dict) else str(r)
        for r in (analytics_recommendations or [])
    ]

    return {
        "package_id": stable_id("camp", f"{brand.lower()}:{','.join(selected)}"),
        "brand_name": brand,
        "brand_voice": voice,
        "brand_voice_applied": all(voice in v["creative_direction"] for v in creative_variants.values()),
        "strategy_reference": strategy_md,
        "instagram_calendar_md": instagram_calendar_md,
        "channels": selected,
        "channel_specs": {ch: CHANNEL_SPECS[ch].model_dump() for ch in selected},
        "campaign_brief": build_campaign_brief(brief, channels=selected),
        "creative_variants": creative_variants,
        "ab_test_plan": build_ab_test_plan(
            brand_name=brand,
            hypothesis=f"Problem-first hooks outperform generic product intros for {audience}.",
            audience=audience,
        ),
        "budget_allocation": build_budget_scenarios(total_budget_inr, selected),
        "kpi_plan": ["CTR", "Saves/Shares", "Profile Visits", "DM/Link Inquiries"],
        "evidence_ids_cited": evidence_ids_cited,
        "is_illustrative": is_illustrative,
        "governance_status": gov_status,
        "approval_eligible": approval_eligible,
        "optimization_inputs": opt_inputs,
        "status": "approved_ready" if ready_to_publish else "draft_requires_human_review",
        "ready_to_publish": ready_to_publish,
    }


def export_campaign_package_json(pkg: dict[str, Any]) -> str:
    """Export a CampaignPackage deterministically as formatted JSON."""
    return json.dumps(pkg, indent=2)


def format_campaign_package_markdown(pkg: dict[str, Any]) -> str:
    """Render an inspectable Markdown overview of a CampaignPackage."""
    lines = [
        f"# Campaign Package — {pkg['brand_name']} (Draft)",
        "",
        "> **Notice:** Generated drafts and simulated budget scenarios only. Not published or guaranteed.",
        "",
        f"- **Package ID:** `{pkg['package_id']}`",
        f"- **Channels:** {', '.join(pkg['channels'])}",
        f"- **Ready to Publish:** `{pkg['ready_to_publish']}`",
        "",
        "## Budget Allocation (Simulated)",
        f"- Total INR: `{pkg['budget_allocation']['total_budget_inr']}`",
        *(f"- `{ch}`: `INR {amt}`" for ch, amt in pkg["budget_allocation"]["even_split"].items()),
        "",
        "## A/B Test Plan",
        f"- **Hypothesis:** {pkg['ab_test_plan']['hypothesis']}",
        f"- **Primary Metric:** {pkg['ab_test_plan']['primary_metric']}",
        f"- **Guardrails:** {', '.join(pkg['ab_test_plan']['guardrail_metrics'])}",
        "",
        "## Creative Variant Count",
        *(f"- `{ch}`: {len(v['hooks'])} hooks, {len(v['caption_variants'])} caption variants, {len(v['cta_variants'])} CTAs" for ch, v in pkg["creative_variants"].items()),
    ]
    return "\n".join(lines) + "\n"
