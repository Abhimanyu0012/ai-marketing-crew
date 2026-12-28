"""Deterministic structure, repetition, and factual-claim validator."""

from __future__ import annotations

import re
from typing import Any

REQUIRED_STRATEGY_SECTIONS = (
    "Audience Personas",
    "Pain Points",
    "Brand Positioning",
    "Content Pillars",
    "Funnel Strategy",
    "Weekly Objectives",
    "Suggested KPIs",
)

REQUIRED_CALENDAR_FIELDS = (
    "day_platform",
    "funnel_stage",
    "content_format",
    "creative_concept_hook",
    "full_caption",
    "cta",
    "hashtags",
    "visual_direction",
    "kpi_to_monitor",
)

_HEADER_ALIASES = {
    "day / platform": "day_platform",
    "day/platform": "day_platform",
    "day": "day_platform",
    "funnel stage": "funnel_stage",
    "content format": "content_format",
    "post type": "content_format",
    "creative concept & hook": "creative_concept_hook",
    "creative concept and hook": "creative_concept_hook",
    "idea & hook": "creative_concept_hook",
    "full caption": "full_caption",
    "cta": "cta",
    "call-to-action": "cta",
    "call to action": "cta",
    "hashtags": "hashtags",
    "visual direction": "visual_direction",
    "image / video description": "visual_direction",
    "kpi to monitor": "kpi_to_monitor",
    "kpi": "kpi_to_monitor",
}

_CLAIM_PATTERNS: list[tuple[str, str, re.Pattern[str], str]] = [
    (
        "unverified_price",
        "pricing",
        re.compile(r"(?:₹\s?\d[\d,]*|\bRs\.?\s?\d[\d,]*|\bINR\s?\d[\d,]*)", re.IGNORECASE),
        "Contains unverified pricing figure",
    ),
    (
        "unverified_discount",
        "discount_codes",
        re.compile(r"(?:\b\d+\s?%\s*off\b|\buse code\s+[A-Z0-9_-]{3,}\b|\bpromo code\b)", re.IGNORECASE),
        "Contains unverified discount or promo code",
    ),
    (
        "unverified_scarcity",
        "stock_levels",
        re.compile(r"(?:\bonly\s+\d+\s+(?:left|kits?|units?|remaining)\b|\b\d+\s+kits?\s+remain\b|\blimited\s+(?:stock|drop)\b)", re.IGNORECASE),
        "Contains unverified stock or scarcity claim",
    ),
    (
        "unverified_deadline",
        "deadlines",
        re.compile(r"(?:\bvalid\s+\d+\s*hrs?\b|\b24[-\s]?hr\b|\b48[-\s]?hr\b|\bsale ends\b|\bends tomorrow\b|\b(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\s+\d{1,2}\b)", re.IGNORECASE),
        "Contains arbitrary deadline or promo date",
    ),
    (
        "unverified_endorsement",
        "customer_testimonials",
        re.compile(r"(?:\b(?:she|he)\s+says\b|@[A-Za-z0-9_]+\s+(?:crack|unbox|recommends?)|\bmeet\s+[A-Z][a-z]+\b)", re.IGNORECASE),
        "Contains unverified influencer or customer endorsement",
    ),
    (
        "unverified_guarantee",
        "guarantees",
        re.compile(r"(?:\bstays safer\b|\bnoise[-\s]?cancelling\b|\banti[-\s]?theft\b|\b100%\s+waterproof\b|\bguaranteed\b)", re.IGNORECASE),
        "Contains unsupported safety or performance guarantee",
    ),
    (
        "unrealistic_cta",
        "notes",
        re.compile(r"\bswipe up\b", re.IGNORECASE),
        "Uses deprecated or unrealistic platform CTA ('Swipe Up')",
    ),
]

_PLACEHOLDER_PATTERN = re.compile(r"\[VERIFY[^\]]*\]", re.IGNORECASE)


def _strip_md(text: str) -> str:
    return re.sub(r"[*_`]", "", text).strip()


def validate_strategy(strategy_md: str) -> dict[str, Any]:
    """Check that strategy output includes all 7 required sections."""
    text = strategy_md or ""
    lowered = text.lower()
    missing = [sec for sec in REQUIRED_STRATEGY_SECTIONS if sec.lower() not in lowered]
    return {
        "valid": len(missing) == 0 and len(text.strip()) >= 120,
        "missing_sections": missing,
        "length": len(text.strip()),
    }


