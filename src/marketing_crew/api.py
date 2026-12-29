"""Phase 7: Platform Backend Service, optional FastAPI wrapper, and Starlette ASGI app.

CLI and core modules remain completely independent of web frameworks. When ``API_KEY``
is configured, constant-time bearer/header authentication is enforced; when unset in
local development, auth is explicitly reported as disabled in ``/health`` and NOT
recommended for production deployment.
"""

from __future__ import annotations

import hmac
import json
import os
import secrets
import threading
import time
from collections import deque
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from pydantic import BaseModel, Field

from .analytics import ingest_json_records, parse_analytics_csv
from .brief import to_brief_model, validate_brief
from .config import AppConfig
from .governance import GovernanceStatus, evaluate_with_governance, transition_approval_status
from .intelligence import MarketIntelligenceEngine
from .logging_utils import redact_secrets, register_secret
from .providers.base import LLMProvider, ResearchProvider
from .repository import (
    CorruptedRecordError,
    LocalJsonRepository,
    RecordConflictError,
    RecordNotFoundError,
    RepositoryError,
    WorkspaceRepository,
    validate_identifier,
)
from .schemas import ResearchReport, WorkflowRunRecord, stable_id, utc_now_iso
from .strategist import build_intelligence_strategy
from .studio import build_campaign_package


class ApiError(Exception):
    """Typed HTTP-mapped error raised by PlatformBackendService."""

    def __init__(self, status_code: int, message: str) -> None:
        super().__init__(redact_secrets(message))
        self.status_code = status_code
        self.message = redact_secrets(message)


class ProjectCreateRequest(BaseModel):
    brief: dict[str, Any]
    project_id: str | None = None


class ResearchRequest(BaseModel):
    brief: dict[str, Any]
    documents: list[dict[str, Any]] = Field(default_factory=list)
    competitors: list[dict[str, Any]] = Field(default_factory=list)
    audience_notes: list[dict[str, Any]] = Field(default_factory=list)
    trends: list[dict[str, Any]] = Field(default_factory=list)
    require_approved_research: bool = False


class CampaignRequest(BaseModel):
    brief: dict[str, Any]
    strategy_md: str
    instagram_calendar_md: str
    channels: list[str] | None = None
    total_budget_inr: float = 10000.0
    research_id: str | None = None
    eval_id: str | None = None
    analytics_recommendations: list[dict[str, Any]] = Field(default_factory=list)


class AnalyticsRequest(BaseModel):
    csv_text: str | None = None
    json_text: str | None = None
    source_name: str = "api_upload"


class EvaluateRequest(BaseModel):
    brief: dict[str, Any]
    strategy_md: str
    calendar_md: str
    research_id: str | None = None


class TransitionRequest(BaseModel):
    actor: str = Field(min_length=1)
    new_status: GovernanceStatus
    reason: str = ""


class SlidingWindowRateLimiter:
    """Lightweight in-memory sliding-window rate limiter (single-instance only).

    Note: In multi-replica deployments, replace with a shared store (e.g. Redis).
    """

    def __init__(self, max_requests: int = 60, window_seconds: float = 60.0) -> None:
        self.max_requests = max(1, int(max_requests))
        self.window_seconds = max(1.0, float(window_seconds))
        self._lock = threading.Lock()
        self._buckets: dict[str, deque[float]] = {}

    def allow(self, key: str) -> tuple[bool, int]:
        now = time.monotonic()
        cutoff = now - self.window_seconds
        with self._lock:
            bucket = self._buckets.setdefault(key, deque())
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) >= self.max_requests:
                retry_after = max(1, int(self.window_seconds - (now - bucket[0])) + 1)
                return False, retry_after
            bucket.append(now)
            return True, 0


class SessionManager:
    """Thread-safe in-memory opaque session store (single-instance only).

    Stores server-side session records keyed by cryptographically random tokens.
    Never exposes raw tokens in JSON responses or client-side storage.
    """

    def __init__(self, ttl_seconds: int = 28800) -> None:
        self.ttl_seconds = max(60, int(ttl_seconds))
        self._lock = threading.Lock()
        self._sessions: dict[str, dict[str, Any]] = {}

    def create(self, *, workspace_scope: str | None = None) -> tuple[str, dict[str, Any]]:
        token = secrets.token_urlsafe(32)
        now = time.time()
        record = {
            "created_at": now,
            "expires_at": now + self.ttl_seconds,
            "workspace_scope": workspace_scope,
        }
        with self._lock:
            self._prune_locked(now)
            self._sessions[token] = record
        return token, dict(record)

    def validate(self, token: str | None) -> dict[str, Any] | None:
        if not token:
            return None
        now = time.time()
        with self._lock:
            rec = self._sessions.get(token)
            if not rec:
                return None
            if rec["expires_at"] <= now:
                self._sessions.pop(token, None)
                return None
            return dict(rec)

    def revoke(self, token: str | None) -> bool:
        if not token:
            return False
        with self._lock:
            return self._sessions.pop(token, None) is not None

    def _prune_locked(self, now: float) -> None:
        expired = [k for k, v in self._sessions.items() if v["expires_at"] <= now]
        for k in expired:
            self._sessions.pop(k, None)


SESSION_COOKIE_NAME = "amc_session"


