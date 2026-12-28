# Phase 5 Architecture — Marketing Analytics & Optimization Engine

## Purpose
Deterministic analytics engine (`src/marketing_crew/analytics.py`) for ingesting CSV/JSON/in-memory campaign data, computing zero-safe KPIs, comparing performance, detecting anomalies, and generating reviewable, hypothesis-labeled optimization recommendations without mutating external ad accounts.

## KPI Formulas (`KPI_DEFINITIONS`)
- `ctr_pct` = `(clicks / impressions) * 100`
- `cpc` = `spend / clicks`
- `cpm` = `(spend / impressions) * 1000`
- `cpa` = `spend / conversions`
- `conversion_rate_pct` = `(conversions / clicks) * 100`
- `roas` = `revenue / spend`
- `cpl` = `spend / leads`
- `aov` = `revenue / orders`
- `frequency` = `impressions / reach`
- `engagement_rate_pct` = `(engagements / impressions) * 100`

Zero denominators or missing inputs always return `None` (never fabricated `0`).

## Data Quality Safeguards
- Duplicate `(date, campaign, ad_creative)` detection.
- Invalid date format and negative metric detection.
- Currency mismatch, incompatible attribution window, and multiple timezone warnings.
- Sample-size guards for trends (`>= 3` dated points), anomaly detection (`>= 4` points), and recommendation confidence (`impressions < 500` → `insufficient_data`).

## Governance Integration
- Every `OptimizationRecommendation` carries `requires_human_review=True`, explicit `data_references`, and `expected_impact_hypothesis` labeled as a hypothesis (never guaranteed uplift or revenue projection).
- Strictly read/analyze only — zero external budget, bid, or campaign mutations.
