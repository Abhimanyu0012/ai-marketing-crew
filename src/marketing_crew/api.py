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
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from .analytics import ingest_json_records, parse_analytics_csv
from .brief import to_brief_model, validate_brief
from .config import AppConfig
from .governance import GovernanceStatus, evaluate_with_governance, transition_approval_status
from .intelligence import MarketIntelligenceEngine
from .logging_utils import redact_secrets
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
    ) -> None:
        self.config = config or AppConfig.from_env()
        self.repository = repository or LocalJsonRepository(self.config.storage_dir)
        self.research_provider = research_provider
        self.llm_provider = llm_provider
        raw_key = api_key if api_key is not None else os.environ.get("API_KEY")
        self.api_key = raw_key.strip() if raw_key and raw_key.strip() else None

    def auth_enabled(self) -> bool:
        return bool(self.api_key)

    def authenticate(self, authorization: str | None = None, x_api_key: str | None = None) -> None:
        """Enforce constant-time API key authentication when API_KEY is configured."""
        if not self.api_key:
            return
        token = ""
        if authorization and authorization.lower().startswith("bearer "):
            token = authorization[7:].strip()
        elif x_api_key:
            token = x_api_key.strip()
        if not token or not hmac.compare_digest(token, self.api_key):
            raise ApiError(401, "Missing or invalid API credentials.")

    def check_workspace(self, workspace_id: str | None) -> str:
        raw = workspace_id if (workspace_id is not None and str(workspace_id).strip() != "") else "default"
        try:
            return validate_identifier(raw, label="workspace_id")
        except RepositoryError as exc:
            raise ApiError(400, str(exc)) from exc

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

        return {
            "workspace_id": workspace_id,
            "projects": _safe_list("projects"),
            "research": _safe_list("research"),
            "strategies": _safe_list("strategies"),
            "campaigns": _safe_list("campaigns"),
            "evaluations": _safe_list("evaluations"),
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

        lines.extend([
            "",
            "## 6. Analytics",
            "_No retrievable analytics records are stored in the repository "
            "(LocalJsonRepository.ALLOWED_COLLECTIONS excludes 'analytics'). "
            "Sample/simulated analytics can be imported on demand via `POST /v1/analytics/import`._",
            "",
        ])

        markdown = redact_secrets("\n".join(lines).strip() + "\n")
        return f"{pid}-report.md", markdown


def create_starlette_app(service: PlatformBackendService | None = None) -> Any:
    """Create a live ASGI Starlette app (uses already-installed starlette)."""
    from starlette.applications import Starlette
    from starlette.requests import Request
    from starlette.responses import JSONResponse, Response
    from starlette.routing import Route

    svc = service or PlatformBackendService()

    async def _handle(request: Request, fn: Any, *, auth: bool = True) -> JSONResponse:
        try:
            if auth:
                svc.authenticate(request.headers.get("authorization"), request.headers.get("x-api-key"))
            ws = svc.check_workspace(request.headers.get("x-workspace-id"))
            body = await request.json() if request.method == "POST" else None
            return JSONResponse(fn(ws, body))
        except ApiError as exc:
            return JSONResponse({"error": exc.message}, status_code=exc.status_code)
        except json.JSONDecodeError:
            return JSONResponse({"error": "Invalid JSON body."}, status_code=400)
        except Exception as exc:
            return JSONResponse({"error": redact_secrets(str(exc))}, status_code=422)

    def _ep(fn: Any, *, auth: bool = True) -> Any:
        async def _endpoint(req: Request) -> JSONResponse:
            return await _handle(req, lambda ws, body: fn(ws, body, req), auth=auth)

        return _endpoint

    async def _export_endpoint(req: Request) -> Response:
        try:
            svc.authenticate(req.headers.get("authorization"), req.headers.get("x-api-key"))
            ws = svc.check_workspace(req.headers.get("x-workspace-id"))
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
        return await _static_file("demo.html", "text/html; charset=utf-8")

    async def _demo_css(req: Request) -> Response:
        return await _static_file("demo.css", "text/css; charset=utf-8")

    async def _demo_js(req: Request) -> Response:
        return await _static_file("demo.js", "application/javascript; charset=utf-8")

    async def _sample_csv_endpoint(req: Request) -> Response:
        try:
            svc.authenticate(req.headers.get("authorization"), req.headers.get("x-api-key"))
        except ApiError as exc:
            return JSONResponse({"error": exc.message}, status_code=exc.status_code)
        csv_path = Path(__file__).resolve().parents[2] / "examples" / "sample_campaign_analytics.csv"
        if not csv_path.is_file():
            return JSONResponse({"error": "Sample CSV fixture not found."}, status_code=404)
        return Response(content=csv_path.read_text(encoding="utf-8"), media_type="text/csv; charset=utf-8")

    routes = [
        Route("/health", _ep(lambda ws, _, req: svc.health(), auth=False), methods=["GET"]),
        Route("/ready", _ep(lambda ws, _, req: svc.readiness(), auth=False), methods=["GET"]),
        Route("/demo", _demo_html, methods=["GET"]),
        Route("/demo/demo.css", _demo_css, methods=["GET"]),
        Route("/demo/demo.js", _demo_js, methods=["GET"]),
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