class PlatformBackendService:
    """Framework-agnostic backend service wired to Phase 1–6 public interfaces."""

    def __init__(
        self,
        *,
        config: AppConfig | None = None,
        repository: WorkspaceRepository | None = None,
        research_provider: ResearchProvider | None = None,
        llm_provider: LLMProvider | None = None,
        api_key: str | None = None,
        demo_passcode: str | None = None,
        session_ttl_seconds: int | None = None,
        demo_workspace_lock: str | None = None,
        max_body_bytes: int | None = None,
        rate_limit_requests: int | None = None,
        rate_limit_window_seconds: float | None = None,
    ) -> None:
        self.config = config or AppConfig.from_env()
        self.repository = repository or LocalJsonRepository(self.config.storage_dir)
        self.research_provider = research_provider
        self.llm_provider = llm_provider
        raw_key = api_key if api_key is not None else os.environ.get("API_KEY")
        self.api_key = raw_key.strip() if raw_key and raw_key.strip() else None
        raw_pass = demo_passcode if demo_passcode is not None else os.environ.get("DEMO_PASSCODE")
        self.demo_passcode = raw_pass.strip() if raw_pass and raw_pass.strip() else None
        if self.config.env == "production" and not self.api_key:
            raise ValueError(
                "API_KEY must be configured when APP_ENV=production (fail-closed production guard)."
            )
        if self.config.env == "production" and not self.demo_passcode:
            raise ValueError(
                "DEMO_PASSCODE must be configured when APP_ENV=production (fail-closed production guard)."
            )
        register_secret(self.api_key)
        register_secret(self.demo_passcode)
        register_secret(self.config.groq_api_key)
        raw_lock = demo_workspace_lock if demo_workspace_lock is not None else os.environ.get("DEMO_WORKSPACE_LOCK")
        self.demo_workspace_lock = (
            validate_identifier(raw_lock.strip(), label="demo_workspace_lock")
            if raw_lock and raw_lock.strip()
            else None
        )
        ttl = (
            session_ttl_seconds
            if session_ttl_seconds is not None
            else int(os.environ.get("SESSION_TTL_SECONDS", "28800"))
        )
        self.sessions = SessionManager(ttl_seconds=ttl)
        self.max_body_bytes = max(
            1024,
            int(max_body_bytes if max_body_bytes is not None else os.environ.get("MAX_REQUEST_BODY_BYTES", str(1024 * 1024))),
        )
        rl_max = rate_limit_requests if rate_limit_requests is not None else int(os.environ.get("RATE_LIMIT_REQUESTS", "60"))
        rl_win = rate_limit_window_seconds if rate_limit_window_seconds is not None else float(os.environ.get("RATE_LIMIT_WINDOW_SECONDS", "60"))
        self.rate_limiter = SlidingWindowRateLimiter(max_requests=rl_max, window_seconds=rl_win)

    def auth_enabled(self) -> bool:
        return bool(self.api_key or self.demo_passcode)

    def login_enabled(self) -> bool:
        return bool(self.demo_passcode)

    def verify_passcode(self, passcode: str | None) -> bool:
        if not self.demo_passcode or not passcode:
            return False
        return hmac.compare_digest(str(passcode).strip(), self.demo_passcode)

    def authenticate_request(
        self,
        authorization: str | None = None,
        x_api_key: str | None = None,
        session_token: str | None = None,
    ) -> tuple[str, dict[str, Any] | None]:
        """Authenticate via API key header OR valid HttpOnly session cookie.

        Returns ``(auth_mode, session_record)`` where ``auth_mode`` is
        ``"api_key"``, ``"cookie"``, or ``"none"`` (only when auth is disabled).
        """
        if not self.auth_enabled():
            return "none", None
        token = ""
        if authorization and authorization.lower().startswith("bearer "):
            token = authorization[7:].strip()
        elif x_api_key:
            token = x_api_key.strip()
        if self.api_key and token and hmac.compare_digest(token, self.api_key):
            return "api_key", None
        if session_token:
            rec = self.sessions.validate(session_token)
            if rec is not None:
                return "cookie", rec
        raise ApiError(401, "Missing or invalid API credentials.")

    def authenticate(self, authorization: str | None = None, x_api_key: str | None = None, session_token: str | None = None) -> None:
        """Enforce constant-time API key or session-cookie authentication when enabled."""
        self.authenticate_request(authorization, x_api_key, session_token)

    def check_workspace(self, workspace_id: str | None, *, session_record: dict[str, Any] | None = None) -> str:
        default_ws = (
            session_record.get("workspace_scope")
            if session_record and session_record.get("workspace_scope")
            else "default"
        )
        raw = workspace_id if (workspace_id is not None and str(workspace_id).strip() != "") else default_ws
        try:
            ws = validate_identifier(raw, label="workspace_id")
        except RepositoryError as exc:
            raise ApiError(400, str(exc)) from exc
        if session_record and session_record.get("workspace_scope") and ws != session_record["workspace_scope"]:
            raise ApiError(403, "Session is locked to a single demo workspace.")
        return ws

    def _start_run(self, workspace_id: str, project_id: str, workflow_name: str) -> WorkflowRunRecord:
        run = WorkflowRunRecord(project_id=project_id, workflow_name=workflow_name, status="running")
        self.repository.upsert(workspace_id, "runs", run.run_id, run.model_dump())
        return run

    def _finish_run(self, workspace_id: str, run: WorkflowRunRecord, *, status: str = "completed", error: str | None = None, result_ref: str | None = None) -> WorkflowRunRecord:
        run.status = status  # type: ignore[assignment]
        run.completed_at = utc_now_iso()
        run.error = redact_secrets(error) if error else None
        if result_ref:
            run.metadata["result_ref"] = result_ref
        self.repository.upsert(workspace_id, "runs", run.run_id, run.model_dump())
        return run

    def health(self) -> dict[str, Any]:
        return {
            "status": "ok",
            "auth_enabled": self.auth_enabled(),
            "security_note": "Authenticated" if self.auth_enabled() else "Auth disabled (local development only — do not expose publicly).",
            "config": self.config.masked_summary(),
        }

    def readiness(self) -> dict[str, Any]:
        try:
            self.repository.list_records("_healthcheck", "projects")
            return {"status": "ready", "repository": "ok", "auth_enabled": self.auth_enabled()}
        except Exception as exc:
            raise ApiError(503, f"Repository not ready: {exc}") from exc

    def create_project(self, workspace_id: str, req: ProjectCreateRequest) -> dict[str, Any]:
        try:
            brief = validate_brief(req.brief)
        except Exception as exc:
            raise ApiError(422, str(exc)) from exc
        model = to_brief_model(brief)
        pid = validate_identifier(req.project_id, label="project_id") if req.project_id else model.project_id
        payload = model.model_dump()
        payload["project_id"] = pid
        try:
            stored = self.repository.create(workspace_id, "projects", pid, payload)
        except RecordConflictError as exc:
            raise ApiError(409, str(exc)) from exc
        return {"workspace_id": workspace_id, "project": stored["data"]}

    def list_projects(self, workspace_id: str) -> dict[str, Any]:
        records = self.repository.list_records(workspace_id, "projects")
        return {"workspace_id": workspace_id, "projects": [r["data"] for r in records]}

    def run_research(self, workspace_id: str, req: ResearchRequest) -> dict[str, Any]:
        try:
            brief = validate_brief(req.brief)
        except Exception as exc:
            raise ApiError(422, str(exc)) from exc
        pid = to_brief_model(brief).project_id
        run = self._start_run(workspace_id, pid, "phase2_research")
        try:
            engine = MarketIntelligenceEngine(provider=self.research_provider)
            report = engine.run(
                brief,
                documents=req.documents,
                competitors=req.competitors,
                audience_notes=req.audience_notes,
                trends=req.trends,
            )
            self.repository.upsert(workspace_id, "research", report.research_id, report.model_dump())
            self._finish_run(workspace_id, run, result_ref=report.research_id)
        except Exception as exc:
            self._finish_run(workspace_id, run, status="failed", error=str(exc))
            raise ApiError(500, f"Research execution failed: {exc}") from exc
        return {"workspace_id": workspace_id, "run_id": run.run_id, "report": report.model_dump()}

    def get_research(self, workspace_id: str, research_id: str) -> dict[str, Any]:
        try:
            rec = self.repository.get(workspace_id, "research", research_id)
        except RecordNotFoundError as exc:
            raise ApiError(404, str(exc)) from exc
        except (RepositoryError, CorruptedRecordError) as exc:
            raise ApiError(400, str(exc)) from exc
        return {"workspace_id": workspace_id, "report": rec["data"]}

    def run_strategy(self, workspace_id: str, req: ResearchRequest) -> dict[str, Any]:
        try:
            brief = validate_brief(req.brief)
        except Exception as exc:
            raise ApiError(422, str(exc)) from exc
        pid = to_brief_model(brief).project_id
        run = self._start_run(workspace_id, pid, "phase3_strategy")
        try:
            report = MarketIntelligenceEngine(provider=self.research_provider).run(
                brief,
                documents=req.documents,
                competitors=req.competitors,
                audience_notes=req.audience_notes,
                trends=req.trends,
            )
            strategy = build_intelligence_strategy(
                brief,
                report,
                require_approved_research=req.require_approved_research,
            )
            self.repository.upsert(workspace_id, "research", report.research_id, report.model_dump())
            serializable = {k: v for k, v in strategy.items() if k != "structured_strategy"}
            serializable.setdefault("project_id", pid)
            serializable.setdefault("brand_name", brief["brand_name"])
            self.repository.upsert(workspace_id, "strategies", strategy["strategy_id"], serializable)
            self._finish_run(workspace_id, run, result_ref=strategy["strategy_id"])
        except ValueError as exc:
            self._finish_run(workspace_id, run, status="failed", error=str(exc))
            raise ApiError(400, str(exc)) from exc
        except Exception as exc:
            self._finish_run(workspace_id, run, status="failed", error=str(exc))
            raise ApiError(500, f"Strategy execution failed: {exc}") from exc
        return {"workspace_id": workspace_id, "run_id": run.run_id, "strategy": serializable}

    def create_campaign(self, workspace_id: str, req: CampaignRequest) -> dict[str, Any]:
        try:
            brief = validate_brief(req.brief)
        except Exception as exc:
            raise ApiError(422, str(exc)) from exc
        research: ResearchReport | None = None
        if req.research_id:
            try:
                research = ResearchReport(**self.repository.get(workspace_id, "research", req.research_id)["data"])
            except RecordNotFoundError as exc:
                raise ApiError(404, str(exc)) from exc
        gov_rec: dict[str, Any] | None = None
        if req.eval_id:
            try:
                gov_rec = self.repository.get(workspace_id, "evaluations", req.eval_id)["data"]
            except RecordNotFoundError as exc:
                raise ApiError(404, str(exc)) from exc
        try:
            pkg = build_campaign_package(
                brief,
                strategy_md=req.strategy_md,
                instagram_calendar_md=req.instagram_calendar_md,
                channels=req.channels,
                total_budget_inr=req.total_budget_inr,
                research=research,
                governance_record=gov_rec,
                analytics_recommendations=req.analytics_recommendations,
            )
        except ValueError as exc:
            raise ApiError(400, str(exc)) from exc
        pkg.setdefault("project_id", to_brief_model(brief).project_id)
        self.repository.upsert(workspace_id, "campaigns", pkg["package_id"], pkg)
        return {"workspace_id": workspace_id, "campaign": pkg}

    def import_analytics(self, workspace_id: str, req: AnalyticsRequest) -> dict[str, Any]:
        if req.csv_text is not None:
            result = parse_analytics_csv(req.csv_text, source_name=req.source_name)
        elif req.json_text is not None:
            result = ingest_json_records(req.json_text, source_name=req.source_name)
        else:
            raise ApiError(422, "Provide either 'csv_text' or 'json_text'.")
        if result["error"]:
            raise ApiError(400, result["error"])
        self.repository.upsert(workspace_id, "analytics", "latest", result)
        return {"workspace_id": workspace_id, "analytics": result}

    def run_evaluation(self, workspace_id: str, req: EvaluateRequest) -> dict[str, Any]:
        try:
            brief = validate_brief(req.brief)
        except Exception as exc:
            raise ApiError(422, str(exc)) from exc
        research: ResearchReport | None = None
        if req.research_id:
            try:
                research = ResearchReport(**self.repository.get(workspace_id, "research", req.research_id)["data"])
            except RecordNotFoundError as exc:
                raise ApiError(404, str(exc)) from exc
        pid = to_brief_model(brief).project_id
        run = self._start_run(workspace_id, pid, "phase4_evaluation")
        evaluation = evaluate_with_governance(
            brief,
            req.strategy_md,
            req.calendar_md,
            research=research,
            project_id=pid,
            run_id=run.run_id,
        )
        evaluation.setdefault("brand_name", brief["brand_name"])
        self.repository.upsert(workspace_id, "evaluations", evaluation["evaluation_id"], evaluation)
        self._finish_run(workspace_id, run, result_ref=evaluation["evaluation_id"])
        return {"workspace_id": workspace_id, "run_id": run.run_id, "evaluation": evaluation}

    def transition_evaluation(self, workspace_id: str, eval_id: str, req: TransitionRequest) -> dict[str, Any]:
        try:
            existing = self.repository.get(workspace_id, "evaluations", eval_id)["data"]
        except RecordNotFoundError as exc:
            raise ApiError(404, str(exc)) from exc
        try:
            updated = transition_approval_status(
                existing,
                actor=req.actor,
                new_status=req.new_status,
                reason=req.reason,
            )
        except ValueError as exc:
            raise ApiError(400, str(exc)) from exc
        self.repository.upsert(workspace_id, "evaluations", eval_id, updated)
        return {"workspace_id": workspace_id, "evaluation": updated}

    def get_run(self, workspace_id: str, run_id: str) -> dict[str, Any]:
        try:
            rec = self.repository.get(workspace_id, "runs", run_id)
        except RecordNotFoundError as exc:
            raise ApiError(404, str(exc)) from exc
        except (RepositoryError, CorruptedRecordError) as exc:
            raise ApiError(400, str(exc)) from exc
        return {"workspace_id": workspace_id, "run": rec["data"]}

    def workspace_summary(self, workspace_id: str) -> dict[str, Any]:
        """Return a read-only workspace snapshot for the local /demo dashboard."""
        def _safe_list(name: str) -> list[dict[str, Any]]:
            try:
                return [r["data"] for r in self.repository.list_records(workspace_id, name)]
            except (RepositoryError, CorruptedRecordError) as exc:
                raise ApiError(400, f"Failed to read collection '{name}': {exc}") from exc

        try:
            latest_analytics = self.repository.get(workspace_id, "analytics", "latest")["data"]
        except RecordNotFoundError:
            latest_analytics = None
        except (RepositoryError, CorruptedRecordError) as exc:
            raise ApiError(400, f"Failed to read collection 'analytics': {exc}") from exc

        return {
            "workspace_id": workspace_id,
            "projects": _safe_list("projects"),
            "research": _safe_list("research"),
            "strategies": _safe_list("strategies"),
            "campaigns": _safe_list("campaigns"),
            "evaluations": _safe_list("evaluations"),
            "analytics": latest_analytics,
        }

    def export_project_markdown(self, workspace_id: str, project_id: str) -> tuple[str, str]:
        """Build a read-only, downloadable Markdown report for a project in a workspace.

        Returns ``(filename, markdown_content)``. Never fabricates missing sections,
        never modifies repository state, and always redacts secrets.
        """
        try:
            pid = validate_identifier(project_id, label="project_id")
        except RepositoryError as exc:
            raise ApiError(400, str(exc)) from exc

        try:
            project_rec = self.repository.get(workspace_id, "projects", pid)
        except RecordNotFoundError as exc:
            raise ApiError(404, str(exc)) from exc
        except (RepositoryError, CorruptedRecordError) as exc:
            raise ApiError(400, str(exc)) from exc

        project = project_rec["data"]
        brand_key = str(project.get("brand_name") or "").strip().lower()

        def _load_collection(name: str) -> list[dict[str, Any]]:
            try:
                return [r["data"] for r in self.repository.list_records(workspace_id, name)]
            except (RepositoryError, CorruptedRecordError) as exc:
                raise ApiError(400, f"Failed to read collection '{name}': {exc}") from exc

        def _matches(item: dict[str, Any]) -> bool:
            if item.get("project_id") == pid:
                return True
            item_brand = str(item.get("brand_name") or "").strip().lower()
            return bool(brand_key and item_brand and item_brand == brand_key)

        research_items = [r for r in _load_collection("research") if _matches(r)]
        matched_research_ids = {str(r.get("research_id")) for r in research_items if r.get("research_id")}
        strategy_items = [
            s for s in _load_collection("strategies")
            if _matches(s) or (s.get("research_id") and str(s.get("research_id")) in matched_research_ids)
        ]
        campaign_items = [c for c in _load_collection("campaigns") if _matches(c)]
        eval_items = [e for e in _load_collection("evaluations") if _matches(e)]

        lines: list[str] = [
            f"# {project.get('brand_name', pid)} — Combined Project Report",
            "",
            "> **ILLUSTRATIVE DRAFT — NOT PUBLISHED**",
            "> Generated read-only from stored workspace records. Missing sections are not fabricated.",
            "",
            "## 1. Project Overview",
            f"- **Workspace:** `{workspace_id}`",
            f"- **Project ID:** `{pid}`",
            f"- **Brand:** {project.get('brand_name', 'N/A')}",
            f"- **Category:** {project.get('product_category', 'N/A')}",
            f"- **Target Audience:** {project.get('target_audience', 'N/A')}",
            f"- **Objective:** {project.get('marketing_objective', 'N/A')}",
            f"- **Brand Voice:** {project.get('brand_voice', 'N/A')}",
            f"- **Platforms:** {', '.join(project.get('platforms') or []) or 'N/A'}",
            f"- **Duration:** {project.get('campaign_duration', 'N/A')}",
            f"- **Data Provenance:** `{project.get('data_provenance', 'workspace_record')}`",
            "",
            "## 2. Market Research & Evidence",
        ]

        if not research_items:
            lines.append("_Not available in this workspace for this project._")
        else:
            for r in research_items:
                lines.extend([
                    f"### Research `{r.get('research_id', 'unknown')}`",
                    f"- **Provenance:** `{r.get('data_provenance', 'workspace_record')}`",
                    f"- **Approved by Human:** `{r.get('approved_by_human', False)}`",
                    f"- **Partial Report:** `{r.get('is_partial', False)}`",
                    f"- **Conflicts Detected:** `{len(r.get('conflicting_evidence') or [])}`",
                ])
                evidence = r.get("evidence_registry") or []
                if evidence:
                    lines.append("- **Evidence References:**")
                    for ev in evidence:
                        lines.append(
                            f"  - `{ev.get('claim_id', 'n/a')}` [{ev.get('classification', 'unknown')}] — "
                            f"{ev.get('source_title', 'Untitled')} ({ev.get('source_ref', 'no source')})"
                        )
                limitations = r.get("source_limitations") or []
                if limitations:
                    lines.append("- **Source Limitations:**")
                    for lim in limitations:
                        lines.append(f"  - {lim}")
                lines.append("")

        lines.extend(["", "## 3. Marketing Strategy"])
        if not strategy_items:
            lines.append("_Not available in this workspace for this project._")
        else:
            for s in strategy_items:
                cited = s.get("evidence_ids_cited") or []
                lines.extend([
                    f"### Strategy `{s.get('strategy_id', 'unknown')}`",
                    f"- **Provenance:** `{s.get('data_provenance', 'workspace_record')}`",
                    f"- **Illustrative:** `{s.get('is_illustrative', False)}`",
                    f"- **Approved by Human:** `{s.get('approved_by_human', False)}`",
                    f"- **Research Reference:** `{s.get('research_id', 'none')}`",
                    f"- **Evidence IDs Cited:** {', '.join(f'`{e}`' for e in cited) or 'none'}",
                ])
                if s.get("strategy_md"):
                    lines.extend(["", str(s["strategy_md"]).strip()])
                lines.append("")

        lines.extend(["", "## 4. Campaign & Content Package"])
        if not campaign_items:
            lines.append("_Not available in this workspace for this project._")
        else:
            for c in campaign_items:
                budget = c.get("budget_allocation") or {}
                lines.extend([
                    f"### Campaign `{c.get('package_id', 'unknown')}`",
                    f"- **Provenance:** `{c.get('data_provenance', 'workspace_record')}`",
                    f"- **Illustrative:** `{c.get('is_illustrative', False)}`",
                    f"- **Ready to Publish:** `{c.get('ready_to_publish', False)}`",
                    f"- **Governance Status:** `{c.get('governance_status', 'unknown')}`",
                    f"- **Channels:** {', '.join(c.get('channels') or []) or 'N/A'}",
                    f"- **Budget Allocation Simulated:** `{budget.get('is_simulation', True)}`",
                ])
                if c.get("instagram_calendar_md"):
                    lines.extend(["", str(c["instagram_calendar_md"]).strip()])
                lines.append("")

        lines.extend(["", "## 5. Governance Evaluation & Approval History"])
        if not eval_items:
            lines.append("_Not available in this workspace for this project._")
        else:
            for e in eval_items:
                lines.extend([
                    f"### Evaluation `{e.get('evaluation_id', 'unknown')}`",
                    f"- **Provenance:** `{e.get('data_provenance', 'workspace_record')}`",
                    f"- **Approval State:** `{e.get('approval_state', 'unknown')}`",
                    f"- **Governance Status:** `{e.get('governance_status', 'unknown')}`",
                    f"- **Approval Eligible:** `{e.get('approval_eligible', False)}`",
                    f"- **Risk Level:** `{e.get('risk_level', 'unknown')}`",
                ])
                failed = e.get("failed_gates") or []
                if failed:
                    lines.append(f"- **Failed Gates:** {', '.join(f'`{g}`' for g in failed)}")
                history = e.get("review_history") or []
                audit_events = e.get("audit_events") or []
                combined_history = history if history else audit_events
                if combined_history:
                    lines.append("- **Review History:**")
                    for h in combined_history:
                        actor = h.get("reviewer") or h.get("actor") or "unknown"
                        decision = h.get("decision") or h.get("new_status") or h.get("event_type") or "unknown"
                        reason = h.get("reason") or ""
                        ts = h.get("timestamp") or h.get("reviewed_at") or ""
                        lines.append(f"  - `{ts}` **{actor}** → `{decision}` — {reason}")
                else:
                    lines.append("- **Review History:** _No human review decisions recorded._")
                lines.append("")

        try:
            latest_analytics = self.repository.get(workspace_id, "analytics", "latest")["data"]
        except RecordNotFoundError:
            latest_analytics = None
        except (RepositoryError, CorruptedRecordError) as exc:
            raise ApiError(400, f"Failed to read collection 'analytics': {exc}") from exc

        lines.extend(["", "## 6. Analytics"])
        if latest_analytics and isinstance(latest_analytics, dict):
            a_sum = latest_analytics.get("summary") or {}
            cur = ", ".join(a_sum.get("currencies") or []) or "unspecified"
            lines.extend([
                f"- **Data Label:** `{a_sum.get('data_label', 'imported_user_data')}` (imported workspace snapshot — verify before client use)",
                f"- **Source:** `{a_sum.get('source_name', 'api_upload')}`",
                f"- **Rows:** `{a_sum.get('row_count', len(latest_analytics.get('rows') or []))}` (duplicates skipped: `{latest_analytics.get('duplicate_count', 0)}`)",
                f"- **Currencies:** `{cur}`",
                f"- **Spend:** `{a_sum.get('spend')}` | **Revenue:** `{a_sum.get('revenue')}`",
                f"- **CTR:** `{a_sum.get('ctr_pct')}%` | **CPC:** `{a_sum.get('cpc')}` | **CPM:** `{a_sum.get('cpm')}` | **CPA:** `{a_sum.get('cpa')}` | **ROAS:** `{a_sum.get('roas')}` | **MER:** `{a_sum.get('mer')}`",
                "",
            ])
        else:
            lines.extend([
                "_No analytics records have been imported into this workspace yet. "
                "Sample/simulated analytics can be imported via `POST /v1/analytics/import`._",
                "",
            ])

        markdown = redact_secrets("\n".join(lines).strip() + "\n")
        return f"{pid}-report.md", markdown


