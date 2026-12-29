# AI Marketing Crew
### Evidence-Backed Marketing Automation Platform

An AI-powered marketing workflow that transforms brand briefs into research-backed strategies, campaign content, and performance insights, with human approval gates and auditable reporting.

> **Important positioning**
> - Supports **offline / mocked demo data** (no API keys required for the local demo).
> - Generates **human-reviewed drafts** — not publish-ready campaigns.
> - Does **not** automatically publish campaigns to social or ad platforms.
> - Simulated analytics are **not** actual client performance.
> - Live AI provider execution (`crewai run`) requires valid credentials (`GROQ_API_KEY`).

**Status:** Private local demo — active development.

---

## Core Capabilities

- **Market intelligence & evidence-backed research:** Evidence ingestion, deduplication, source traceability, conflict detection, and explicit `observed_fact` / `estimate` / `interpretation` / `hypothesis` classifications.
- **AI-assisted marketing strategy:** Structured, evidence-linked strategies with human-approval gating (`require_approved_research`).
- **Multi-channel campaign & content generation:** Sequential CrewAI workflow (Strategist → Content Creator) plus multi-channel campaign packages with simulated budget splits.
- **Human-in-the-loop governance & approvals:** Configurable quality gates, factual-claim checks, `[VERIFY ...]` placeholder tracking, state-machine enforcement (`PENDING_REVIEW`, `REVISION_REQUIRED`, `REJECTED`, `APPROVED`), and auditable history.
- **Campaign analytics & optimization recommendations:** Deterministic CSV/JSON KPI math (`CTR`, `CPC`, `CPM`, `CPA`, `CVR`, `ROAS`, `CPL`, `AOV`, `Frequency`) with data-quality flags.
- **Exportable marketing reports:** Read-only combined Markdown export (`GET /v1/export/{project_id}`) with secret redaction and honest missing-section markers.

---

## Seven Local Dashboard Sections (`/demo`)

The private local dashboard (`src/marketing_crew/static/`) is built with zero-build-step HTML, CSS, and vanilla JavaScript served directly by the Starlette application:

1. **Overview** — Workspace/project selector, summary KPIs, active brief, and recent governance activity.
2. **Research** — Evidence registry, source references, classifications, conflicts, limitations, and `ILLUSTRATIVE · NEEDS VERIFICATION` labels.
3. **Strategy** — Draft status, research reference, cited evidence IDs, and Markdown strategy output.
4. **Campaign Studio** — Campaign overview, 7-day content calendar, channel-specific variants, and simulated budget allocation bar chart.
5. **Approvals** — Evaluation status, failed quality gates, confirmation modal, live `POST /v1/evaluations/{eval_id}/transition` actions, and audit history.
6. **Analytics** — Load P1 sample CSV (`GET /v1/demo/sample-csv`) or upload a local CSV through `POST /v1/analytics/import` with 8 KPI cards (`Rows`, `Spend`, `Revenue`, `CTR`, `CPC`, `CPM`, `CPA`, `ROAS/MER`) and data-quality warnings (labelled `SAMPLE / SIMULATED — PERSISTED`).
7. **Reports** — Live Markdown preview and `.md` download via `GET /v1/export/{project_id}` (`ILLUSTRATIVE DRAFT — NOT PUBLISHED`).

---

## Architecture Diagram

```mermaid
flowchart LR
    UI["Local Demo Dashboard (/demo)"] --> API["Starlette ASGI API (18 routes)"]
    CLI["CrewAI CLI (crewai run)"] --> CORE["Core Modules (Phases 1–6)"]
    SEED["Demo Seeder (demo_seed.py)"] --> REPO["LocalJsonRepository (outputs/workspaces/)"]
    API --> AUTH["API Key Auth & Workspace Guard"]
    AUTH --> CORE
    CORE --> P2["Phase 2: Market Intelligence"]
    CORE --> P3["Phase 3: Strategist"]
    CORE --> P4["Phase 4: Governance"]
    CORE --> P5["Phase 5: Analytics"]
    CORE --> P6["Phase 6: Campaign Studio"]
    CORE --> REPO
    API --> EXPORT["GET /v1/export/{project_id}"]
```

---

## Technology Stack

