"""Phase 5: Deterministic Marketing Analytics and Optimization Engine.

Preserves backward compatibility for ``parse_analytics_csv()`` while adding JSON/dict
ingestion, full KPI definitions (CTR, CPC, CPM, CPA, CVR, ROAS, CPL, AOV, Frequency),
period/campaign/segment comparisons, anomaly detection, and evidence-backed
recommendations that never execute external account changes.
"""

from __future__ import annotations

import csv
import io
import json
import math
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from .schemas import stable_id

DEFAULT_COLUMN_ALIASES: dict[str, list[str]] = {
    "date": ["date", "day", "reporting starts"],
    "platform": ["platform", "channel", "source"],
    "campaign": ["campaign", "campaign name", "campaign_name"],
    "ad_group": ["ad group", "ad set", "ad_group", "ad_set"],
    "ad_creative": ["ad", "creative", "ad name", "ad_creative"],
    "audience": ["audience", "segment", "audience segment"],
    "device": ["device", "device platform"],
    "placement": ["placement"],
    "currency": ["currency", "currency code"],
    "attribution_window": ["attribution window", "attribution_window"],
    "timezone": ["timezone", "time zone"],
    "impressions": ["impressions", "impr."],
    "reach": ["reach"],
    "clicks": ["clicks", "clicks (all)"],
    "link_clicks": ["link clicks", "link_clicks"],
    "spend": ["spend", "amount spent", "cost", "ad spend"],
    "conversions": ["conversions", "purchases", "results", "key events"],
    "conversion_value": ["conversion value", "conversion_value", "conv. value"],
    "revenue": ["revenue", "purchase conversion value", "total revenue"],
    "orders": ["orders", "purchase count"],
    "leads": ["leads", "lead count"],
    "engagements": ["engagements", "post engagements", "interactions"],
}

KPI_DEFINITIONS: dict[str, dict[str, str]] = {
    "ctr_pct": {"numerator": "clicks", "denominator": "impressions", "unit": "%"},
    "cpc": {"numerator": "spend", "denominator": "clicks", "unit": "currency/click"},
    "cpm": {"numerator": "spend", "denominator": "impressions / 1000", "unit": "currency/1k impressions"},
    "cpa": {"numerator": "spend", "denominator": "conversions", "unit": "currency/conversion"},
    "conversion_rate_pct": {"numerator": "conversions", "denominator": "clicks", "unit": "%"},
    "roas": {"numerator": "revenue", "denominator": "spend", "unit": "ratio (x)"},
    "mer": {"numerator": "revenue", "denominator": "spend", "unit": "ratio (x)"},
    "cpl": {"numerator": "spend", "denominator": "leads", "unit": "currency/lead"},
    "aov": {"numerator": "revenue", "denominator": "orders", "unit": "currency/order"},
    "frequency": {"numerator": "impressions", "denominator": "reach", "unit": "impressions/person"},
    "engagement_rate_pct": {"numerator": "engagements", "denominator": "impressions", "unit": "%"},
}

ConfidenceLevel = Literal["high", "medium", "low", "insufficient_data"]


class OptimizationRecommendation(BaseModel):
    recommendation_id: str = Field(default_factory=lambda: stable_id("rec"))
    priority: Literal["high", "medium", "low"]
    affected_entity: str
    issue_or_opportunity: str
    supporting_metrics: dict[str, float | None] = Field(default_factory=dict)
    data_references: list[str] = Field(default_factory=list)
    reasoning: str
    expected_impact_hypothesis: str
    confidence: ConfidenceLevel
    recommended_experiment: str
    measurement_criteria: str
    requires_human_review: bool = True


def _to_float(raw: Any) -> float | None:
    if raw is None or isinstance(raw, bool):
        return None
    s = str(raw).strip().replace(",", "").replace("₹", "").replace("$", "")
    if not s:
        return None
    try:
        val = float(s)
    except ValueError:
        return None
    return val if math.isfinite(val) else None


def _is_valid_date(raw: str) -> bool:
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%m/%d/%Y", "%d-%m-%Y"):
        try:
            datetime.strptime(raw.strip(), fmt)
            return True
        except ValueError:
            continue
    return False


