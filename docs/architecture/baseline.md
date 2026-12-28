# Baseline Verification Report — AI Marketing Crew (Phase 0)

- **Audited Commit:** `6550ff2`
- **Python Version:** `3.13.14` (within `pyproject.toml` range `>=3.10,<3.14`)
- **Date:** `2026-12-28`

---

## 1. Installed Dependencies vs. `pyproject.toml` / `uv.lock`

| Package | Required / Locked | Installed | Notes |
|---|---|---|---|
| `crewai` | `>=1.15.52,<2.0.0` (`1.15.52`) | `1.15.52` | Match |
| `crewai-cli` | `1.15.52` (transitive) | `1.15.52` | Script dir not on `PATH` |
| `crewai-core` | `1.15.52` (transitive) | `1.15.52` | Match |
| `crewai-tools` | `1.15.52` (extra) | `1.15.52` | Match |
| `litellm` | `>=1.113.4` (`1.113.4` in lock) | `1.115.1` | Newer compatible version installed |
| `pydantic` | transitive | `2.12.5` | Ready for Phase 1 domain schemas |
| `pydantic-settings` | transitive | `2.16.4` | Ready for Phase 1 structured config |
| `python-dotenv` | transitive | `1.2.4` | Ready for safe `.env` loading |
| `groq` | not required directly | `NOT INSTALLED` | Groq calls route via LiteLLM |
| `pytest` | not listed | `NOT INSTALLED` | Tests use stdlib `unittest` |

---

## 2. Automated Test Baseline

Command:
```powershell
python -m unittest discover -s tests -v
```
Result: **`Ran 12 tests in 0.040s — OK`** (`12` passed, `0` failed, `0` skipped).

- `tests/test_brief.py` — 5/5 passed
- `tests/test_crew_pipeline.py` — 1/1 passed (uses mocked `strategy_runner` and `calendar_runner`)
- `tests/test_validator_and_evaluator.py` — 6/6 passed

---

## 3. Baseline MotoGear Evaluation (`examples/motogear_evaluation_report.md`)

- **Content Quality Score (8 Dimensions):** `98.6 / 100`
  - Brand Relevance: `100/100`
  - Audience Relevance: `89/100` (4/5 descriptor terms matched)
  - Content Variety: `100/100` (4 distinct formats across 7 days)
  - Funnel Coverage: `100/100` (awareness, consideration, conversion, community, retention)
  - CTA Quality: `100/100` (7/7 days, 0 deprecated CTAs)
  - Factual Accuracy: `100/100` (0 unsupported claims flagged)
  - Repetition: `100/100` (0 duplicate hooks or repetitive captions)
  - Platform Suitability: `100/100` (7/7 Instagram + hashtags)
- **Factual Completeness Score:** `28 / 100`
- **Evaluation Status:** `DRAFT_REQUIRES_VERIFICATION`
- **Critical Factual Failure:** `False`
- **Ready to Publish:** `False`
- **Unresolved `[VERIFY ...]` Placeholders:** `12`

---

## 4. Security & Hygiene Scan

- `.env` present: **`False`**
- `.gitignore` excludes `.env`, `__pycache__/`, `.DS_Store`, `report.md`, `.crewai/`.
- Regex scan of all tracked files for API key patterns (`gsk_...`, `sk-...`, populated `GROQ_API_KEY=...`) returned zero real secrets (only documentation references in `AGENTS.md` and `README.md`).

---

## 5. Live Execution Limitations

- Live `crewai run` against Groq could **not** be executed in this environment because:
  1. `.env` / `GROQ_API_KEY` is not present locally.
  2. `uv` and `crewai` CLI executables are not on `PATH` (Python Scripts folder is not on `PATH`).
- Baseline workflow verification therefore reflects the deterministic `run_workflow()` pipeline (`examples/execution_log.txt`) and mocked-LLM `unittest` suite.

---

## 6. Known Technical Debt

1. **Editable package discovery bug (`pyproject.toml`):** `only-include` lists `"src"` without a Hatchling src-layout `packages = ["src/marketing_crew"]` configuration, so importing `marketing_crew` outside `tests/` requires `sys.path.insert(0, "src")`.
2. **Version drift between `uv.lock` (`litellm 1.113.4`) and pip env (`litellm 1.115.1`):** Harmless today, should be synced when `uv` is available.
3. **No structured Pydantic domain models yet:** `brief.py`, `validator.py`, and `evaluator.py` pass plain Python `dict` objects.
4. **No provider abstraction layer:** `runner.py` accepts raw callables; there are no formal `LLMProvider`, `ResearchProvider`, `StorageProvider`, or `AnalyticsProvider` interfaces yet.
5. **No structured logging or bounded retry/timeout policy:** `runner.py` returns plain timestamped string logs.
6. **No project/run IDs:** Artifacts are written to flat paths without stable `project_id` / `run_id`.
7. **Heuristic evaluator limitations:** Regex-based factual claim detection catches common patterns (`₹`, `% off`, `Swipe Up`, etc.) but cannot replace human review or LLM-assisted semantic verification against an evidence registry.
8. **Role placeholder mismatch:** `senior_digital_marketing_strat.jsonc` uses `{brand}` in `role` while `instagram_content_creator_for_.jsonc` uses `{brand_name}` — both are supplied by `to_crew_inputs()`, so both work, but naming should stay documented.
