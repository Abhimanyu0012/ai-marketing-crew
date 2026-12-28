"""Phase 4: Governance, Quality Gates, Approval Lifecycle, and Audit History.

Extends the existing 8-dimension evaluator non-breakingly. Default thresholds are
configurable operational policies, NOT scientifically established standards.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Callable, Literal

from pydantic import BaseModel, Field

from .evaluator import evaluate_outputs
from .schemas import ApprovalState, ResearchReport, ReviewHistoryEntry, stable_id, utc_now_iso

GOVERNANCE_SCHEMA_VERSION = "2.0.0"

GovernanceStatus = Literal["DRAFT", "PENDING_REVIEW", "APPROVED", "REJECTED", "REVISION_REQUIRED"]
RiskLevel = Literal["low", "medium", "high", "critical"]

ALLOWED_TRANSITIONS: dict[GovernanceStatus, frozenset[GovernanceStatus]] = {
    "DRAFT": frozenset({"PENDING_REVIEW"}),
    "PENDING_REVIEW": frozenset({"APPROVED", "REJECTED", "REVISION_REQUIRED"}),
    "REVISION_REQUIRED": frozenset({"PENDING_REVIEW", "REJECTED"}),
    "REJECTED": frozenset({"PENDING_REVIEW", "REVISION_REQUIRED"}),
    "APPROVED": frozenset({"REVISION_REQUIRED", "REJECTED"}),
}

_TO_GOVERNANCE_STATUS: dict[str, GovernanceStatus] = {
    "draft": "DRAFT",
    "DRAFT": "DRAFT",
    "pending_review": "PENDING_REVIEW",
    "PENDING_REVIEW": "PENDING_REVIEW",
    "approved": "APPROVED",
    "APPROVED": "APPROVED",
    "rejected": "REJECTED",
    "REJECTED": "REJECTED",
    "needs_revision": "REVISION_REQUIRED",
    "REVISION_REQUIRED": "REVISION_REQUIRED",
}


class GovernancePolicy(BaseModel):
    """Configurable operational policy thresholds for quality gates."""

    min_quality_score: float = Field(default=70.0, ge=0.0, le=100.0)
    min_factual_completeness: float = Field(default=80.0, ge=0.0, le=100.0)
    max_unresolved_critical_claims: int = Field(default=0, ge=0)
    max_unresolved_placeholders: int = Field(default=0, ge=0)
    require_evidence_traceability: bool = True
    require_human_approval: bool = True
    allow_illustrative_approval: bool = False
    max_source_age_days: int = Field(default=90, ge=1)


class QualityGateResult(BaseModel):
    gate: str
    passed: bool
    mandatory: bool = True
    reason: str


class AuditEvent(BaseModel):
    event_id: str
    project_id: str
    run_id: str
    output_id: str
    version: int = Field(default=1, ge=1)
    event_type: str
    actor: str
    timestamp: str
    reason: str = ""
    previous_status: GovernanceStatus | None = None
    new_status: GovernanceStatus | None = None


def _parse_iso_days_old(ts: str) -> int | None:
    try:
        dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return max(0, (datetime.now(timezone.utc) - dt).days)
    except ValueError:
        return None


def _is_illustrative(research: ResearchReport | None) -> bool:
    if research is None:
        return False
    if any("fixture://" in e.source_ref.lower() or "illustrative" in e.source_title.lower() for e in research.evidence_registry):
        return True
    if any("fictional" in c.name.lower() for c in research.competitor_matrix):
        return True
    return False


def check_evidence_traceability(
    research: ResearchReport | None,
    strategy_md: str,
    *,
    max_source_age_days: int = 90,
) -> dict[str, Any]:
    """Compute evidence coverage, traceability, freshness, conflicts, and consistency."""
    if research is None:
        return {
            "evidence_coverage_score": 0,
            "source_traceability_score": 0,
            "source_freshness_ok": False,
            "unsupported_claim_count": 0,
            "conflicting_evidence_count": 0,
            "estimate_labeling_ok": True,
            "research_completeness_score": 0,
            "strategy_to_research_consistency": 0,
        }

    total_ev = len(research.evidence_registry)
    with_source = sum(1 for e in research.evidence_registry if e.source_ref.strip() and e.source_title.strip())
    fresh_count = 0
    for ev in research.evidence_registry:
        age = _parse_iso_days_old(ev.retrieved_at)
        if age is not None and age <= max_source_age_days:
            fresh_count += 1

    cited_in_strategy = sum(1 for e in research.evidence_registry if e.claim_id in (strategy_md or ""))
    estimates_present = any(e.classification == "estimate" for e in research.evidence_registry)
    estimate_labeled = (not estimates_present) or (
        "estimate" in (strategy_md or "").lower() or "verify" in (strategy_md or "").lower()
    )

    coverage = 100 if (total_ev > 0 and not research.unsupported_claims) else (60 if total_ev > 0 else 0)
    traceability = int((with_source / total_ev) * 100) if total_ev else 0
    completeness = 0 if research.is_partial else min(
        100,
        (35 if research.evidence_registry else 0)
        + (25 if research.competitor_matrix else 0)
        + (20 if research.audience_segments else 0)
        + (20 if research.trends else 0),
    )
    consistency = int((cited_in_strategy / total_ev) * 100) if total_ev else 0

    return {
        "evidence_coverage_score": coverage,
        "source_traceability_score": traceability,
        "source_freshness_ok": total_ev > 0 and fresh_count == total_ev,
        "unsupported_claim_count": len(research.unsupported_claims),
        "conflicting_evidence_count": len(research.conflicting_evidence),
        "estimate_labeling_ok": estimate_labeled,
        "research_completeness_score": completeness,
        "strategy_to_research_consistency": consistency,
    }


def check_factual_completeness(base_eval: dict[str, Any], policy: GovernancePolicy) -> list[QualityGateResult]:
    """Evaluate mandatory factual completeness, critical claim, and placeholder gates."""
    fc = float(base_eval.get("factual_completeness_score", 0.0))
    critical = bool(base_eval.get("critical_failure", False))
    placeholders = int(base_eval.get("unresolved_placeholders", 0))
    return [
        QualityGateResult(
            gate="critical_claims",
            passed=(not critical) or policy.max_unresolved_critical_claims > 0,
            mandatory=True,
            reason="No critical unverified claims detected." if not critical else "Critical unverified claims detected.",
        ),
        QualityGateResult(
            gate="factual_completeness",
            passed=fc >= policy.min_factual_completeness,
            mandatory=True,
            reason=f"Factual completeness {fc}/100 (policy min {policy.min_factual_completeness}).",
        ),
        QualityGateResult(
            gate="unresolved_placeholders",
            passed=placeholders <= policy.max_unresolved_placeholders,
            mandatory=True,
            reason=f"{placeholders} unresolved [VERIFY ...] placeholder(s) (policy max {policy.max_unresolved_placeholders}).",
        ),
    ]


def check_brand_audience_relevance(base_eval: dict[str, Any], policy: GovernancePolicy) -> list[QualityGateResult]:
    """Check 8-dimension content quality score against operational minimum."""
    cq = float(base_eval.get("content_quality_score", base_eval.get("overall_score", 0.0)))
    return [
        QualityGateResult(
            gate="content_quality_score",
            passed=cq >= policy.min_quality_score,
            mandatory=True,
            reason=f"Content quality {cq}/100 (policy min {policy.min_quality_score}).",
        )
    ]


def evaluate_quality_policy(
    base_eval: dict[str, Any],
    research_checks: dict[str, Any],
    policy: GovernancePolicy,
    *,
    is_illustrative: bool = False,
) -> list[QualityGateResult]:
    """Evaluate all configured quality gates. High quality never overrides failed factual gates."""
    gates = check_brand_audience_relevance(base_eval, policy) + check_factual_completeness(base_eval, policy)
    if policy.require_evidence_traceability:
        tr_ok = research_checks.get("source_traceability_score", 0) == 100
        gates.append(
            QualityGateResult(
                gate="evidence_traceability",
                passed=tr_ok,
                mandatory=True,
                reason=f"Source traceability {research_checks.get('source_traceability_score', 0)}% (required 100%).",
            )
        )
    if is_illustrative and not policy.allow_illustrative_approval:
        gates.append(
            QualityGateResult(
                gate="illustrative_research_safeguard",
                passed=False,
                mandatory=True,
                reason="Synthetic/illustrative research cannot be approved as verified real-world intelligence.",
            )
        )
    return gates


def classify_risk_level(
    base_eval: dict[str, Any],
    research_checks: dict[str, Any],
    *,
    is_illustrative: bool = False,
) -> RiskLevel:
    if base_eval.get("critical_failure"):
        return "critical"
    if research_checks.get("conflicting_evidence_count", 0) > 0 or int(base_eval.get("unresolved_placeholders", 0)) > 0:
        return "high"
    if is_illustrative or research_checks.get("unsupported_claim_count", 0) > 0:
        return "medium"
    return "low"


def check_approval_eligibility(gates: list[QualityGateResult]) -> tuple[bool, list[str]]:
    failed = [g.reason for g in gates if g.mandatory and not g.passed]
    return len(failed) == 0, failed


def create_audit_event(
    *,
    project_id: str,
    run_id: str,
    output_id: str,
    version: int,
    event_type: str,
    actor: str,
    reason: str = "",
    previous_status: GovernanceStatus | None = None,
    new_status: GovernanceStatus | None = None,
    id_factory: Callable[[str], str] | None = None,
    clock: Callable[[], str] | None = None,
) -> AuditEvent:
    eid = id_factory("aud") if id_factory else stable_id("aud")
    ts = clock() if clock else utc_now_iso()
    return AuditEvent(
        event_id=eid,
        project_id=project_id,
        run_id=run_id,
        output_id=output_id,
        version=version,
        event_type=event_type,
        actor=actor,
        timestamp=ts,
        reason=reason.strip(),
        previous_status=previous_status,
        new_status=new_status,
    )


def transition_approval_status(
    record: dict[str, Any],
    *,
    actor: str,
    new_status: GovernanceStatus,
    reason: str = "",
    enforce_gates: bool = True,
    id_factory: Callable[[str], str] | None = None,
    clock: Callable[[], str] | None = None,
) -> dict[str, Any]:
    """Validate and apply an approval lifecycle transition with audit logging."""
    current = _TO_GOVERNANCE_STATUS.get(str(record.get("approval_state", "DRAFT")), "DRAFT")
    if new_status not in ALLOWED_TRANSITIONS.get(current, frozenset()):
        raise ValueError(f"Invalid transition from '{current}' to '{new_status}'.")
    if new_status in ("REJECTED", "REVISION_REQUIRED") and not reason.strip():
        raise ValueError(f"A reviewer reason is required when transitioning to '{new_status}'.")
    if new_status == "APPROVED" and enforce_gates and not record.get("approval_eligible", False):
        raise ValueError("Cannot approve output: mandatory quality gates failed.")

    event = create_audit_event(
        project_id=str(record.get("project_id", "proj_unknown")),
        run_id=str(record.get("run_id", "run_unknown")),
        output_id=str(record.get("output_id", "out_unknown")),
        version=int(record.get("version", 1)),
        event_type="status_transition",
        actor=actor,
        reason=reason,
        previous_status=current,
        new_status=new_status,
        id_factory=id_factory,
        clock=clock,
    )
    updated = dict(record)
    updated["approval_state"] = new_status
    updated["governance_status"] = new_status
    updated["audit_events"] = list(record.get("audit_events", [])) + [event.model_dump()]
    return updated


def bump_output_version(
    record: dict[str, Any],
    *,
    actor: str,
    reason: str = "Updated output revision",
    id_factory: Callable[[str], str] | None = None,
    clock: Callable[[], str] | None = None,
) -> dict[str, Any]:
    """Increment output version and record an auditable version-bump event."""
    new_version = int(record.get("version", 1)) + 1
    event = create_audit_event(
        project_id=str(record.get("project_id", "proj_unknown")),
        run_id=str(record.get("run_id", "run_unknown")),
        output_id=str(record.get("output_id", "out_unknown")),
        version=new_version,
        event_type="version_bumped",
        actor=actor,
        reason=reason,
        previous_status=_TO_GOVERNANCE_STATUS.get(str(record.get("approval_state", "DRAFT")), "DRAFT"),
        new_status="DRAFT",
        id_factory=id_factory,
        clock=clock,
    )
    updated = dict(record)
    updated["version"] = new_version
    updated["approval_state"] = "DRAFT"
    updated["governance_status"] = "DRAFT"
    updated["audit_events"] = list(record.get("audit_events", [])) + [event.model_dump()]
    return updated


def evaluate_with_governance(
    brief: dict[str, Any],
    strategy_md: str,
    calendar_md: str,
    *,
    research: ResearchReport | None = None,
    policy: GovernancePolicy | None = None,
    approval_state: ApprovalState = "pending_review",
    review_history: list[ReviewHistoryEntry] | None = None,
    max_source_age_days: int = 90,
    project_id: str | None = None,
    run_id: str | None = None,
    output_id: str | None = None,
    version: int = 1,
    id_factory: Callable[[str], str] | None = None,
    clock: Callable[[], str] | None = None,
) -> dict[str, Any]:
    """Run the original 8-dimension evaluator untouched and attach v2 governance checks."""
    active_policy = policy or GovernancePolicy(max_source_age_days=max_source_age_days)
    base_eval = evaluate_outputs(brief, strategy_md, calendar_md)
    research_checks = check_evidence_traceability(research, strategy_md, max_source_age_days=active_policy.max_source_age_days)
    is_illustrative = _is_illustrative(research)

    gates = evaluate_quality_policy(base_eval, research_checks, active_policy, is_illustrative=is_illustrative)
    eligible, failed_reasons = check_approval_eligibility(gates)
    risk_level = classify_risk_level(base_eval, research_checks, is_illustrative=is_illustrative)

    governance_notes: list[str] = []
    if research is None:
        governance_notes.append("No ResearchReport attached; evaluated using baseline v1 deterministic checks only.")
    else:
        if research.is_partial:
            governance_notes.append("Research report is partial; human verification required.")
        if research.conflicting_evidence:
            governance_notes.append(f"Detected {len(research.conflicting_evidence)} conflicting evidence flag(s).")
        if is_illustrative:
            governance_notes.append("Synthetic/illustrative research detected.")

    pid = project_id or (research.project_id if research else stable_id("proj", brief["brand_name"].lower()))
    rid = run_id or (id_factory("run") if id_factory else stable_id("run"))
    oid = output_id or (id_factory("out") if id_factory else stable_id("out"))
    eval_id = id_factory("eval") if id_factory else stable_id("eval")
    ts = clock() if clock else utc_now_iso()

    eval_event = create_audit_event(
        project_id=pid,
        run_id=rid,
        output_id=oid,
        version=version,
        event_type="governance_evaluated",
        actor="system",
        reason=f"Risk={risk_level}; eligible={eligible}",
        new_status=_TO_GOVERNANCE_STATUS.get(approval_state, "PENDING_REVIEW"),
        id_factory=id_factory,
        clock=clock,
    )

    return {
        "schema_version": GOVERNANCE_SCHEMA_VERSION,
        "evaluation_id": eval_id,
        "evaluated_at": ts,
        "project_id": pid,
        "run_id": rid,
        "output_id": oid,
        "version": version,
        "workflow_status": "needs_review" if not base_eval["ready_to_publish"] else "awaiting_sign_off",
        "approval_state": approval_state,
        "governance_status": _TO_GOVERNANCE_STATUS.get(approval_state, "PENDING_REVIEW"),
        "risk_level": risk_level,
        "approval_eligible": eligible,
        "failed_gates": failed_reasons,
        "quality_gates": [g.model_dump() for g in gates],
        "policy": active_policy.model_dump(),
        "review_history": [entry.model_dump() for entry in (review_history or [])],
        "audit_events": [eval_event.model_dump()],
        "baseline_evaluation": base_eval,
        "research_checks": research_checks,
        "governance_notes": governance_notes,
        "audit_trail": [ev.source_ref for ev in (research.evidence_registry if research else [])],
    }


def record_review_decision(
    record: dict[str, Any],
    *,
    reviewer: str,
    decision: ApprovalState,
    reason: str = "",
) -> dict[str, Any]:
    """Append an auditable human review entry (backward-compatible with legacy callers)."""
    if decision in ("rejected", "needs_revision") and not reason.strip():
        raise ValueError(f"A rejection reason is required when decision='{decision}'.")
    entry = ReviewHistoryEntry(reviewer=reviewer, state=decision, reason=reason.strip())
    event = create_audit_event(
        project_id=str(record.get("project_id", "proj_unknown")),
        run_id=str(record.get("run_id", "run_unknown")),
        output_id=str(record.get("output_id", "out_unknown")),
        version=int(record.get("version", 1)),
        event_type="human_review_decision",
        actor=reviewer,
        reason=reason,
        previous_status=_TO_GOVERNANCE_STATUS.get(str(record.get("approval_state", "PENDING_REVIEW")), "PENDING_REVIEW"),
        new_status=_TO_GOVERNANCE_STATUS.get(decision, "PENDING_REVIEW"),
    )
    updated = dict(record)
    updated["approval_state"] = decision
    updated["governance_status"] = _TO_GOVERNANCE_STATUS.get(decision, "PENDING_REVIEW")
    updated["review_history"] = list(record.get("review_history", [])) + [entry.model_dump()]
    updated["audit_events"] = list(record.get("audit_events", [])) + [event.model_dump()]
    return updated
