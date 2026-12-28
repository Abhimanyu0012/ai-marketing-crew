# Phase 7 Architecture — API & Platform Backend

## Components
1. **`WorkspaceRepository` & `LocalJsonRepository` (`src/marketing_crew/repository.py`):**
   - Zero-dependency atomic JSON persistence (`tempfile.mkstemp` + `os.fsync` + `os.replace`) isolated under `<root>/workspaces/<workspace_id>/<collection>/<record_id>.json`.
   - Strict identifier validation (`^[a-zA-Z0-9_-]{1,64}$`) preventing path traversal.
   - Collections: `projects`, `research`, `strategies`, `campaigns`, `evaluations`, `runs`.
2. **`PlatformBackendService`, `create_starlette_app()`, and optional `create_app()` (`src/marketing_crew/api.py`):**
   - Framework-agnostic service calling Phase 1–6 public interfaces directly.
   - Live ASGI Starlette app (`create_starlette_app`) tested via `starlette.testclient.TestClient`.
   - Optional FastAPI wrapper (`create_app`) preserved for environments where `fastapi` is installed.

## Endpoints
- `GET /health` — liveness, auth state, masked config snapshot.
- `GET /ready` — repository readiness check.
- `POST /v1/projects`, `GET /v1/projects`
- `POST /v1/research`, `GET /v1/research/{research_id}`
- `POST /v1/strategy`
- `POST /v1/campaigns`
- `POST /v1/analytics/import` (CSV or JSON)
- `POST /v1/evaluations`, `POST /v1/evaluations/{eval_id}/transition`
- `GET /v1/runs/{run_id}`

## Authentication & Security
- When `API_KEY` is set, every `/v1/*` request requires `Authorization: Bearer <key>` or `X-Api-Key: <key>` verified via `hmac.compare_digest` (`401` on failure).
- When `API_KEY` is unset, auth is disabled for **local development only** (explicitly reported in `/health`). Do **not** expose publicly without authentication.
- `X-Workspace-Id` is validated before every filesystem access; all error strings pass through `redact_secrets()`.

## Future PostgreSQL Migration Path
Implement `WorkspaceRepository` with SQLAlchemy + Alembic migrations behind PostgreSQL without changing `PlatformBackendService` or API route contracts.

## Known Limitations
- `fastapi`, `sqlalchemy`, `alembic`, and `psycopg` are not installed in this environment (Starlette ASGI app is verified end-to-end via `TestClient`).
- No background job queue, rate limiter, or React frontend is included in this phase.
