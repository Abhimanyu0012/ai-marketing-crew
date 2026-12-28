"""Workflow runner connecting brief validation, provider DI, logging, run tracking, and evaluation."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from .brief import load_brief, to_brief_model, to_crew_inputs
from .config import AppConfig
from .errors import MarketingCrewError
from .evaluator import evaluate_outputs, format_evaluation_markdown
from .logging_utils import get_structured_logger, log_event, redact_secrets
from .providers.base import LLMProvider, StorageProvider
from .providers.storage_provider import LocalFilesystemStorageProvider
from .schemas import WorkflowRunRecord, utc_now_iso


def run_workflow(
    brief_path: str | Path,
    *,
    strategy_runner: Callable[[dict[str, str]], str] | None = None,
    calendar_runner: Callable[[dict[str, str], str], str] | None = None,
    llm_provider: LLMProvider | None = None,
    storage_provider: StorageProvider | None = None,
    config: AppConfig | None = None,
    output_dir: str | Path | None = None,
    emit_logs: bool = False,
) -> dict[str, Any]:
    """Execute the two-step workflow with injected runners or LLMProvider and evaluate outputs."""
    cfg = config or AppConfig.from_env()
    brief = load_brief(brief_path)
    brief_model = to_brief_model(brief)
    crew_inputs = to_crew_inputs(brief)

    run_record = WorkflowRunRecord(
        project_id=brief_model.project_id,
        workflow_name="marketing_crew_sequential",
        status="running",
        metadata={"model": cfg.model, "env": cfg.env},
    )
    logger = get_structured_logger(level=cfg.log_level)

    logs: list[str] = []
    structured_logs: list[dict[str, Any]] = []

    def _record(event: str, message: str, *, level: str = "INFO", **fields: Any) -> None:
        safe_msg = redact_secrets(message)
        logs.append(f"[{datetime.now(timezone.utc).isoformat()}] {safe_msg}")
        if emit_logs:
            structured_logs.append(
                log_event(
                    logger,
                    event,
                    level=level,
                    run_id=run_record.run_id,
                    project_id=run_record.project_id,
                    message=safe_msg,
                    **fields,
                )
            )
        else:
            structured_logs.append(
                {
                    "ts": utc_now_iso(),
                    "level": level.upper(),
                    "event": event,
                    "run_id": run_record.run_id,
                    "project_id": run_record.project_id,
                    "message": safe_msg,
                    **fields,
                }
            )

    if strategy_runner is None:
        if llm_provider is None:
            raise MarketingCrewError("Provide either strategy_runner or llm_provider.")
        active_llm = llm_provider

        def _default_strategy(inp: dict[str, str]) -> str:
            return active_llm.generate(
                f"Create a 7-section strategy for {inp['brand_name']} targeting {inp['audience']}. Goal: {inp['goal']}",
                timeout_seconds=cfg.retry.timeout_seconds,
            )

        strategy_runner = _default_strategy

    if calendar_runner is None:
        if llm_provider is None:
            raise MarketingCrewError("Provide either calendar_runner or llm_provider.")
        active_llm = llm_provider

        def _default_calendar(inp: dict[str, str], strategy_ctx: str) -> str:
            return active_llm.generate(
                f"Using this strategy:\n{strategy_ctx}\nCreate a 7-day {inp['platforms']} calendar for {inp['brand_name']}.",
                timeout_seconds=cfg.retry.timeout_seconds,
            )

        calendar_runner = _default_calendar

    _record("brief_validated", f"Loaded and validated brief for '{brief['brand_name']}'")

    try:
        strategy_md = strategy_runner(crew_inputs)
        _record("strategist_completed", f"Strategist completed ({len(strategy_md)} chars)", chars=len(strategy_md))

        calendar_md = calendar_runner(crew_inputs, strategy_md)
        _record(
            "creator_completed",
            f"Content creator completed using strategy context ({len(calendar_md)} chars)",
            chars=len(calendar_md),
        )

        evaluation = evaluate_outputs(brief, strategy_md, calendar_md)
        eval_md = format_evaluation_markdown(evaluation)
        _record(
            "evaluation_completed",
            f"Evaluation completed: {evaluation['overall_score']}/100 ({evaluation['status']})",
            score=evaluation["overall_score"],
            status=evaluation["status"],
        )

        run_record.status = "completed"
        run_record.completed_at = utc_now_iso()
    except Exception as exc:
        run_record.status = "failed"
        run_record.completed_at = utc_now_iso()
        run_record.error = redact_secrets(str(exc))
        _record("workflow_failed", f"Workflow failed: {run_record.error}", level="ERROR")
        raise

    store = storage_provider
    if store is None and output_dir is not None:
        store = LocalFilesystemStorageProvider(output_dir)

    if store is not None:
        store.save_text("strategy.md", strategy_md)
        store.save_text("content_calendar.md", calendar_md)
        store.save_text("evaluation_report.md", eval_md)
        store.save_json("evaluation_report.json", evaluation)
        store.save_json("run_record.json", run_record.model_dump())
        store.save_text("execution.log", "\n".join(logs) + "\n")

    return {
        "brief": brief,
        "brief_model": brief_model,
        "project_id": run_record.project_id,
        "run_id": run_record.run_id,
        "run_record": run_record,
        "crew_inputs": crew_inputs,
        "strategy_md": strategy_md,
        "calendar_md": calendar_md,
        "evaluation": evaluation,
        "evaluation_md": eval_md,
        "logs": logs,
        "structured_logs": structured_logs,
    }