def create_starlette_app(service: PlatformBackendService | None = None) -> Any:
    """Create a live ASGI Starlette app (uses already-installed starlette)."""
    from starlette.applications import Starlette
    from starlette.requests import Request
    from starlette.responses import JSONResponse, RedirectResponse, Response
    from starlette.routing import Route

    svc = service or PlatformBackendService()

    def _check_rate_limit(req: Request) -> JSONResponse | None:
        # Uses direct peer IP; do not trust arbitrary X-Forwarded-For headers.
        # Behind a managed reverse proxy (e.g. Render), visitors may share one IP bucket.
        client_id = req.client.host if req.client and req.client.host else "local"
        allowed, retry_after = svc.rate_limiter.allow(client_id)
        if not allowed:
            return JSONResponse(
                {"error": "Rate limit exceeded. Try again later."},
                status_code=429,
                headers={"Retry-After": str(retry_after)},
            )
        return None

    async def _read_json_limited(request: Request) -> Any:
        cl = request.headers.get("content-length")
        if cl:
            try:
                if int(cl) > svc.max_body_bytes:
                    raise ApiError(413, f"Request body exceeds maximum allowed size ({svc.max_body_bytes} bytes).")
            except ValueError:
                pass
        raw = await request.body()
        if len(raw) > svc.max_body_bytes:
            raise ApiError(413, f"Request body exceeds maximum allowed size ({svc.max_body_bytes} bytes).")
        return json.loads(raw.decode("utf-8")) if raw else {}

    def _check_csrf(req: Request, auth_mode: str) -> None:
        if auth_mode != "cookie":
            return
        host = (req.headers.get("host") or "").strip().lower()
        origin = (req.headers.get("origin") or "").strip()
        referer = (req.headers.get("referer") or "").strip()
        if origin:
            origin_host = (urlparse(origin).netloc or "").strip().lower()
            if not origin_host or origin_host != host:
                raise ApiError(403, "Cross-origin request rejected (CSRF guard).")
        elif referer:
            ref_host = (urlparse(referer).netloc or "").strip().lower()
            if not ref_host or ref_host != host:
                raise ApiError(403, "Cross-origin request rejected (CSRF guard).")

    async def _handle(request: Request, fn: Any, *, auth: bool = True, rate_limit: bool = True) -> JSONResponse:
        try:
            if rate_limit:
                limited = _check_rate_limit(request)
                if limited is not None:
                    return limited
            session_rec: dict[str, Any] | None = None
            auth_mode = "none"
            if auth:
                auth_mode, session_rec = svc.authenticate_request(
                    request.headers.get("authorization"),
                    request.headers.get("x-api-key"),
                    request.cookies.get(SESSION_COOKIE_NAME),
                )
            if request.method == "POST":
                _check_csrf(request, auth_mode)
            ws = svc.check_workspace(request.headers.get("x-workspace-id"), session_record=session_rec)
            body = await _read_json_limited(request) if request.method == "POST" else None
            return JSONResponse(fn(ws, body))
        except ApiError as exc:
            return JSONResponse({"error": exc.message}, status_code=exc.status_code)
        except json.JSONDecodeError:
            return JSONResponse({"error": "Invalid JSON body."}, status_code=400)
        except Exception as exc:
            return JSONResponse({"error": redact_secrets(str(exc))}, status_code=422)

    def _ep(fn: Any, *, auth: bool = True, rate_limit: bool = True) -> Any:
        async def _endpoint(req: Request) -> JSONResponse:
            return await _handle(req, lambda ws, body: fn(ws, body, req), auth=auth, rate_limit=rate_limit)

        return _endpoint

    async def _export_endpoint(req: Request) -> Response:
        try:
            limited = _check_rate_limit(req)
            if limited is not None:
                return limited
            _, session_rec = svc.authenticate_request(
                req.headers.get("authorization"),
                req.headers.get("x-api-key"),
                req.cookies.get(SESSION_COOKIE_NAME),
            )
            ws = svc.check_workspace(req.headers.get("x-workspace-id"), session_record=session_rec)
            filename, md = svc.export_project_markdown(ws, req.path_params["project_id"])
            return Response(
                content=md,
                media_type="text/markdown; charset=utf-8",
                headers={"Content-Disposition": f'attachment; filename="{filename}"'},
            )
        except ApiError as exc:
            return JSONResponse({"error": exc.message}, status_code=exc.status_code)
        except Exception as exc:
            return JSONResponse({"error": redact_secrets(str(exc))}, status_code=500)

    async def _static_file(filename: str, media_type: str) -> Response:
        static_dir = Path(__file__).resolve().parent / "static"
        target = (static_dir / filename).resolve()
        if static_dir not in target.parents or not target.is_file():
            return JSONResponse({"error": "Static asset not found."}, status_code=404)
        return Response(content=target.read_text(encoding="utf-8"), media_type=media_type)

    async def _demo_html(req: Request) -> Response:
        if svc.auth_enabled():
            cookie_tok = req.cookies.get(SESSION_COOKIE_NAME)
            if not svc.sessions.validate(cookie_tok):
                return RedirectResponse(url="/login", status_code=302)
        return await _static_file("demo.html", "text/html; charset=utf-8")

    async def _login_html(req: Request) -> Response:
        if svc.auth_enabled() and svc.sessions.validate(req.cookies.get(SESSION_COOKIE_NAME)):
            return RedirectResponse(url="/demo", status_code=302)
        return await _static_file("login.html", "text/html; charset=utf-8")

    async def _demo_css(req: Request) -> Response:
        return await _static_file("demo.css", "text/css; charset=utf-8")

    async def _demo_js(req: Request) -> Response:
        return await _static_file("demo.js", "application/javascript; charset=utf-8")

    async def _favicon(req: Request) -> Response:
        return await _static_file("favicon.svg", "image/svg+xml")

    async def _auth_login(req: Request) -> Response:
        limited = _check_rate_limit(req)
        if limited is not None:
            return limited
        if not svc.login_enabled():
            return JSONResponse({"error": "Demo passcode login is not enabled on this server."}, status_code=403)
        try:
            body = await _read_json_limited(req)
        except ApiError as exc:
            return JSONResponse({"error": exc.message}, status_code=exc.status_code)
        except json.JSONDecodeError:
            return JSONResponse({"error": "Invalid JSON body."}, status_code=400)
        passcode = str(body.get("passcode") or "") if isinstance(body, dict) else ""
        if not svc.verify_passcode(passcode):
            return JSONResponse({"error": "Invalid passcode."}, status_code=401)
        token, rec = svc.sessions.create(workspace_scope=svc.demo_workspace_lock)
        resp = JSONResponse({
            "authenticated": True,
            "expires_at": rec["expires_at"],
            "workspace_scope": rec["workspace_scope"],
        })
        resp.set_cookie(
            key=SESSION_COOKIE_NAME,
            value=token,
            max_age=svc.sessions.ttl_seconds,
            httponly=True,
            samesite="lax",
            secure=(svc.config.env == "production"),
            path="/",
        )
        return resp

    async def _auth_logout(req: Request) -> Response:
        try:
            cookie_tok = req.cookies.get(SESSION_COOKIE_NAME)
            if cookie_tok:
                _check_csrf(req, "cookie")
                svc.sessions.revoke(cookie_tok)
        except ApiError as exc:
            return JSONResponse({"error": exc.message}, status_code=exc.status_code)
        resp = JSONResponse({"authenticated": False})
        resp.delete_cookie(
            key=SESSION_COOKIE_NAME,
            path="/",
            samesite="lax",
            httponly=True,
            secure=(svc.config.env == "production"),
        )
        return resp

    async def _auth_session(req: Request) -> Response:
        cookie_tok = req.cookies.get(SESSION_COOKIE_NAME)
        rec = svc.sessions.validate(cookie_tok)
        if rec is not None:
            return JSONResponse({
                "authenticated": True,
                "auth_enabled": svc.auth_enabled(),
                "login_enabled": svc.login_enabled(),
                "auth_mode": "cookie",
                "workspace_scope": rec["workspace_scope"],
                "expires_at": rec["expires_at"],
            })
        return JSONResponse({
            "authenticated": not svc.auth_enabled(),
            "auth_enabled": svc.auth_enabled(),
            "login_enabled": svc.login_enabled(),
            "auth_mode": "none" if not svc.auth_enabled() else "unauthenticated",
            "workspace_scope": svc.demo_workspace_lock,
            "expires_at": None,
        })

    async def _sample_csv_endpoint(req: Request) -> Response:
        limited = _check_rate_limit(req)
        if limited is not None:
            return limited
        try:
            svc.authenticate_request(
                req.headers.get("authorization"),
                req.headers.get("x-api-key"),
                req.cookies.get(SESSION_COOKIE_NAME),
            )
        except ApiError as exc:
            return JSONResponse({"error": exc.message}, status_code=exc.status_code)
        csv_path = Path(__file__).resolve().parents[2] / "examples" / "sample_campaign_analytics.csv"
        if not csv_path.is_file():
            return JSONResponse({"error": "Sample CSV fixture not found."}, status_code=404)
        return Response(content=csv_path.read_text(encoding="utf-8"), media_type="text/csv; charset=utf-8")

    routes = [
        Route("/", _demo_html, methods=["GET", "HEAD"]),
        Route("/health", _ep(lambda ws, _, req: svc.health(), auth=False, rate_limit=False), methods=["GET"]),
        Route("/ready", _ep(lambda ws, _, req: svc.readiness(), auth=False, rate_limit=False), methods=["GET"]),
        Route("/login", _login_html, methods=["GET"]),
        Route("/auth/login", _auth_login, methods=["POST"]),
        Route("/auth/logout", _auth_logout, methods=["POST"]),
        Route("/auth/session", _auth_session, methods=["GET"]),
        Route("/demo", _demo_html, methods=["GET"]),
        Route("/demo/demo.css", _demo_css, methods=["GET"]),
        Route("/demo/demo.js", _demo_js, methods=["GET"]),
        Route("/favicon.ico", _favicon, methods=["GET"]),
        Route("/v1/workspace/summary", _ep(lambda ws, _, req: svc.workspace_summary(ws)), methods=["GET"]),
        Route("/v1/demo/sample-csv", _sample_csv_endpoint, methods=["GET"]),
        Route("/v1/projects", _ep(lambda ws, body, req: svc.create_project(ws, ProjectCreateRequest(**body))), methods=["POST"]),
        Route("/v1/projects", _ep(lambda ws, _, req: svc.list_projects(ws)), methods=["GET"]),
        Route("/v1/research", _ep(lambda ws, body, req: svc.run_research(ws, ResearchRequest(**body))), methods=["POST"]),
        Route("/v1/research/{research_id}", _ep(lambda ws, _, req: svc.get_research(ws, req.path_params["research_id"])), methods=["GET"]),
        Route("/v1/strategy", _ep(lambda ws, body, req: svc.run_strategy(ws, ResearchRequest(**body))), methods=["POST"]),
        Route("/v1/campaigns", _ep(lambda ws, body, req: svc.create_campaign(ws, CampaignRequest(**body))), methods=["POST"]),
        Route("/v1/analytics/import", _ep(lambda ws, body, req: svc.import_analytics(ws, AnalyticsRequest(**body))), methods=["POST"]),
        Route("/v1/evaluations", _ep(lambda ws, body, req: svc.run_evaluation(ws, EvaluateRequest(**body))), methods=["POST"]),
        Route("/v1/evaluations/{eval_id}/transition", _ep(lambda ws, body, req: svc.transition_evaluation(ws, req.path_params["eval_id"], TransitionRequest(**body))), methods=["POST"]),
        Route("/v1/runs/{run_id}", _ep(lambda ws, _, req: svc.get_run(ws, req.path_params["run_id"])), methods=["GET"]),
        Route("/v1/export/{project_id}", _export_endpoint, methods=["GET"]),
    ]
    return Starlette(debug=False, routes=routes)


