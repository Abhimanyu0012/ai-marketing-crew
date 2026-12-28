# Extension Plan — From Phase 0 Baseline to Full Platform

This plan preserves the existing CrewAI + Groq two-agent sequential workflow, JSONC configs, all 8 deterministic evaluation dimensions, examples, briefs, and tests while enabling incremental expansion.

---

## 1. Dual Execution Paths (Non-Breaking)

| Path | Flow | Requirement |
|---|---|---|
| **Existing Workflow (preserved)** | `BrandBrief → Strategy → 7-Day Instagram Calendar → 8-Dim Evaluation` | Always works even when research providers are unavailable |
| **Intelligence Workflow (new, Phase 2–6)** | `BrandBrief → Research → EvidenceRegistry → Strategy → Campaign Package → Extended Evaluation` | Additive; never replaces Path A |

---

## 2. Recommended Extension Points

1. **Packaging & Layout (Phase 1):**
   - Fix Hatchling wheel/editable config in `pyproject.toml` so `import marketing_crew` works without `sys.path` hacks.
   - Add subpackages under `src/marketing_crew/`: `schemas/`, `config/`, `providers/`, `services/`, `storage/`, `logging_utils.py`.
2. **Typed Domain Contracts (Phase 1):**
   - Wrap existing `dict` payloads with Pydantic v2 models (`pydantic 2.12.5` is already installed) while retaining `to_crew_inputs()` and dict/JSON serialization for backward compatibility.
3. **Provider Interfaces (Phase 1–2):**
   - `LLMProvider` (initial impl: `GroqLiteLLMProvider` wrapping existing `groq/openai/gpt-oss-120b` config)
   - `ResearchProvider` (user docs, manual competitor inputs, optional public API provider, mock provider for tests)
   - `StorageProvider` (local JSON/Markdown filesystem first; PostgreSQL/SQLAlchemy later in Phase 7)
   - `AnalyticsProvider` (CSV importer first in Phase 5)
4. **Evaluator Extension (Phase 4):**
   - Keep `evaluator.evaluate_outputs()` and its 8 dimension keys (`brand_relevance`, `audience_relevance`, `content_variety`, `funnel_coverage`, `cta_quality`, `factual_accuracy`, `repetition`, `platform_suitability`) intact.
   - Add a versioned research/governance evaluator layer alongside it (`evidence_coverage`, `source_traceability`, `source_freshness`, `conflicting_evidence`, `approval_state`, `review_history`).
5. **Multi-Channel Content Studio (Phase 6):**
   - Keep `content_calendar.md` and Instagram 7-day table output intact; add Facebook, LinkedIn, Email, Blog, Ad Copy, and A/B test planner as additive generators.

---

## 3. Risks of Breaking Existing Functionality & Mitigations

| Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|
| Changing `evaluator.py` return keys breaks existing tests or callers | Medium | High | Keep all existing keys (`overall_score`, `content_quality_score`, `factual_completeness_score`, `dimensions`, `status`, `ready_to_publish`) and add new fields only. |
| Renaming `crew.jsonc` task names breaks `context` handoff or `eval.jsonc` | Medium | High | Preserve `analyze_the_brand_brand_task` and `using_the_strategy_from_task`. |
| Changing `brief.to_crew_inputs()` keys breaks `.jsonc` `{placeholder}` interpolation | High | High | Keep all 11 existing placeholder keys (`brand`, `brand_name`, `brand_description`, `product_category`, `audience`, `goal`, `brand_voice`, `content_pillars`, `platforms`, `campaign_duration`, `verified_facts`). |
| Introducing hard dependencies on external research APIs breaks offline tests | Medium | High | Require provider DI with deterministic mock providers; default to honest partial reports when credentials are absent. |
| Hatchling `src/` fix accidentally excludes `agents/` or `crew.jsonc` from wheels | Low | Medium | Keep `agents/`, `briefs/`, `crew.jsonc`, `knowledge/`, `skills/` in build config and verify imports + `unittest`. |

---

## 4. Product KPIs to Track (Baseline First, No Arbitrary Targets Yet)

- Workflow completion rate
- Research evidence coverage
- Unsupported claim rate (`0` on cleaned MotoGear draft)
- Evaluation pass / `DRAFT_REQUIRES_VERIFICATION` rate
- Research-to-strategy traceability
- Workflow execution time
- Provider failure rate
- Human revision rate (`12` placeholders requiring human review on MotoGear draft)

---

## 5. Immediate Next Step

Stop after Phase 0 audit. Upon approval, implement **Phase 1 — Production Foundations** on a dedicated feature branch without altering existing Phase 0 baseline behavior.
