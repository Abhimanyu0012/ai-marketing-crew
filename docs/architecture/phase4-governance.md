# Phase 4 Architecture — Governance, Quality Gates & Human Approval

## Purpose
Extends AI Marketing Crew's evaluation system non-breakingly (`src/marketing_crew/governance.py`) with configurable quality policies, deterministic quality gates, an enforced human approval lifecycle, auditable events, and output version tracking.

## Policy Configuration (`GovernancePolicy`)
Operational defaults (explicitly configurable policies, **not** scientifically established constants):
- `min_quality_score`: `70.0`
- `min_factual_completeness`: `80.0`
- `max_unresolved_critical_claims`: `0`
- `max_unresolved_placeholders`: `0`
- `require_evidence_traceability`: `True`
- `require_human_approval`: `True`
- `allow_illustrative_approval`: `False`
- `max_source_age_days`: `90`

A high content-quality score can **never** override a failed mandatory factual or evidence gate.

## Approval Lifecycle (`ALLOWED_TRANSITIONS`)
- `DRAFT` → `PENDING_REVIEW`
- `PENDING_REVIEW` → `APPROVED` | `REJECTED` | `REVISION_REQUIRED`
- `REVISION_REQUIRED` → `PENDING_REVIEW` | `REJECTED`
- `REJECTED` → `PENDING_REVIEW` | `REVISION_REQUIRED`
- `APPROVED` → `REVISION_REQUIRED` | `REJECTED`

Invalid jumps (e.g., `DRAFT → APPROVED` or `REJECTED → APPROVED`) raise `ValueError`. Rejections and revision requests require a non-empty reviewer reason.

## Audit & Version History
- `AuditEvent` tracks `event_id`, `project_id`, `run_id`, `output_id`, `version`, `event_type`, `actor`, `timestamp`, `reason`, `previous_status`, and `new_status`.
- Supports deterministic injected `id_factory` and `clock` for tests.
- `bump_output_version()` increments `version`, resets state to `DRAFT`, and logs a `version_bumped` event.

## Limitations
- In-memory/dict-backed audit events (no database persistence yet — scheduled for Phase 7).
- No real social publishing or external approval notifications.