def create_app(config: AppConfig | None = None) -> Any:
    """Create the optional FastAPI app when fastapi is installed; otherwise raise RuntimeError."""
    try:
        from fastapi import FastAPI, Header, HTTPException  # type: ignore[import-not-found]
    except ImportError as exc:
        raise RuntimeError(
            "FastAPI is not installed. Use create_starlette_app() or install optional fastapi dependency."
        ) from exc

    svc = PlatformBackendService(config=config)
    app = FastAPI(title="AI Marketing Crew API", version="0.2.0")

    def _call(auth: str | None, api_key: str | None, ws: str | None, fn: Any, *, require_auth: bool = True) -> dict[str, Any]:
        try:
            if require_auth:
                svc.authenticate(auth, api_key)
            workspace = svc.check_workspace(ws)
            return fn(workspace)
        except ApiError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

    @app.get("/health")
    def health() -> dict[str, Any]:
        return svc.health()

    @app.get("/ready")
    def ready() -> dict[str, Any]:
        return _call(None, None, "default", lambda _: svc.readiness(), require_auth=False)

    @app.post("/v1/projects")
    def create_project(req: ProjectCreateRequest, x_workspace_id: str | None = Header(default=None), authorization: str | None = Header(default=None), x_api_key: str | None = Header(default=None)) -> dict[str, Any]:
        return _call(authorization, x_api_key, x_workspace_id, lambda ws: svc.create_project(ws, req))

    @app.get("/v1/projects")
    def list_projects(x_workspace_id: str | None = Header(default=None), authorization: str | None = Header(default=None), x_api_key: str | None = Header(default=None)) -> dict[str, Any]:
        return _call(authorization, x_api_key, x_workspace_id, lambda ws: svc.list_projects(ws))

    @app.post("/v1/research")
    def run_research(req: ResearchRequest, x_workspace_id: str | None = Header(default=None), authorization: str | None = Header(default=None), x_api_key: str | None = Header(default=None)) -> dict[str, Any]:
        return _call(authorization, x_api_key, x_workspace_id, lambda ws: svc.run_research(ws, req))

    @app.get("/v1/research/{research_id}")
    def get_research(research_id: str, x_workspace_id: str | None = Header(default=None), authorization: str | None = Header(default=None), x_api_key: str | None = Header(default=None)) -> dict[str, Any]:
        return _call(authorization, x_api_key, x_workspace_id, lambda ws: svc.get_research(ws, research_id))

    @app.post("/v1/strategy")
    def run_strategy(req: ResearchRequest, x_workspace_id: str | None = Header(default=None), authorization: str | None = Header(default=None), x_api_key: str | None = Header(default=None)) -> dict[str, Any]:
        return _call(authorization, x_api_key, x_workspace_id, lambda ws: svc.run_strategy(ws, req))

    @app.post("/v1/campaigns")
    def create_campaign(req: CampaignRequest, x_workspace_id: str | None = Header(default=None), authorization: str | None = Header(default=None), x_api_key: str | None = Header(default=None)) -> dict[str, Any]:
        return _call(authorization, x_api_key, x_workspace_id, lambda ws: svc.create_campaign(ws, req))

    @app.post("/v1/analytics/import")
    def import_analytics(req: AnalyticsRequest, x_workspace_id: str | None = Header(default=None), authorization: str | None = Header(default=None), x_api_key: str | None = Header(default=None)) -> dict[str, Any]:
        return _call(authorization, x_api_key, x_workspace_id, lambda ws: svc.import_analytics(ws, req))

    @app.post("/v1/evaluations")
    def run_evaluation(req: EvaluateRequest, x_workspace_id: str | None = Header(default=None), authorization: str | None = Header(default=None), x_api_key: str | None = Header(default=None)) -> dict[str, Any]:
        return _call(authorization, x_api_key, x_workspace_id, lambda ws: svc.run_evaluation(ws, req))

    @app.post("/v1/evaluations/{eval_id}/transition")
    def transition_evaluation(eval_id: str, req: TransitionRequest, x_workspace_id: str | None = Header(default=None), authorization: str | None = Header(default=None), x_api_key: str | None = Header(default=None)) -> dict[str, Any]:
        return _call(authorization, x_api_key, x_workspace_id, lambda ws: svc.transition_evaluation(ws, eval_id, req))

    @app.get("/v1/runs/{run_id}")
    def get_run(run_id: str, x_workspace_id: str | None = Header(default=None), authorization: str | None = Header(default=None), x_api_key: str | None = Header(default=None)) -> dict[str, Any]:
        return _call(authorization, x_api_key, x_workspace_id, lambda ws: svc.get_run(ws, run_id))

    return app
