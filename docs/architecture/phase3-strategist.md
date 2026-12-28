# Phase 3 Architecture — Intelligence-Powered Marketing Strategist

## Purpose
Extends AI Marketing Crew with a modular, deterministic, evidence-linked strategist (`src/marketing_crew/strategist.py`) that translates Phase 2 `ResearchReport` outputs into defensible marketing decisions while preserving the original Phase 0 CrewAI sequential workflow and Phase 1 `runner.py`.

## Inputs & Outputs
- **Inputs:** Validated brand brief dict + Phase 2 `ResearchReport` (+ optional `require_approved_research=True` gate).
- **Outputs:**
  - Backward-compatible dict keys: `brand_name`, `research_id`, `evidence_ids_cited`, `missing_information`, `required_sections_present`, `strategy_md`.
  - Structured Phase 3 additions: `strategy_id`, `is_illustrative`, `evidence_completeness_status`, `decisions` (`list[StrategicDecision]`), `unsupported_recommendations`, and `structured_strategy` (`IntelligenceStrategyOutput` Pydantic v2 model).

## Modular Strategy Pipeline
1. `_index_evidence()` & `_filter_valid_evidence()` — drops nonexistent IDs from citations (never invents IDs) and deduplicates references.
2. `classify_confidence()` — deterministic mapping:
   - No valid evidence → `unverified`
   - Conflicting evidence → `low`
   - `observed_fact` (≥2 records) → `high`; (1 record) → `medium`
   - `estimate` / `interpretation` → `medium`
   - `hypothesis` → `low`
3. Independent decision builders: `prioritize_audience_segments()`, `develop_market_positioning()`, `develop_value_proposition()`, `develop_competitor_differentiation()`, `build_funnel_strategy()`, `prioritize_channels()`, `build_content_pillars()`, `build_kpi_framework()`, `build_risks_and_experiments()`.
4. `run_intelligence_workflow()` — optional Phase 2 → Phase 3 entry point keeping Phase 1 `runner.py` unchanged.

## Failure & Safeguard Handling
- **Synthetic/Illustrative Data:** Sets `is_illustrative=True` and prepends an explicit illustrative disclaimer banner so synthetic research is never presented as real-world market intelligence.
- **Empty / Partial / Conflicting / Unsupported Research:** Surfaces all gaps, conflicts, and `[VERIFY ...]` placeholders under `Risks and Assumptions` and `unsupported_recommendations`.
- **Human Approval Gate:** Raises `ValueError` if `require_approved_research=True` and `research.approved_by_human` is `False`.
