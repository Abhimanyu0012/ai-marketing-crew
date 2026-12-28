# Phase 8 Architecture — Production Readiness & Deployment

## Overview
Phase 8 hardens environment configuration, containerization, CI testing, and deterministic security helpers (`validate_external_url`, `sanitize_untrusted_text`) without altering Phases 1–7.

## Local Setup & Environment Variables
Copy `.env.example` to `.env` (never commit `.env`):
- `APP_ENV`: `development` | `test` | `production`
- `MODEL`: `groq/openai/gpt-oss-120b`
- `GROQ_API_KEY`: required for live Groq/CrewAI runs
- `API_KEY`: **empty permits unauthenticated local-development mode ONLY**. Production deployments **must** set a strong random `API_KEY`.
- `RESEARCH_PROVIDER`: `local` (default)
- `STORAGE_DIR`: `outputs`
- `LOG_LEVEL`: `INFO`
- `PROVIDER_MAX_RETRIES`: `2`
- `PROVIDER_TIMEOUT_SECONDS`: `30`
- `CREWAI_TRACING_ENABLED`: `false`

## Docker & Compose (Local Development)
- `Dockerfile`: `python:3.12-slim`, installs `marketing_crew`, runs as non-root `appuser`, exposes port `8000`, `HEALTHCHECK` probes `/health`, runs `uvicorn marketing_crew.api:create_starlette_app --factory --host 0.0.0.0 --port 8000`.
- `docker-compose.yml`: local dev setup only (not full production orchestration), binds `127.0.0.1:8000:8000`, optional `.env` (`required: false` — requires **Docker Compose v2.24 or later**), volume `./outputs:/app/outputs`, `restart: unless-stopped`.

> **Dependency note:** `starlette` and `uvicorn` are currently installed as **transitive** dependencies (via `crewai → mcp`), not declared as direct dependencies in `pyproject.toml`. This works with the current dependency resolution, but should be declared explicitly in an approved optional `[project.optional-dependencies] api` extra in a future update.

```bash
docker build -t ai-marketing-crew .
docker compose up --build
```

## Security Helpers (`src/marketing_crew/security.py`)
- **`validate_external_url(url, resolver=...)`**: allows `http`/`https` only, rejects embedded creds, localhost, private/loopback/link-local/multicast/reserved/unspecified IPv4 & IPv6 (including IPv4-mapped IPv6), fails closed on DNS errors. *Limitation:* does not prevent DNS rebinding or unsafe redirects; future HTTP fetchers must revalidate redirect targets and pin resolved IPs.
- **`sanitize_untrusted_text(text)`**: strips unsafe control chars, flags common prompt-injection patterns, returns `trust_level="untrusted_external_content"`. *Limitation:* heuristic detection only — not guaranteed prevention.

## Backup, Recovery & Future PostgreSQL Migration
- Back up `outputs/workspaces/` periodically via filesystem snapshots or tar archives.
- Restore by replacing `outputs/workspaces/` atomically while the API process is stopped.
- For multi-instance production, implement `WorkspaceRepository` with SQLAlchemy + Alembic against PostgreSQL.

## Verification Status Table

| Check | Status | Notes |
|---|---|---|
| Full offline unit test suite (Phases 1–8) | `VERIFIED` | Run via `python -m unittest discover -s tests -v` |
| Python byte-compilation (`compileall`) | `VERIFIED` | Checked across `src` and `tests` |
| `git diff --check` | `VERIFIED` | Clean |
| Security helper unit tests (mocked DNS) | `VERIFIED` | `tests/test_phase8_security.py` |
| Docker image build & Compose config | `NOT TESTED` | Docker CLI not installed in this environment |
| Live Groq API / `crewai run` | `NOT TESTED` | `.env` / `GROQ_API_KEY` not configured locally |
| GitHub Actions CI run | `NOT TESTED` | Requires push to GitHub |
| PostgreSQL / React frontend / Rate limiting | `NOT IMPLEMENTED` | Future roadmap items |