def _safe_div(num: float | None, den: float | None, multiplier: float = 1.0) -> float | None:
    if num is None or den is None or den <= 0:
        return None
    return round((num / den) * multiplier, 4)


def calculate_kpis(
    *,
    spend: float | None = None,
    impressions: float | None = None,
    reach: float | None = None,
    clicks: float | None = None,
    conversions: float | None = None,
    revenue: float | None = None,
    orders: float | None = None,
    leads: float | None = None,
    engagements: float | None = None,
) -> dict[str, float | None]:
    """Deterministically compute KPIs. Missing inputs or zero denominators return None."""
    return {
        "ctr_pct": _safe_div(clicks, impressions, 100.0),
        "cpc": _safe_div(spend, clicks),
        "cpm": _safe_div(spend, impressions, 1000.0),
        "cpa": _safe_div(spend, conversions),
        "conversion_rate_pct": _safe_div(conversions, clicks, 100.0),
        "roas": _safe_div(revenue, spend),
        "mer": _safe_div(revenue, spend),
        "cpl": _safe_div(spend, leads),
        "aov": _safe_div(revenue, orders),
        "frequency": _safe_div(impressions, reach),
        "engagement_rate_pct": _safe_div(engagements, impressions, 100.0),
    }


def _aggregate_rows(rows: list[dict[str, Any]], *, source_name: str, data_label: str, currencies: list[str]) -> dict[str, Any]:
    metric_keys = ("impressions", "reach", "clicks", "link_clicks", "spend", "conversions", "conversion_value", "revenue", "orders", "leads", "engagements")
    totals = {k: 0.0 for k in metric_keys}
    present = {k: False for k in metric_keys}
    for row in rows:
        for k in metric_keys:
            val = row.get(k)
            if val is not None:
                totals[k] += float(val)
                present[k] = True

    def _opt(k: str) -> float | None:
        return round(totals[k], 2) if present[k] else None

    kpis = calculate_kpis(
        spend=_opt("spend"),
        impressions=_opt("impressions"),
        reach=_opt("reach"),
        clicks=_opt("clicks"),
        conversions=_opt("conversions"),
        revenue=_opt("revenue"),
        orders=_opt("orders"),
        leads=_opt("leads"),
        engagements=_opt("engagements"),
    )
    return {
        "source_name": source_name,
        "data_label": data_label,
        "row_count": len(rows),
        "currencies": currencies,
        **{k: _opt(k) for k in metric_keys},
        **kpis,
    }