def parse_calendar_markdown(calendar_md: str) -> list[dict[str, str]]:
    """Parse a markdown table of calendar rows into normalized dictionaries."""
    lines = [line.strip() for line in (calendar_md or "").splitlines() if line.strip().startswith("|")]
    if len(lines) < 3:
        return []

    raw_headers = [_strip_md(cell).lower() for cell in lines[0].strip("|").split("|")]
    mapped_headers = [_HEADER_ALIASES.get(h, h.replace(" ", "_")) for h in raw_headers]

    rows: list[dict[str, str]] = []
    for line in lines[2:]:
        if set(line.replace("|", "").strip()) <= {"-", ":"}:
            continue
        cells = [cell.strip() for cell in line.strip("|").split("|")]
        if len(cells) < len(mapped_headers):
            cells.extend([""] * (len(mapped_headers) - len(cells)))
        row = {mapped_headers[i]: cells[i] for i in range(len(mapped_headers))}
        rows.append(row)
    return rows


def _is_verified_in_brief(match_text: str, verified_key: str, verified_info: dict[str, Any]) -> bool:
    if verified_key == "notes":
        return False
    verified_items = [str(item).lower() for item in verified_info.get(verified_key, [])]
    needle = match_text.strip().lower()
    return any(needle in item or item in needle for item in verified_items)


def _token_set(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]{3,}", text.lower()) if w not in {"the", "and", "for", "with", "your", "this", "that"}}


def validate_calendar(calendar_md: str, brief: dict[str, Any]) -> dict[str, Any]:
    """Validate 7-day structure, required fields, placeholders, repetition, and factual claims."""
    rows = parse_calendar_markdown(calendar_md)
    verified_info = brief.get("verified_info", {}) or {}
    has_disclaimer = "fictional" in (calendar_md or "").lower() or "illustrative" in (calendar_md or "").lower()

    missing_fields: list[str] = []
    flagged_claims: list[dict[str, Any]] = []
    duplicate_flags: list[str] = []
    placeholders: list[str] = []

    if len(rows) != 7:
        missing_fields.append(f"Expected 7 calendar rows (Day 1 to Day 7), found {len(rows)}.")

    seen_hooks: dict[str, int] = {}
    caption_tokens: list[tuple[int, set[str]]] = []

    for idx, row in enumerate(rows, start=1):
        for field in REQUIRED_CALENDAR_FIELDS:
            if not row.get(field, "").strip():
                missing_fields.append(f"Day {idx} missing required field '{field}'.")

        row_text = " ".join(row.values())
        placeholders.extend(_PLACEHOLDER_PATTERN.findall(row_text))

        for claim_type, verified_key, pattern, message in _CLAIM_PATTERNS:
            for match in pattern.finditer(row_text):
                matched = match.group(0)
                if not _is_verified_in_brief(matched, verified_key, verified_info):
                    flagged_claims.append(
                        {
                            "day": idx,
                            "type": claim_type,
                            "matched_text": matched,
                            "message": f"Day {idx}: {message} ('{matched}') — requires human approval or [VERIFY ...] placeholder.",
                        }
                    )

        hook_norm = re.sub(r"\W+", " ", _strip_md(row.get("creative_concept_hook", "")).lower()).strip()
        if hook_norm:
            if hook_norm in seen_hooks:
                duplicate_flags.append(f"Day {idx} duplicates hook/concept from Day {seen_hooks[hook_norm]}.")
            else:
                seen_hooks[hook_norm] = idx

        tokens = _token_set(row.get("full_caption", ""))
        for prev_day, prev_tokens in caption_tokens:
            if tokens and prev_tokens:
                overlap = len(tokens & prev_tokens) / max(1, len(tokens | prev_tokens))
                if overlap >= 0.72:
                    duplicate_flags.append(f"Day {idx} caption is overly repetitive with Day {prev_day} (similarity {overlap:.0%}).")
        caption_tokens.append((idx, tokens))

    return {
        "valid_structure": len(rows) == 7 and len(missing_fields) == 0,
        "row_count": len(rows),
        "has_disclaimer": has_disclaimer,
        "missing_fields": missing_fields,
        "flagged_claims": flagged_claims,
        "duplicate_flags": duplicate_flags,
        "placeholder_count": len(placeholders),
        "placeholders": placeholders,
        "rows": rows,
    }
