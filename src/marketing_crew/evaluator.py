"""Deterministic 8-dimension quality and factual-verification evaluator."""

from __future__ import annotations

from typing import Any

from .validator import validate_calendar, validate_strategy

EVALUATION_DIMENSIONS = (
    "brand_relevance",
    "audience_relevance",
    "content_variety",
    "funnel_coverage",
    "cta_quality",
    "factual_accuracy",
    "repetition",
    "platform_suitability",
)

CRITICAL_CLAIM_TYPES = frozenset(
    {
        "unverified_price",
        "unverified_discount",
        "unverified_scarcity",
        "unverified_endorsement",
        "unverified_guarantee",
    }
)


def evaluate_outputs(
    brief: dict[str, Any],
    strategy_md: str,
    calendar_md: str,
) -> dict[str, Any]:
    """Evaluate content quality (8 dimensions) separately from factual completeness & readiness."""
    strat = validate_strategy(strategy_md)
    cal = validate_calendar(calendar_md, brief)
    rows = cal["rows"]

    brand_name = brief["brand_name"].lower()
    audience_terms = [w for w in brief["target_audience"].lower().split() if len(w) > 3]
    platforms = [p.lower() for p in brief["platforms"]]

    combined_text = f"{strategy_md}\n{calendar_md}".lower()

    # 1. Brand relevance
    brand_mentions = combined_text.count(brand_name)
    pillar_hits = sum(
        1
        for p in brief["content_pillars"]
        if any(tok in combined_text for tok in p.lower().split() if len(tok) > 4)
    )
    brand_score = min(100, 40 + min(30, brand_mentions * 5) + min(30, pillar_hits * 10))
    brand_note = f"Brand '{brief['brand_name']}' referenced {brand_mentions}x; {pillar_hits}/{len(brief['content_pillars'])} content pillars reflected."

    # 2. Audience relevance
    aud_hits = sum(1 for term in audience_terms if term in combined_text)
    aud_ratio = aud_hits / max(1, len(audience_terms))
    aud_score = min(100, int(45 + aud_ratio * 55))
    aud_note = f"Matched {aud_hits}/{len(audience_terms)} audience descriptor terms from '{brief['target_audience']}'."

    # 3. Content variety
    formats = {row.get("content_format", "").split("(")[0].strip().lower() for row in rows if row.get("content_format")}
    variety_score = min(100, 25 + len(formats) * 25) if rows else 0
    variety_note = f"{len(formats)} distinct content format(s) used across {len(rows)} day(s)."

    # 4. Funnel coverage
    stages_text = " ".join(row.get("funnel_stage", "").lower() for row in rows)
    funnel_stages = [s for s in ("awareness", "consideration", "conversion", "community", "retention") if s in stages_text]
    funnel_score = min(100, 20 + len(funnel_stages) * 20) if rows else 0
    funnel_note = f"Covered {len(funnel_stages)} funnel stage(s): {', '.join(funnel_stages) if funnel_stages else 'none'}."

    # 5. CTA quality
    ctas = [row.get("cta", "").strip() for row in rows if row.get("cta", "").strip()]
    bad_cta_count = sum(1 for c in cal["flagged_claims"] if c["type"] == "unrealistic_cta")
    cta_score = max(0, min(100, int((len(ctas) / 7) * 100) - bad_cta_count * 25))
    cta_note = f"{len(ctas)}/7 days include CTAs; {bad_cta_count} unrealistic/deprecated CTA flag(s)."

    # 6. Factual accuracy (no unsupported claims)
    claim_flags = [c for c in cal["flagged_claims"] if c["type"] != "unrealistic_cta"]
    factual_score = max(0, 100 - len(claim_flags) * 18)
    factual_note = (
        f"{len(claim_flags)} unsupported factual claim(s) flagged; {cal['placeholder_count']} [VERIFY ...] placeholder(s) awaiting verification."
    )

    # 7. Repetition
    rep_count = len(cal["duplicate_flags"])
    rep_score = max(0, 100 - rep_count * 25)
    rep_note = "No duplicate hooks or repetitive captions detected." if rep_count == 0 else f"{rep_count} repetition issue(s) flagged."

    # 8. Platform suitability
    plat_hits = sum(
        1
        for row in rows
        if any(p in row.get("day_platform", "").lower() for p in platforms) and "#" in row.get("hashtags", "")
    )
    plat_score = max(0, min(100, int((plat_hits / 7) * 100) - bad_cta_count * 15))
    plat_note = f"{plat_hits}/7 rows specify target platform ({', '.join(brief['platforms'])}) and hashtags."

    dimensions = {
        "brand_relevance": {"score": brand_score, "explanation": brand_note},
        "audience_relevance": {"score": aud_score, "explanation": aud_note},
        "content_variety": {"score": variety_score, "explanation": variety_note},
        "funnel_coverage": {"score": funnel_score, "explanation": funnel_note},
        "cta_quality": {"score": cta_score, "explanation": cta_note},
        "factual_accuracy": {"score": factual_score, "explanation": factual_note},
        "repetition": {"score": rep_score, "explanation": rep_note},
        "platform_suitability": {"score": plat_score, "explanation": plat_note},
    }

    content_quality_score = round(sum(d["score"] for d in dimensions.values()) / len(dimensions), 1)

    unresolved_placeholders = cal["placeholder_count"]
    placeholders = cal.get("placeholders", [])
    critical_claims = [c for c in cal["flagged_claims"] if c["type"] in CRITICAL_CLAIM_TYPES]
    critical_failure = len(critical_claims) > 0

    factual_completeness_score = max(0, 100 - unresolved_placeholders * 6 - len(cal["flagged_claims"]) * 20)

    flagged_issues: list[str] = []
    if not strat["valid"]:
        flagged_issues.append(f"Strategy missing sections: {', '.join(strat['missing_sections']) or 'insufficient length'}")
    if not cal["has_disclaimer"]:
        flagged_issues.append("Calendar is missing the required fictional/illustrative draft disclaimer.")
    flagged_issues.extend(cal["missing_fields"])
    flagged_issues.extend(item["message"] for item in cal["flagged_claims"])
    flagged_issues.extend(cal["duplicate_flags"])

    warnings: list[str] = []
    if unresolved_placeholders > 0:
        warnings.append(
            f"Contains {unresolved_placeholders} unresolved [VERIFY ...] placeholder(s) — NOT ready for publication until verified by a human."
        )
    for item in cal["flagged_claims"]:
        prefix = "CRITICAL" if item["type"] in CRITICAL_CLAIM_TYPES else "WARNING"
        warnings.append(f"[{prefix}] {item['message']}")

    ready_to_publish = (not critical_failure) and (unresolved_placeholders == 0) and (len(flagged_issues) == 0)

    if critical_failure:
        status = "CRITICAL_FAILURE_UNVERIFIED_CLAIMS"
    elif flagged_issues:
        status = "NEEDS_HUMAN_REVIEW"
    elif unresolved_placeholders > 0:
        status = "DRAFT_REQUIRES_VERIFICATION"
    else:
        status = "READY_FOR_HUMAN_SIGN_OFF"

    return {
        "brand_name": brief["brand_name"],
        "overall_score": content_quality_score,
        "content_quality_score": content_quality_score,
        "factual_completeness_score": factual_completeness_score,
        "status": status,
        "ready_to_publish": ready_to_publish,
        "critical_failure": critical_failure,
        "needs_human_approval": True,
        "strategy_valid": strat["valid"],
        "calendar_valid_structure": cal["valid_structure"],
        "placeholder_count": unresolved_placeholders,
        "unresolved_placeholders": unresolved_placeholders,
        "placeholders": placeholders,
        "warnings": warnings,
        "dimensions": dimensions,
        "flagged_issues": flagged_issues,
    }


