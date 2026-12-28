# Current State Architecture — AI Marketing Crew (Phase 0 Audit)

- **Repository:** `https://github.com/Abhimanyu0012/ai-marketing-crew`
- **Audited Commit:** `6550ff2` (`Build AI Marketing Crew evaluation and workflow system`)
- **Audit Branch:** `feat/phase-0-baseline-audit`
- **Framework:** CrewAI `1.15.52` (declarative JSONC layout) + LiteLLM `1.115.1` (`groq/openai/gpt-oss-120b`)

---

## 1. Repository File Map

```text
ai-marketing-crew/
├── .gitignore                        # Excludes .env, __pycache__/, .DS_Store, report.md, .crewai/
├── AGENTS.md                         # Generated CrewAI coding-agent reference
├── CLAUDE.md / CURSOR.md / GEMINI.md # Short pointers to AGENTS.md
├── README.md                         # Architecture, setup, sample outputs, limitations
├── pyproject.toml                    # Hatchling build, dependencies, CrewAI project metadata
├── uv.lock                           # Locked dependency graph (crewai 1.15.52, litellm 1.113.4)
├── crew.jsonc                        # Declarative 2-agent sequential crew definition & default inputs
├── eval.jsonc                        # CrewAI eval criteria and code assertions
├── content_calendar.md               # Cleaned MotoGear 7-day Instagram draft output
├── agents/
│   ├── senior_digital_marketing_strat.jsonc
│   └── instagram_content_creator_for_.jsonc
├── briefs/
│   └── motogear.json                 # Editable structured MotoGear brief
├── examples/
│   ├── motogear_strategy.md          # 7-section MotoGear strategy draft
│   ├── motogear_evaluation_report.md # Deterministic evaluation report output
│   └── execution_log.txt             # Timestamped workflow run log
├── knowledge/
│   └── user_preference.txt           # Placeholder comment only
├── skills/.gitkeep                   # Empty skills directory
├── src/marketing_crew/
│   ├── __init__.py                   # Public exports
│   ├── brief.py                      # Brief loading, validation, defaults, CrewAI input flattening
│   ├── validator.py                  # Strategy section, 7-day calendar, repetition & claim checks
│   ├── evaluator.py                  # 8-dimension content quality + factual completeness scoring
│   └── runner.py                     # Dependency-injected sequential runner & artifact writer
└── tests/
    ├── test_brief.py                 # 5 tests (loading, missing/invalid fields, defaults, bad JSON)
    ├── test_crew_pipeline.py         # 1 test (strategy -> content creator handoff with mocks)
    └── test_validator_and_evaluator.py # 6 tests (structure, claims, repetition, report, critical failure)
```

---

## 2. Execution Paths

### Path A — Declarative CrewAI CLI (`crew.jsonc`)
```text
crew.jsonc inputs (+ .env MODEL / GROQ_API_KEY)
  -> senior_digital_marketing_strat.jsonc (task: analyze_the_brand_brand_task)
  -> [context handoff]
  -> instagram_content_creator_for_.jsonc (task: using_the_strategy_from_task)
  -> content_calendar.md
```

### Path B — Python Modular Pipeline (`src/marketing_crew/runner.py`)
```text
briefs/motogear.json
  -> brief.load_brief() + brief.validate_brief()
  -> brief.to_crew_inputs()
  -> strategy_runner(crew_inputs) -> strategy_md
  -> calendar_runner(crew_inputs, strategy_md) -> calendar_md
  -> evaluator.evaluate_outputs(brief, strategy_md, calendar_md)
       ├── validator.validate_strategy(strategy_md)
       └── validator.validate_calendar(calendar_md, brief)
  -> evaluator.format_evaluation_markdown(report)
  -> optional artifact writes (strategy.md, content_calendar.md,
     evaluation_report.md, evaluation_report.json, execution.log)
```

---

## 3. Agent Contracts

| Agent File | Role | Model | Tools | Output Contract |
|---|---|---|---|---|
| `agents/senior_digital_marketing_strat.jsonc` | `Senior Digital Marketing Strategist for {brand}` | `groq/openai/gpt-oss-120b` | `[]` | 7 markdown sections: `Audience Personas`, `Pain Points`, `Brand Positioning`, `Content Pillars`, `Funnel Strategy`, `Weekly Objectives`, `Suggested KPIs`. |
| `agents/instagram_content_creator_for_.jsonc` | `Social Media Content Creator for {brand_name}` | `groq/openai/gpt-oss-120b` | `[]` | Fictional/illustrative disclaimer + 7-row markdown table (`Day / Platform`, `Funnel Stage`, `Content Format`, `Creative Concept & Hook`, `Full Caption`, `CTA`, `Hashtags`, `Visual Direction`, `KPI to Monitor`) + `[VERIFY ...]` placeholders. |

Both agents set `verbose: false` and `allow_delegation: false`. Neither uses guardrails, structured Pydantic task outputs, memory, or external tools yet.

---

## 4. Environment Variables & Provider Configuration

| Variable | Purpose | Status in Audit Environment |
|---|---|---|
| `MODEL` | Default model identifier (`groq/openai/gpt-oss-120b`) | Defined in `agents/*.jsonc`; `.env` absent |
| `GROQ_API_KEY` | Groq API authentication (via LiteLLM) | Not configured locally (`.env` absent) |
| `CREWAI_TRACING_ENABLED` | Optional CrewAI tracing | Not set locally |

No secrets are committed anywhere in the tracked Git tree.
