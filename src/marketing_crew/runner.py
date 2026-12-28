"""Workflow runner connecting brief validation, two-agent execution, and evaluation."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from .brief import load_brief, to_crew_inputs
from .evaluator import evaluate_outputs, format_evaluation_markdown


def run_workflow(
    brief_path: str | Path,
    *,
    strategy_runner: Callable[[dict[str, str]], str],
    calendar_runner: Callable[[dict[str, str], str], str],
    output_dir: str | Path | None = None,
) -> dict[str, Any]:
    """Execute the two-step workflow with injected/mocked or CrewAI runners and evaluate outputs."""
    brief = load_brief(brief_path)
    crew_inputs = to_crew_inputs(brief)

    logs: list[str] = []
    started = datetime.now(timezone.utc).isoformat()
    logs.append(f"[{started}] Loaded and validated brief for '{brief['brand_name']}'")

    strategy_md = strategy_runner(crew_inputs)
    logs.append(f"[{datetime.now(timezone.utc).isoformat()}] Strategist completed ({len(strategy_md)} chars)")

    calendar_md = calendar_runner(crew_inputs, strategy_md)
    logs.append(f"[{datetime.now(timezone.utc).isoformat()}] Content creator completed using strategy context ({len(calendar_md)} chars)")

    evaluation = evaluate_outputs(brief, strategy_md, calendar_md)
    eval_md = format_evaluation_markdown(evaluation)
    logs.append(
        f"[{datetime.now(timezone.utc).isoformat()}] Evaluation completed: {evaluation['overall_score']}/100 ({evaluation['status']})"
    )

    if output_dir is not None:
        out = Path(output_dir)
        out.mkdir(parents=True, exist_ok=True)
        (out / "strategy.md").write_text(strategy_md, encoding="utf-8")
        (out / "content_calendar.md").write_text(calendar_md, encoding="utf-8")
        (out / "evaluation_report.md").write_text(eval_md, encoding="utf-8")
        (out / "evaluation_report.json").write_text(json.dumps(evaluation, indent=2), encoding="utf-8")
        (out / "execution.log").write_text("\n".join(logs) + "\n", encoding="utf-8")

    return {
        "brief": brief,
        "crew_inputs": crew_inputs,
        "strategy_md": strategy_md,
        "calendar_md": calendar_md,
        "evaluation": evaluation,
        "evaluation_md": eval_md,
        "logs": logs,
    }