- **Language & packaging:** Python `3.10–3.13`, `hatchling` (`src/` layout)
- **AI workflow:** CrewAI, LiteLLM (Groq provider)
- **Schemas & validation:** Pydantic v2
- **API & server:** Starlette, Uvicorn (`[project.optional-dependencies] api`)
- **Local UI:** Static HTML, CSS, vanilla JavaScript (dark theme, zero Node.js build step)
- **Storage:** Atomic workspace-isolated local JSON (`LocalJsonRepository`)
- **Containers & CI:** Dockerfile, Docker Compose (`v2.24+`), GitHub Actions

---

## Local Installation & Startup

```powershell
# 1. Install package with API dependencies
python -m pip install -e ".[api]"

# 2. Seed the local demo workspace (idempotent, offline, zero API keys needed)
python -m marketing_crew.demo_seed

# 3. Start the private local server bound to 127.0.0.1 only
python -m uvicorn marketing_crew.api:create_starlette_app --factory --host 127.0.0.1 --port 8000
```

Open **`http://127.0.0.1:8000/demo`** in your browser.

**Shutdown:** Press `Ctrl+C` in the terminal running Uvicorn.

### Legacy CrewAI CLI (requires `GROQ_API_KEY`)

Copy `.env.example` to `.env`, set `GROQ_API_KEY`, and run:

```powershell
crewai install
crewai run
```

---

## Demo Workspace Seeding

Running `python -m marketing_crew.demo_seed` creates **6 illustrative records** in workspace `demo` using deterministic IDs (`DEMO_IDS`):

- `projects/proj_motogear_demo` (`briefs/motogear.json`)
- `projects/proj_nyra_skin_demo` (`briefs/nyra_skincare.json`)
- `research/res_nyra_demo` (`examples/nyra_skincare_research_fixture.json`)
- `strategies/strat_nyra_demo` (generated offline via `build_intelligence_strategy`)
- `evaluations/eval_motogear_demo` (evaluated via Phase 4 governance — unapproved)
- `campaigns/camp_motogear_demo` (illustrative package — `ready_to_publish=False`)

Repeated runs skip existing records without duplicating or overwriting user edits.

---

## API Authentication & Local Privacy

- **Default local mode:** Leaving `API_KEY` empty permits unauthenticated **local-development** mode only (reported explicitly by `GET /health` as `auth_enabled: false`). Keep the server bound to `127.0.0.1`.
- **Authenticated mode:** When `API_KEY` or `DEMO_PASSCODE` is set in the environment, all `/v1/*` routes enforce constant-time (`hmac.compare_digest`) validation via `Authorization: Bearer <key>`, `X-API-Key: <key>`, or an `HttpOnly; SameSite=Lax` server-managed session cookie (`POST /auth/login`), returning `401` on missing/invalid credentials. In `APP_ENV=production`, both `API_KEY` and `DEMO_PASSCODE` are required (fail-closed startup guard).
- **Workspace isolation:** Every workspace-scoped route validates `X-Workspace-Id` against `^[a-zA-Z0-9_-]{1,64}$` and isolates data under `outputs/workspaces/<workspace_id>/`.
- **Secret redaction:** `ApiError`, run logs, and exported reports pass through `redact_secrets()`. Never commit `.env` or API keys.

---

## Analytics Import & Sample-Data Limitations

- Sample fixture: [`examples/sample_campaign_analytics.csv`](examples/sample_campaign_analytics.csv) — **8 simulated INR rows** prefixed with `[SAMPLE]` across Meta and Google Ads.
- `LocalJsonRepository.ALLOWED_COLLECTIONS` contains `{"projects", "research", "strategies", "campaigns", "evaluations", "runs", "analytics"}`.
- Imported analytics are persisted in the workspace `analytics` collection (`latest.json`) across page reloads and server restarts, while remaining clearly labelled as imported/simulated data.

---

## Approval & Governance Workflow

- Drafts enter governance evaluation (`PENDING_REVIEW`) with explicit quality gates and factual-completeness scoring.
- High content-quality scores **never** override failed mandatory factual or evidence gates.
- Attempting to transition a draft with failed gates directly to `APPROVED` is rejected by the backend (`400`).
- Valid transitions (`REVISION_REQUIRED`, `REJECTED`, `APPROVED` when eligible) record actor, status, reason, and timestamp in `audit_events`.
- No external social/ad platform publishing exists.

---

## Report Export

