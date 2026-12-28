"""Configurable brand brief loader and validator."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

REQUIRED_BRIEF_FIELDS = (
    "brand_name",
    "brand_description",
    "product_category",
    "target_audience",
    "marketing_objective",
    "brand_voice",
    "content_pillars",
    "platforms",
    "campaign_duration",
)

VERIFIED_INFO_KEYS = (
    "pricing",
    "discount_codes",
    "stock_levels",
    "influencer_partnerships",
    "customer_testimonials",
    "specifications",
    "guarantees",
    "deadlines",
)

DEFAULT_BRIEF: dict[str, Any] = {
    "brand_name": "MotoGear",
    "brand_description": "Indian e-commerce brand selling bike and car accessories.",
    "product_category": "Bike and Car Accessories (E-Commerce)",
    "target_audience": "18-35 year old bike and car owners in India",
    "marketing_objective": "Build Instagram reach and drive qualified store visits over one month",
    "brand_voice": "Practical, direct, and helpful without hype",
    "content_pillars": [
        "Practical DIY & Fitment Guides",
        "Everyday Commute & Road-Trip Utility",
        "Product Care & Buyer Education",
    ],
    "platforms": ["Instagram"],
    "campaign_duration": "7-day content sprint",
    "verified_info": {
        "pricing": [],
        "discount_codes": [],
        "stock_levels": [],
        "influencer_partnerships": [],
        "customer_testimonials": [],
        "specifications": [],
        "guarantees": [],
        "deadlines": [],
        "notes": "",
    },
}


class BriefValidationError(ValueError):
    """Raised when a brand brief is missing required fields or has invalid types."""


def _normalize_verified_info(raw: Any) -> dict[str, Any]:
    if raw is None:
        raw = {}
    if not isinstance(raw, dict):
        raise BriefValidationError("verified_info must be a JSON object when provided.")

    normalized: dict[str, Any] = {}
    for key in VERIFIED_INFO_KEYS:
        val = raw.get(key, [])
        if val is None:
            normalized[key] = []
        elif isinstance(val, list):
            normalized[key] = [str(item).strip() for item in val if str(item).strip()]
        else:
            raise BriefValidationError(f"verified_info.{key} must be a list of strings.")

    notes = raw.get("notes", "")
    normalized["notes"] = "" if notes is None else str(notes).strip()
    return normalized


def validate_brief(data: dict[str, Any], *, apply_defaults: bool = False) -> dict[str, Any]:
    """Validate a brand brief dictionary and return a normalized copy."""
    if not isinstance(data, dict):
        raise BriefValidationError("Brand brief must be a JSON object.")

    brief: dict[str, Any] = copy.deepcopy(DEFAULT_BRIEF) if apply_defaults else {}
    for key, value in data.items():
        brief[key] = copy.deepcopy(value)

    errors: list[str] = []
    for field in REQUIRED_BRIEF_FIELDS:
        if field not in brief or brief[field] is None:
            errors.append(f"Missing required field: '{field}'")
            continue

        val = brief[field]
        if field in ("content_pillars", "platforms"):
            if not isinstance(val, list) or not [str(x).strip() for x in val if str(x).strip()]:
                errors.append(f"Field '{field}' must be a non-empty list of strings.")
            else:
                brief[field] = [str(x).strip() for x in val if str(x).strip()]
        else:
            if not isinstance(val, str) or not val.strip():
                errors.append(f"Field '{field}' must be a non-empty string.")
            else:
                brief[field] = val.strip()

    try:
        brief["verified_info"] = _normalize_verified_info(brief.get("verified_info"))
    except BriefValidationError as exc:
        errors.append(str(exc))

    if errors:
        raise BriefValidationError("; ".join(errors))

    return brief


def load_brief(path: str | Path, *, apply_defaults: bool = False) -> dict[str, Any]:
    """Load and validate a brand brief JSON file."""
    brief_path = Path(path)
    if not brief_path.exists():
        raise BriefValidationError(f"Brief file not found: {brief_path}")

    try:
        raw = json.loads(brief_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise BriefValidationError(f"Invalid JSON in brief file {brief_path}: {exc}") from exc

    return validate_brief(raw, apply_defaults=apply_defaults)


from .schemas import BrandBriefModel, VerifiedInfoModel, stable_id


def to_brief_model(brief: dict[str, Any]) -> BrandBriefModel:
    """Convert a validated brief dict into a typed Pydantic BrandBriefModel with stable project_id."""
    validated = validate_brief(brief)
    pid = str(validated.get("project_id") or stable_id("proj", validated["brand_name"].lower()))
    return BrandBriefModel(
        project_id=pid,
        brand_name=validated["brand_name"],
        brand_description=validated["brand_description"],
        product_category=validated["product_category"],
        target_audience=validated["target_audience"],
        marketing_objective=validated["marketing_objective"],
        brand_voice=validated["brand_voice"],
        content_pillars=validated["content_pillars"],
        platforms=validated["platforms"],
        campaign_duration=validated["campaign_duration"],
        verified_info=VerifiedInfoModel(**validated["verified_info"]),
    )


def to_crew_inputs(brief: dict[str, Any]) -> dict[str, str]:
    """Convert a validated brief into flat string placeholders for CrewAI tasks."""
    validated = validate_brief(brief)
    verified = validated["verified_info"]
    verified_lines: list[str] = []
    for key in VERIFIED_INFO_KEYS:
        items = verified.get(key, [])
        if items:
            verified_lines.append(f"- {key}: {', '.join(items)}")
    if verified.get("notes"):
        verified_lines.append(f"- notes: {verified['notes']}")

    verified_summary = (
        "\n".join(verified_lines)
        if verified_lines
        else "None provided. Do not invent prices, discount codes, stock counts, influencers, testimonials, specifications, guarantees, or deadlines; use [VERIFY ...] placeholders."
    )

    return {
        "brand": f"{validated['brand_name']} — {validated['brand_description']}",
        "brand_name": validated["brand_name"],
        "brand_description": validated["brand_description"],
        "product_category": validated["product_category"],
        "audience": validated["target_audience"],
        "goal": validated["marketing_objective"],
        "brand_voice": validated["brand_voice"],
        "content_pillars": "; ".join(validated["content_pillars"]),
        "platforms": ", ".join(validated["platforms"]),
        "campaign_duration": validated["campaign_duration"],
        "verified_facts": verified_summary,
    }