def format_evaluation_markdown(report: dict[str, Any]) -> str:
    """Format an evaluation report distinguishing content quality from factual verification."""
    lines = [
        f"# Evaluation Report — {report['brand_name']} (Generated Draft)",
        "",
        "> **Publication Readiness:** `NOT READY FOR PUBLICATION` (`ready_to_publish: "
        + str(report["ready_to_publish"]).lower()
        + "`, `needs_human_approval: true`).",
        "",
        "## 1. Content Quality vs. Factual Verification",
        "",
        f"- **Content Quality Score (8 Dimensions):** {report['content_quality_score']} / 100",
        f"- **Factual Completeness Score:** {report['factual_completeness_score']} / 100",
        f"- **Evaluation Status:** `{report['status']}`",
        f"- **Critical Factual Failure:** `{report['critical_failure']}`",
        f"- **Ready to Publish:** `{report['ready_to_publish']}`",
        f"- **Strategy Sections Valid:** `{report['strategy_valid']}`",
        f"- **7-Day Calendar Structure Valid:** `{report['calendar_valid_structure']}`",
        f"- **Unresolved `[VERIFY ...]` Placeholders:** `{report['unresolved_placeholders']}`",
        "",
        "## 2. Content Quality Dimension Scores",
        "",
        "| Dimension | Score | Explanation |",
        "|---|---:|---|",
    ]
    for name, data in report["dimensions"].items():
        label = name.replace("_", " ").title()
        lines.append(f"| {label} | {data['score']}/100 | {data['explanation']} |")

    lines.extend(["", "## 3. Unresolved Placeholders"])
    if report["placeholders"]:
        lines.append("- Count: `" + str(report["unresolved_placeholders"]) + "` (" + ", ".join(report["placeholders"]) + ")")
    else:
        lines.append("- None.")

    lines.extend(["", "## 4. Warnings & Critical Flags"])
    if report["warnings"]:
        lines.extend(f"- {w}" for w in report["warnings"])
    else:
        lines.append("- None.")

    lines.extend(["", "## 5. Flagged Structural & Claim Issues"])
    if report["flagged_issues"]:
        lines.extend(f"- {issue}" for issue in report["flagged_issues"])
    else:
        lines.append("- None. All structural and repetition checks passed; human verification of `[VERIFY ...]` placeholders is still required.")

    return "\n".join(lines) + "\n"
