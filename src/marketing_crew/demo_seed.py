"""Idempotent local demo workspace seeder (offline, zero API keys required).

Loads existing sample briefs and illustrative fixtures into a dedicated local
workspace (default: ``demo``) via the existing Phase 1–7 public interfaces.
Never overwrites existing records, never exposes secrets, and never bypasses
human approval gates.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .analytics import parse_analytics_csv
from .brief import load_brief, to_brief_model
from .config import AppConfig
from .governance import evaluate_with_governance
from .intelligence import MarketIntelligenceEngine
from .providers.research_provider import MockResearchProvider
from .repository import LocalJsonRepository, RecordNotFoundError, WorkspaceRepository, validate_identifier
from .schemas import EvidenceRecord
from .strategist import build_intelligence_strategy
from .studio import build_campaign_package

DEMO_WORKSPACE_ID = "demo"
DEMO_DISCLAIMER = (
    "ILLUSTRATIVE LOCAL DEMO DATA — Seeded briefs, research, strategy, drafts, and "
    "analytics rows are synthetic/simulated examples only. Not live client performance "
    "and not approved for publishing."
)

# Deterministic IDs keep repeated runs idempotent without duplicating records.
DEMO_IDS = {
    "motogear_project": "proj_motogear_demo",
    "motogear_research": "res_motogear_demo",
    "motogear_strategy": "strat_motogear_demo",
    "motogear_evaluation": "eval_motogear_demo",
    "motogear_campaign": "camp_motogear_demo",
    "nyra_project": "proj_nyra_skin_demo",
    "nyra_research": "res_nyra_demo",
    "nyra_strategy": "strat_nyra_demo",
    "nyra_evaluation": "eval_nyra_demo",
    "nyra_campaign": "camp_nyra_demo",
}


def _default_repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


def _create_if_absent(
    repository: WorkspaceRepository,
    workspace_id: str,
    collection: str,
    record_id: str,
    payload: dict[str, Any],
    created: list[str],
    skipped: list[str],
) -> None:
    """Create record only when missing so user edits and prior seeds are never overwritten."""
    key = f"{collection}/{record_id}"
    try:
        repository.get(workspace_id, collection, record_id)
        skipped.append(key)
        return
    except RecordNotFoundError:
        pass
    repository.create(workspace_id, collection, record_id, payload)
    created.append(key)


def seed_demo_workspace(
    *,
    storage_dir: str | Path | None = None,
    repository: WorkspaceRepository | None = None,
    workspace_id: str = DEMO_WORKSPACE_ID,
    repo_root: str | Path | None = None,
) -> dict[str, Any]:
    """Seed the local ``demo`` workspace idempotently with illustrative sample data.

    No live Groq credentials are required. Existing records with the same IDs are
    preserved untouched (never overwritten). Drafts remain unapproved.
    """
    ws = validate_identifier(workspace_id, label="workspace_id")
    root = Path(repo_root) if repo_root is not None else _default_repo_root()
    if repository is not None:
        repo = repository
    else:
        target_dir = Path(storage_dir) if storage_dir is not None else AppConfig.from_env().storage_dir
        repo = LocalJsonRepository(target_dir)

    created: list[str] = []
    skipped: list[str] = []
    limitations: list[str] = [
        "Seeded content uses existing illustrative fixtures; no live Groq API calls are made.",
        "Draft evaluations remain unapproved and campaign packages keep ready_to_publish=False.",
        "Sample analytics rows are entirely simulated (provenance='sample_simulated').",
    ]

    # 1. Projects (MotoGear + Nyra Skin briefs)
    motogear_brief = load_brief(root / "briefs" / "motogear.json")
    nyra_brief = load_brief(root / "briefs" / "nyra_skincare.json")

    motogear_proj = to_brief_model(motogear_brief).model_dump()
    motogear_proj["project_id"] = DEMO_IDS["motogear_project"]
    motogear_proj["data_provenance"] = "illustrative_demo_fixture"
    _create_if_absent(repo, ws, "projects", DEMO_IDS["motogear_project"], motogear_proj, created, skipped)

    nyra_proj = to_brief_model(nyra_brief).model_dump()
    nyra_proj["project_id"] = DEMO_IDS["nyra_project"]
    nyra_proj["data_provenance"] = "illustrative_demo_fixture"
    _create_if_absent(repo, ws, "projects", DEMO_IDS["nyra_project"], nyra_proj, created, skipped)

    # 2. Research (both Nyra and MotoGear illustrative fixtures via MarketIntelligenceEngine)
    fixture_path = root / "examples" / "nyra_skincare_research_fixture.json"
    fixture = json.loads(fixture_path.read_text(encoding="utf-8"))
    evidence_records = [EvidenceRecord(**doc) for doc in fixture.get("documents", [])]
    report = MarketIntelligenceEngine(provider=MockResearchProvider(evidence_records)).run(
        nyra_brief,
        competitors=fixture.get("competitors", []),
        audience_notes=fixture.get("audience_notes", []),
        trends=fixture.get("trends", []),
    )
    report_payload = report.model_dump()
    report_payload["research_id"] = DEMO_IDS["nyra_research"]
    report_payload["project_id"] = DEMO_IDS["nyra_project"]
    report_payload["brand_name"] = nyra_brief["brand_name"]
    report_payload["approved_by_human"] = False
    report_payload["data_provenance"] = "illustrative_demo_fixture"
    report_payload["disclaimer"] = DEMO_DISCLAIMER
    _create_if_absent(repo, ws, "research", DEMO_IDS["nyra_research"], report_payload, created, skipped)

    motogear_ev = [
        EvidenceRecord(
            claim_id="mg_ev_1",
            claim_text="Illustrative fixture: Commuters respond to quick 30-second fitment and utility demos.",
            source_ref="fixture://motogear-demo-seed/fitment-note",
            source_title="Illustrative MotoGear Audience Note",
            classification="estimate",
        ),
        EvidenceRecord(
            claim_id="mg_ev_2",
            claim_text="Illustrative fixture: Unverified pricing/spec claims must stay marked with [VERIFY ...].",
            source_ref="fixture://motogear-demo-seed/compliance-note",
            source_title="Illustrative Brand Guardrail Note",
            classification="observed_fact",
        ),
    ]
    motogear_report = MarketIntelligenceEngine(provider=MockResearchProvider(motogear_ev)).run(motogear_brief)
    motogear_report_payload = motogear_report.model_dump()
    motogear_report_payload["research_id"] = DEMO_IDS["motogear_research"]
    motogear_report_payload["project_id"] = DEMO_IDS["motogear_project"]
    motogear_report_payload["brand_name"] = motogear_brief["brand_name"]
    motogear_report_payload["approved_by_human"] = False
    motogear_report_payload["data_provenance"] = "illustrative_demo_fixture"
    motogear_report_payload["disclaimer"] = DEMO_DISCLAIMER
    _create_if_absent(repo, ws, "research", DEMO_IDS["motogear_research"], motogear_report_payload, created, skipped)

    # 3. Strategies (evidence-linked illustrative strategies; approved_by_human=False)
    strategy = build_intelligence_strategy(
        nyra_brief,
        report,
        require_approved_research=False,
    )
    strategy_payload = {k: v for k, v in strategy.items() if k != "structured_strategy"}
    strategy_payload["strategy_id"] = DEMO_IDS["nyra_strategy"]
    strategy_payload["project_id"] = DEMO_IDS["nyra_project"]
    strategy_payload["brand_name"] = nyra_brief["brand_name"]
    strategy_payload["research_id"] = DEMO_IDS["nyra_research"]
    strategy_payload["approved_by_human"] = False
    strategy_payload["data_provenance"] = "illustrative_demo_fixture"
    strategy_payload["disclaimer"] = DEMO_DISCLAIMER
    _create_if_absent(repo, ws, "strategies", DEMO_IDS["nyra_strategy"], strategy_payload, created, skipped)

    motogear_strategy = build_intelligence_strategy(
        motogear_brief,
        motogear_report,
        require_approved_research=False,
    )
    motogear_strategy_payload = {k: v for k, v in motogear_strategy.items() if k != "structured_strategy"}
    motogear_strategy_payload["strategy_id"] = DEMO_IDS["motogear_strategy"]
    motogear_strategy_payload["project_id"] = DEMO_IDS["motogear_project"]
    motogear_strategy_payload["brand_name"] = motogear_brief["brand_name"]
    motogear_strategy_payload["research_id"] = DEMO_IDS["motogear_research"]
    motogear_strategy_payload["approved_by_human"] = False
    motogear_strategy_payload["data_provenance"] = "illustrative_demo_fixture"
    motogear_strategy_payload["disclaimer"] = DEMO_DISCLAIMER
    _create_if_absent(repo, ws, "strategies", DEMO_IDS["motogear_strategy"], motogear_strategy_payload, created, skipped)

    # 4. Evaluations (both drafts evaluated through Phase 4 governance — never auto-approved)
    strategy_md = (root / "examples" / "motogear_strategy.md").read_text(encoding="utf-8")
    calendar_md = (root / "content_calendar.md").read_text(encoding="utf-8")
    evaluation = evaluate_with_governance(
        motogear_brief,
        strategy_md,
        calendar_md,
        research=motogear_report,
        project_id=DEMO_IDS["motogear_project"],
        run_id="run_motogear_demo_seed",
    )
    evaluation["evaluation_id"] = DEMO_IDS["motogear_evaluation"]
    evaluation["brand_name"] = motogear_brief["brand_name"]
    evaluation["data_provenance"] = "illustrative_demo_fixture"
    evaluation["disclaimer"] = DEMO_DISCLAIMER
    _create_if_absent(repo, ws, "evaluations", DEMO_IDS["motogear_evaluation"], evaluation, created, skipped)

    nyra_strategy_md = str(strategy_payload.get("strategy_md") or "# Nyra Skin Strategy (Illustrative Draft)")
    nyra_calendar_md = (
        "# Nyra Skin 7-Day Content Calendar (Illustrative Draft)\n\n"
        "- Day 1: Beginner AM/PM routine checklist [VERIFY PRODUCT LINE]\n"
        "- Day 2: Patch-test reminder reel [VERIFY DERM GUIDANCE]\n"
        "- Day 3: Ingredient education carousel [VERIFY SPECS]\n"
    )
    nyra_evaluation = evaluate_with_governance(
        nyra_brief,
        nyra_strategy_md,
        nyra_calendar_md,
        research=report,
        project_id=DEMO_IDS["nyra_project"],
        run_id="run_nyra_demo_seed",
    )
    nyra_evaluation["evaluation_id"] = DEMO_IDS["nyra_evaluation"]
    nyra_evaluation["brand_name"] = nyra_brief["brand_name"]
    nyra_evaluation["data_provenance"] = "illustrative_demo_fixture"
    nyra_evaluation["disclaimer"] = DEMO_DISCLAIMER
    _create_if_absent(repo, ws, "evaluations", DEMO_IDS["nyra_evaluation"], nyra_evaluation, created, skipped)

    # 5. Campaign packages (both illustrative; ready_to_publish stays False)
    campaign = build_campaign_package(
        motogear_brief,
        strategy_md=strategy_md,
        instagram_calendar_md=calendar_md,
        channels=["instagram", "linkedin", "email"],
        total_budget_inr=15000.0,
        research=motogear_report,
        strategy=motogear_strategy_payload,
        governance_record=evaluation,
    )
    campaign["package_id"] = DEMO_IDS["motogear_campaign"]
    campaign["project_id"] = DEMO_IDS["motogear_project"]
    campaign["ready_to_publish"] = False
    campaign["data_provenance"] = "illustrative_demo_fixture"
    campaign["disclaimer"] = DEMO_DISCLAIMER
    _create_if_absent(repo, ws, "campaigns", DEMO_IDS["motogear_campaign"], campaign, created, skipped)

    nyra_campaign = build_campaign_package(
        nyra_brief,
        strategy_md=nyra_strategy_md,
        instagram_calendar_md=nyra_calendar_md,
        channels=["instagram", "linkedin", "email"],
        total_budget_inr=18000.0,
        research=report,
        strategy=strategy_payload,
        governance_record=nyra_evaluation,
    )
    nyra_campaign["package_id"] = DEMO_IDS["nyra_campaign"]
    nyra_campaign["project_id"] = DEMO_IDS["nyra_project"]
    nyra_campaign["ready_to_publish"] = False
    nyra_campaign["data_provenance"] = "illustrative_demo_fixture"
    nyra_campaign["disclaimer"] = DEMO_DISCLAIMER
    _create_if_absent(repo, ws, "campaigns", DEMO_IDS["nyra_campaign"], nyra_campaign, created, skipped)

    # 6. Sample simulated analytics CSV validated via Phase 5 ingestion interface.
    # Imported on demand via /v1/analytics/import (which persists to the 'analytics' collection).
    csv_path = root / "examples" / "sample_campaign_analytics.csv"
    analytics_result = parse_analytics_csv(
        csv_path.read_text(encoding="utf-8"),
        source_name="examples/sample_campaign_analytics.csv",
    )
    analytics_preview = {
        "provenance": "sample_simulated",
        "disclaimer": "SAMPLE / SIMULATED DATA ONLY — Not live client performance.",
        "source_name": "examples/sample_campaign_analytics.csv",
        "row_count": len(analytics_result["rows"]),
        "summary": analytics_result["summary"],
        "issues": analytics_result["issues"],
        "error": analytics_result["error"],
    }
    limitations.append(
        "Sample CSV is validated at seed time and imported/persisted on demand via /v1/analytics/import "
        "(using the workspace 'analytics' collection)."
    )

    return {
        "workspace_id": ws,
        "disclaimer": DEMO_DISCLAIMER,
        "created_count": len(created),
        "skipped_count": len(skipped),
        "created": created,
        "skipped": skipped,
        "analytics_preview": analytics_preview,
        "limitations": limitations,
    }


def main() -> None:
    result = seed_demo_workspace()
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
