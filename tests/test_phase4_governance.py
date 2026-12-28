"""Dedicated Phase 4 tests for Governance, Quality Gates, Approval Lifecycle, and Audit History."""

from __future__ import annotations

import unittest
from pathlib import Path

from marketing_crew.brief import load_brief
from marketing_crew.governance import (
    GOVERNANCE_SCHEMA_VERSION,
    GovernancePolicy,
    bump_output_version,
    evaluate_with_governance,
    record_review_decision,
    transition_approval_status,
)
from marketing_crew.intelligence import MarketIntelligenceEngine, load_research_fixture
from marketing_crew.providers.research_provider import MockResearchProvider
from marketing_crew.schemas import EvidenceRecord

REPO_ROOT = Path(__file__).resolve().parents[1]


class Phase4GovernanceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.brief = load_brief(REPO_ROOT / "briefs" / "motogear.json")
        self.strategy = (REPO_ROOT / "examples" / "motogear_strategy.md").read_text(encoding="utf-8")
        self.calendar = (REPO_ROOT / "content_calendar.md").read_text(encoding="utf-8")
        self._counter = 0

    def _next_id(self, prefix: str) -> str:
        self._counter += 1
        return f"{prefix}_det_{self._counter}"

    def _clock(self) -> str:
        return "2026-12-28T00:00:00+00:00"

    def test_default_policy_blocks_approval_when_placeholders_remain(self) -> None:
        ev = EvidenceRecord(claim_id="ev1", claim_text="Fact", source_ref="doc1", source_title="Doc 1", classification="observed_fact")
        research = MarketIntelligenceEngine(provider=MockResearchProvider([ev])).run(self.brief)
        gov = evaluate_with_governance(self.brief, self.strategy, self.calendar, research=research)
        self.assertEqual(gov["schema_version"], GOVERNANCE_SCHEMA_VERSION)
        self.assertFalse(gov["approval_eligible"])
        self.assertEqual(gov["risk_level"], "high")
        self.assertTrue(any("placeholder" in r.lower() for r in gov["failed_gates"]))

    def test_configurable_thresholds_allow_eligible_when_relaxed(self) -> None:
        ev = EvidenceRecord(claim_id="ev1", claim_text="Fact", source_ref="doc1", source_title="Doc 1", classification="observed_fact")
        research = MarketIntelligenceEngine(provider=MockResearchProvider([ev])).run(self.brief)
        policy = GovernancePolicy(min_factual_completeness=20.0, max_unresolved_placeholders=20)
        gov = evaluate_with_governance(self.brief, self.strategy, self.calendar, research=research, policy=policy)
        self.assertTrue(gov["approval_eligible"])

    def test_high_quality_score_cannot_override_failed_factual_gate(self) -> None:
        bad_cal = self.calendar.replace("`[VERIFY PRICE]`", "₹1,299")
        ev = EvidenceRecord(claim_id="ev1", claim_text="Fact", source_ref="doc1", source_title="Doc 1", classification="observed_fact")
        research = MarketIntelligenceEngine(provider=MockResearchProvider([ev])).run(self.brief)
        gov = evaluate_with_governance(self.brief, self.strategy, bad_cal, research=research)
        self.assertEqual(gov["risk_level"], "critical")
        self.assertFalse(gov["approval_eligible"])

    def test_synthetic_research_blocked_from_approval_by_default(self) -> None:
        nyra = load_brief(REPO_ROOT / "briefs" / "nyra_skincare.json")
        fx = load_research_fixture(REPO_ROOT / "examples" / "nyra_skincare_research_fixture.json")
        research = MarketIntelligenceEngine().run(nyra, documents=fx["documents"], competitors=fx["competitors"])
        gov = evaluate_with_governance(nyra, self.strategy, self.calendar, research=research)
        self.assertFalse(gov["approval_eligible"])
        self.assertTrue(any("illustrative" in r.lower() for r in gov["failed_gates"]))

    def test_approval_lifecycle_transitions_and_guards(self) -> None:
        ev = EvidenceRecord(claim_id="ev1", claim_text="Fact", source_ref="doc1", source_title="Doc 1", classification="observed_fact")
        research = MarketIntelligenceEngine(provider=MockResearchProvider([ev])).run(self.brief)
        policy = GovernancePolicy(min_factual_completeness=20.0, max_unresolved_placeholders=20)
        gov = evaluate_with_governance(
            self.brief,
            self.strategy,
            self.calendar,
            research=research,
            policy=policy,
            approval_state="draft",
            id_factory=self._next_id,
            clock=self._clock,
        )
        # DRAFT -> APPROVED is illegal
        with self.assertRaises(ValueError):
            transition_approval_status(gov, actor="Abhimanyu", new_status="APPROVED")

        # DRAFT -> PENDING_REVIEW -> APPROVED works
        pending = transition_approval_status(gov, actor="Abhimanyu", new_status="PENDING_REVIEW", id_factory=self._next_id, clock=self._clock)
        approved = transition_approval_status(pending, actor="Abhimanyu", new_status="APPROVED", id_factory=self._next_id, clock=self._clock)
        self.assertEqual(approved["approval_state"], "APPROVED")

        # REJECTED requires reason, and REJECTED -> APPROVED is illegal
        with self.assertRaises(ValueError):
            transition_approval_status(approved, actor="Reviewer", new_status="REJECTED", reason="")

        rejected = transition_approval_status(approved, actor="Reviewer", new_status="REJECTED", reason="Needs updated price")
        with self.assertRaises(ValueError):
            transition_approval_status(rejected, actor="Reviewer", new_status="APPROVED")

    def test_audit_events_deterministic_ids_and_version_tracking(self) -> None:
        gov = evaluate_with_governance(
            self.brief,
            self.strategy,
            self.calendar,
            id_factory=self._next_id,
            clock=self._clock,
        )
        self.assertEqual(gov["evaluation_id"], "eval_det_3")
        self.assertEqual(gov["evaluated_at"], "2026-12-28T00:00:00+00:00")
        self.assertEqual(gov["audit_events"][0]["timestamp"], "2026-12-28T00:00:00+00:00")

        bumped = bump_output_version(gov, actor="Abhimanyu", reason="Revised copy", id_factory=self._next_id, clock=self._clock)
        self.assertEqual(bumped["version"], 2)
        self.assertEqual(bumped["approval_state"], "DRAFT")
        self.assertEqual(bumped["audit_events"][-1]["event_type"], "version_bumped")

    def test_backward_compatible_record_review_decision(self) -> None:
        gov = evaluate_with_governance(self.brief, self.strategy, self.calendar)
        with self.assertRaises(ValueError):
            record_review_decision(gov, reviewer="Abhimanyu", decision="rejected", reason="")
        with self.assertRaises(ValueError):
            record_review_decision(gov, reviewer="Abhimanyu", decision="needs_revision", reason="")
        updated = record_review_decision(gov, reviewer="Abhimanyu", decision="approved", reason="Reviewed")
        self.assertEqual(updated["approval_state"], "approved")
        self.assertEqual(len(updated["review_history"]), 1)
        self.assertEqual(updated["audit_events"][-1]["actor"], "Abhimanyu")


if __name__ == "__main__":
    unittest.main()