- Endpoint: `GET /v1/export/{project_id}` (requires `X-Workspace-Id` and auth when `API_KEY` is set).
- Returns a downloadable Markdown file (`text/markdown; charset=utf-8`, `Content-Disposition: attachment; filename="<project_id>-report.md"`).
- Always includes `> **ILLUSTRATIVE DRAFT — NOT PUBLISHED**`.
- Includes available project, research, strategy, campaign, governance, and persisted workspace analytics snapshot records; marks missing sections honestly (`Not available in this workspace for this project.`).
- Redacts secrets via `redact_secrets()` across the entire output.

---

## Backup & Recovery

1. **Stop the server** (`Ctrl+C`) so no atomic writes are in flight.
2. **Back up** the local workspace directory:
   ```powershell
   Copy-Item -Recurse -Force outputs\workspaces outputs\workspaces_backup
   ```
3. **Restore** while the server is stopped by replacing `outputs\workspaces` with your backup directory, then restart Uvicorn.

Do **not** commit `outputs/` to Git.

---

## Testing & Verification

```powershell
# Byte-compile check
python -m compileall -q src tests

# Full offline unit & integration test suite (no API keys required)
python -m unittest discover -s tests -v
```

| Verification Check | Status | Notes |
|---|---|---|
| Byte-compilation (`compileall`) | `VERIFIED` | Exit `0` across `src` and `tests` |
| Committed tests on GitHub Actions (`0ca3d16`) | `VERIFIED` | `69/69` passing on `ubuntu-latest` (Python 3.12) |
| Local test suite on `feat/local-demo-ui` | `VERIFIED` | `90/90` passing (includes P1/P2/P3 tests + untracked `tests/test_platform_phases.py`) |
| Live `/demo` server & API probes | `VERIFIED` | Bound to `127.0.0.1:8000`; blocked `APPROVED` transition verified (`400`) |
| Docker image build & Compose config | `NOT TESTED` | Docker CLI not installed locally |
| Live Groq API / `crewai run` | `NOT TESTED` | No local `.env` / `GROQ_API_KEY` |

---

## Current Limitations

- **Private local demo only:** Not deployed to the cloud and not hardened for public multi-tenant production.
- **Persistence:** Local JSON files (`LocalJsonRepository`), not PostgreSQL.
- **Analytics persistence:** `analytics` is not a repository collection; imported CSVs live in session memory only.
- **FastAPI wrapper:** The optional `create_app()` FastAPI wrapper exposes the original Phase 7 routes only — it does **not** expose the newer Starlette `/demo`, `/v1/workspace/summary`, `/v1/demo/sample-csv`, or `/v1/export/{project_id}` routes.
- **Security hardening:** No rate limiting, CORS policy, or request body size limits yet; `src/marketing_crew/security.py` helpers are standalone and not yet wired into outbound HTTP fetchers.
- **No external ad/social publishing** or live Meta/Google OAuth integrations.

---

## Future Roadmap

- Persistent PostgreSQL repository (`WorkspaceRepository` via SQLAlchemy + Alembic).
- Persistent analytics records and trend/anomaly views in the dashboard.
- Production hardening: mandatory `API_KEY` when `APP_ENV=production`, rate limiting, CORS policy, request-size limits, and wiring `security.py` into outbound HTTP fetchers.
- Live Docker build/Compose verification and CI parity for `feat/local-demo-ui`.
- Optional React/Next.js frontend and real platform connectors (with human-in-the-loop approval preserved).

---

## Sample Evidence & Fixtures

- **Sample Input Briefs:** [`briefs/motogear.json`](briefs/motogear.json), [`briefs/nyra_skincare.json`](briefs/nyra_skincare.json)
- **Sample Analytics Fixture:** [`examples/sample_campaign_analytics.csv`](examples/sample_campaign_analytics.csv) *(simulated)*
- **Illustrative Strategy & Calendar Drafts:** [`examples/motogear_strategy.md`](examples/motogear_strategy.md), [`content_calendar.md`](content_calendar.md)
- **Evaluation & Research Fixtures:** [`examples/motogear_evaluation_report.md`](examples/motogear_evaluation_report.md), [`examples/nyra_skincare_research_fixture.json`](examples/nyra_skincare_research_fixture.json), [`examples/nyra_skincare_research_report.md`](examples/nyra_skincare_research_report.md)
- **Captured Execution Log:** [`examples/execution_log.txt`](examples/execution_log.txt)