def ingest_records(
    raw_rows: list[dict[str, Any]],
    *,
    source_name: str = "in_memory",
    data_label: str = "imported_user_data",
    column_map: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Validate, deduplicate, normalize, and compute KPIs from a list of record dicts."""
    if not raw_rows:
        return {"error": "Input dataset is empty.", "mapped_columns": {}, "rows": [], "summary": {}, "recommendations": [], "structured_recommendations": [], "issues": ["Empty dataset."]}

    all_headers: list[str] = []
    for r in raw_rows:
        for h in r.keys():
            if h not in all_headers:
                all_headers.append(h)

    lower_headers = {h.strip().lower(): h for h in all_headers if isinstance(h, str)}
    resolved: dict[str, str] = {}
    for canonical, aliases in DEFAULT_COLUMN_ALIASES.items():
        if column_map and canonical in column_map and column_map[canonical] in all_headers:
            resolved[canonical] = column_map[canonical]
            continue
        for alias in aliases:
            if alias in lower_headers:
                resolved[canonical] = lower_headers[alias]
                break

    dim_keys = ("platform", "ad_group", "ad_creative", "audience", "device", "placement", "attribution_window", "timezone")
    metric_keys = ("impressions", "reach", "clicks", "link_clicks", "spend", "conversions", "conversion_value", "revenue", "orders", "leads", "engagements")

    issues: list[str] = []
    currencies: set[str] = set()
    attr_windows: set[str] = set()
    timezones: set[str] = set()
    seen_keys: set[tuple[str, ...]] = set()
    duplicate_count = 0
    rows: list[dict[str, Any]] = []

    for idx, raw_row in enumerate(raw_rows, start=1):
        date_val = str(raw_row.get(resolved.get("date", ""), "")).strip() if "date" in resolved else ""
        camp_val = str(raw_row.get(resolved.get("campaign", ""), "")).strip() if "campaign" in resolved else f"row_{idx}"
        curr_val = str(raw_row.get(resolved.get("currency", ""), "")).strip().upper() if "currency" in resolved else ""
        ad_val = str(raw_row.get(resolved.get("ad_creative", ""), "")).strip() if "ad_creative" in resolved else ""

        if curr_val:
            currencies.add(curr_val)
        if date_val and not _is_valid_date(date_val):
            issues.append(f"Row {idx}: invalid date format '{date_val}'.")

        dims: dict[str, str | None] = {}
        for dk in dim_keys:
            val = str(raw_row.get(resolved.get(dk, ""), "")).strip() if dk in resolved else ""
            dims[dk] = val or None
            if dk == "attribution_window" and val:
                attr_windows.add(val)
            if dk == "timezone" and val:
                timezones.add(val)

        dup_key = (
            date_val,
            (dims.get("platform") or "").lower(),
            camp_val.lower(),
            (dims.get("ad_group") or "").lower(),
            ad_val.lower(),
            (dims.get("audience") or "").lower(),
            (dims.get("device") or "").lower(),
            (dims.get("placement") or "").lower(),
        )
        if date_val and dup_key in seen_keys:
            duplicate_count += 1
            issues.append(f"Row {idx}: duplicate record for campaign '{camp_val}' on '{date_val}'.")
            continue
        seen_keys.add(dup_key)

        numeric: dict[str, float | None] = {}
        for mk in metric_keys:
            if mk not in resolved:
                numeric[mk] = None
                continue
            val = _to_float(raw_row.get(resolved[mk]))
            if val is None:
                issues.append(f"Row {idx}: missing or non-numeric '{mk}'.")
            elif val < 0:
                issues.append(f"Row {idx}: invalid negative '{mk}' ({val}).")
                val = None
            numeric[mk] = val

        kpis = calculate_kpis(
            spend=numeric["spend"],
            impressions=numeric["impressions"],
            reach=numeric["reach"],
            clicks=numeric["clicks"],
            conversions=numeric["conversions"],
            revenue=numeric["revenue"],
            orders=numeric["orders"],
            leads=numeric["leads"],
            engagements=numeric["engagements"],
        )
        rows.append({"campaign": camp_val, "date": date_val, "currency": curr_val or None, **dims, **numeric, **kpis})

    if len(currencies) > 1:
        issues.append(f"Currency mismatch detected across rows: {sorted(currencies)}.")
    if len(attr_windows) > 1:
        issues.append(f"Incompatible attribution windows detected: {sorted(attr_windows)}.")
    if len(timezones) > 1:
        issues.append(f"Multiple time zones detected: {sorted(timezones)}.")

    summary = _aggregate_rows(rows, source_name=source_name, data_label=data_label, currencies=sorted(currencies))
    structured_recs = generate_optimization_recommendations(summary, rows, issues=issues)
    text_recs = [r.issue_or_opportunity for r in structured_recs]

    return {
        "error": None,
        "mapped_columns": resolved,
        "rows": rows,
        "duplicate_count": duplicate_count,
        "summary": summary,
        "recommendations": text_recs,
        "structured_recommendations": [r.model_dump() for r in structured_recs],
        "issues": issues,
    }


def parse_analytics_csv(
    csv_text: str,
    *,
    source_name: str = "csv_import",
    data_label: str = "imported_user_data",
    column_map: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Parse, validate, and compute zero-safe metrics from campaign CSV data."""
    if not (csv_text or "").strip():
        return {"error": "CSV input is empty.", "rows": [], "summary": {}, "issues": ["Empty CSV."]}
    reader = csv.DictReader(io.StringIO(csv_text.strip()))
    if not reader.fieldnames:
        return {"error": "CSV is missing header row.", "rows": [], "summary": {}, "issues": ["Missing headers."]}
    return ingest_records(list(reader), source_name=source_name, data_label=data_label, column_map=column_map)


def ingest_json_records(
    json_text: str,
    *,
    source_name: str = "json_import",
    data_label: str = "imported_user_data",
    column_map: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Parse, validate, and compute zero-safe metrics from JSON array or {'records': [...]}."""
    try:
        parsed = json.loads(json_text)
    except json.JSONDecodeError as exc:
        return {"error": f"Invalid JSON: {exc}", "rows": [], "summary": {}, "issues": [f"Invalid JSON: {exc}"]}
    rows = parsed if isinstance(parsed, list) else parsed.get("records") if isinstance(parsed, dict) else None
    if not isinstance(rows, list):
        return {"error": "JSON must be a list of objects or {'records': [...]}.", "rows": [], "summary": {}, "issues": ["Invalid JSON shape."]}
    return ingest_records(rows, source_name=source_name, data_label=data_label, column_map=column_map)


def compare_segments(rows: list[dict[str, Any]], *, dimension: str = "campaign") -> dict[str, dict[str, Any]]:
    """Aggregate and compare rows grouped by any dimension (campaign, audience, device, ad_creative)."""
    grouped: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        key = str(row.get(dimension) or "unspecified")
        grouped.setdefault(key, []).append(row)
    return {
        key: _aggregate_rows(items, source_name=f"segment:{key}", data_label="grouped", currencies=sorted({str(r["currency"]) for r in items if r.get("currency")}))
        for key, items in grouped.items()
    }


def compare_campaigns(rows: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    return compare_segments(rows, dimension="campaign")


def compare_periods(period_a: list[dict[str, Any]], period_b: list[dict[str, Any]]) -> dict[str, Any]:
    """Compare two periods with explicit incompatible-currency check."""
    cur_a = {r.get("currency") for r in period_a if r.get("currency")}
    cur_b = {r.get("currency") for r in period_b if r.get("currency")}
    if cur_a and cur_b and cur_a != cur_b:
        return {"compatible": False, "reason": f"Currency mismatch: {sorted(cur_a)} vs {sorted(cur_b)}"}
    sum_a = _aggregate_rows(period_a, source_name="period_a", data_label="period", currencies=sorted(cur_a))
    sum_b = _aggregate_rows(period_b, source_name="period_b", data_label="period", currencies=sorted(cur_b))
    deltas: dict[str, float | None] = {}
    for k in ("spend", "impressions", "clicks", "conversions", "revenue", "ctr_pct", "cpc", "roas"):
        va, vb = sum_a.get(k), sum_b.get(k)
        deltas[k] = round(vb - va, 4) if (va is not None and vb is not None) else None
    return {"compatible": True, "period_a": sum_a, "period_b": sum_b, "deltas": deltas}


def analyze_trends(rows: list[dict[str, Any]], *, metric: str = "spend") -> dict[str, Any]:
    """Compute directional trend across sorted dates with minimum sample-size guard."""
    dated = sorted((r for r in rows if r.get("date") and r.get(metric) is not None), key=lambda x: str(x["date"]))
    if len(dated) < 3:
        return {"metric": metric, "direction": "insufficient_data", "sample_size": len(dated)}
    first, last = float(dated[0][metric]), float(dated[-1][metric])
    direction = "rising" if last > first else ("falling" if last < first else "flat")
    return {"metric": metric, "direction": direction, "sample_size": len(dated), "start_value": first, "end_value": last}


def analyze_budget_utilization(total_spend: float | None, budget: float | None) -> dict[str, Any]:
    if total_spend is None or budget is None or budget <= 0:
        return {"utilization_pct": None, "status": "unavailable"}
    pct = round((total_spend / budget) * 100.0, 2)
    status = "over_budget" if pct > 100 else ("on_track" if pct >= 80 else "under_paced")
    return {"utilization_pct": pct, "status": status}


def detect_anomalies(rows: list[dict[str, Any]], *, metric: str = "cpc", z_threshold: float = 2.0) -> list[dict[str, Any]]:
    """Flag numeric outliers using population z-score when at least 4 data points exist."""
    pts = [(r, float(r[metric])) for r in rows if r.get(metric) is not None]
    if len(pts) < 4:
        return []
    vals = [v for _, v in pts]
    mean = sum(vals) / len(vals)
    std = math.sqrt(sum((v - mean) ** 2 for v in vals) / len(vals))
    if std == 0:
        return []
    anomalies: list[dict[str, Any]] = []
    for row, val in pts:
        z = (val - mean) / std
        if abs(z) >= z_threshold:
            anomalies.append({"campaign": row.get("campaign"), "date": row.get("date"), "metric": metric, "value": val, "z_score": round(z, 2)})
    return anomalies


def compare_against_targets(summary: dict[str, Any], targets: dict[str, float]) -> dict[str, dict[str, Any]]:
    results: dict[str, dict[str, Any]] = {}
    for metric, target in targets.items():
        actual = summary.get(metric)
        results[metric] = {"actual": actual, "target": target, "met": (actual >= target) if actual is not None else None}
    return results


def generate_optimization_recommendations(
    summary: dict[str, Any],
    rows: list[dict[str, Any]],
    *,
    issues: list[str] | None = None,
) -> list[OptimizationRecommendation]:
    """Produce evidence-backed, human-reviewable recommendations (no fabricated uplift)."""
    recs: list[OptimizationRecommendation] = []
    impr = summary.get("impressions") or 0
    low_sample = impr < 500
    conf: ConfidenceLevel = "insufficient_data" if low_sample else ("medium" if not issues else "low")
    src = [str(summary.get("source_name", "dataset"))]

    if summary.get("ctr_pct") is not None and summary["ctr_pct"] < 1.0:
        recs.append(
            OptimizationRecommendation(
                priority="high",
                affected_entity="All campaigns (aggregate)",
                issue_or_opportunity="CTR is below 1.0% — test stronger first-line hooks or creative-audience alignment.",
                supporting_metrics={"ctr_pct": summary["ctr_pct"], "impressions": summary.get("impressions")},
                data_references=src,
                reasoning="Low click-through rate indicates potential weak hook relevance or audience mismatch.",
                expected_impact_hypothesis="Hypothesis only: testing sharper hooks may improve CTR (unquantified until tested).",
                confidence=conf,
                recommended_experiment="Run a 2-variant hook A/B test over 7 days with equal budget split.",
                measurement_criteria="Compare CTR without violating CPC or bounce-rate guardrails.",
            )
        )
    if summary.get("conversion_rate_pct") is not None and summary["conversion_rate_pct"] < 1.5:
        recs.append(
            OptimizationRecommendation(
                priority="high",
                affected_entity="All campaigns (aggregate)",
                issue_or_opportunity="Conversion rate is below 1.5% — audit landing page message match and offer clarity.",
                supporting_metrics={"conversion_rate_pct": summary["conversion_rate_pct"], "clicks": summary.get("clicks")},
                data_references=src,
                reasoning="Visitors click through but convert at a low rate; inspect friction or message mismatch.",
                expected_impact_hypothesis="Hypothesis only: aligning landing page headline with ad copy may lift CVR.",
                confidence=conf,
                recommended_experiment="Test landing-page headline and CTA alignment before scaling spend.",
                measurement_criteria="Track conversion rate and CPA over minimum viable click sample.",
            )
        )
    if summary.get("roas") is not None and summary["roas"] < 2.0:
        recs.append(
            OptimizationRecommendation(
                priority="medium",
                affected_entity="All campaigns (aggregate)",
                issue_or_opportunity="ROAS is below 2.0x — verify unit economics (GST, COGS, shipping, RTO) before scaling.",
                supporting_metrics={"roas": summary["roas"], "spend": summary.get("spend"), "revenue": summary.get("revenue")},
                data_references=src,
                reasoning="Surface ROAS below 2.0x leaves thin margin after D2C fulfillment and tax costs.",
                expected_impact_hypothesis="Hypothesis only: reallocating spend to higher-margin campaigns may improve profitability.",
                confidence=conf,
                recommended_experiment="Validate break-even CPA/ROAS per SKU prior to budget changes.",
                measurement_criteria="Measure contribution margin after ad spend and returns.",
            )
        )
    return recs
