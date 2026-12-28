"""Dedicated Phase 3 tests for Intelligence-Powered Marketing Strategist."""

from __future__ import annotations

import unittest
from pathlib import Path

from marketing_crew.brief import load_brief
from marketing_crew.intelligence import MarketIntelligenceEngine, load_research_fixture
from marketing_crew.providers.research_provider import MockResearchProvider
from marketing_crew.runner import run_workflow
from marketing_crew.schemas import EvidenceRecord
from marketing_crew.strategist import (
    ALL_STRATEGY_SECTIONS,
    REQUIRED_INTELLIGENCE_STRATEGY_SECTIONS,
    build_intelligence_strategy,
    classify_confidence,
    run_intelligence_workflow,
)

REPO_ROOT = Path(__file__).resolve().parents[1]


class Phase3StrategistTests(unittest.TestCase):
    def setUp(self) -> None:
        self.nyra_brief = load_brief(REPO_ROOT / "briefs" / "nyra_skincare.json")
        self.nyra_fixture = load_research_fixture(REPO_ROOT / "examples" / "nyra_skincare_research_fixture.json")
        self.motogear_brief = load_brief(REPO_ROOT / "briefs" / "motogear.json")

    def test_valid_research_to_strategy_flow_and_all_sections(self) -> None:
        res = run_intelligence_workflow(
            self.nyra_brief,
            documents=self.nyra_fixture["documents"],
            competitors=self.nyra_fixture["competitors"],
            audience_notes=self.nyra_fixture["audience_notes"],
            trends=self.nyra_fixture["trends"],
        )
        strat = res["strategy"]
        self.assertTrue(strat["required_sections_present"])
        for sec in ALL_STRATEGY_SECTIONS:
            self.assertIn(sec, strat["strategy_md"])
        self.assertTrue(strat["is_illustrative"])
        self.assertIn("Illustrative Strategy Notice", strat["strategy_md"])

    def test_evidence_id_traceability_and_no_invented_ids(self) -> None:
        report = MarketIntelligenceEngine().run(
            self.nyra_brief,
            documents=self.nyra_fixture["documents"],
            competitors=self.nyra_fixture["competitors"],
            audience_notes=self.nyra_fixture["audience_notes"],
            trends=self.nyra_fixture["trends"],
        )
        strat = build_intelligence_strategy(self.nyra_brief, report)
        valid_ids = {e.claim_id for e in report.evidence_registry}
        self.assertTrue(set(strat["evidence_ids_cited"]).issubset(valid_ids))
        self.assertIn("ev_nyra_01", strat["evidence_ids_cited"])
        self.assertIn("ev_nyra_03", strat["evidence_ids_cited"])

    def test_unsupported_recommendations_and_missing_competitor_evidence_flagged(self) -> None:
        report = MarketIntelligenceEngine().run(
            self.nyra_brief,
            documents=self.nyra_fixture["documents"],
            competitors=self.nyra_fixture["competitors"],
        )
        strat = build_intelligence_strategy(self.nyra_brief, report)
        self.assertTrue(len(strat["unsupported_recommendations"]) > 0)
        self.assertTrue(any("GlowLeaf Naturals" in r for r in strat["unsupported_recommendations"]))

    def test_confidence_logic_respects_classification_and_conflicts(self) -> None:
        ev_fact1 = EvidenceRecord(claim_id="f1", claim_text="Fact 1", source_ref="s1", source_title="S1", classification="observed_fact")
        ev_fact2 = EvidenceRecord(claim_id="f2", claim_text="Fact 2", source_ref="s2", source_title="S2", classification="observed_fact")
        ev_est = EvidenceRecord(claim_id="e1", claim_text="Est 1", source_ref="s3", source_title="S3", classification="estimate")
        ev_hyp = EvidenceRecord(claim_id="h1", claim_text="Hyp 1", source_ref="s4", source_title="S4", classification="hypothesis")
        idx = {e.claim_id: e for e in (ev_fact1, ev_fact2, ev_est, ev_hyp)}

        self.assertEqual(classify_confidence([], idx), "unverified")
        self.assertEqual(classify_confidence(["nonexistent"], idx), "unverified")
        self.assertEqual(classify_confidence(["h1"], idx), "low")
        self.assertEqual(classify_confidence(["e1"], idx), "medium")
        self.assertEqual(classify_confidence(["f1"], idx), "medium")
        self.assertEqual(classify_confidence(["f1", "f2"], idx), "high")
        self.assertEqual(classify_confidence(["f1", "f2"], idx, has_conflict=True), "low")

    def test_conflicting_evidence_propagated_into_risks(self) -> None:
        a = EvidenceRecord(claim_id="c1", claim_text="Demand for minimalist skincare serums is growing in India.", source_ref="s1", source_title="S1", classification="observed_fact")
        b = EvidenceRecord(claim_id="c2", claim_text="Demand for minimalist skincare serums is declining in India.", source_ref="s2", source_title="S2", classification="observed_fact")
        report = MarketIntelligenceEngine(provider=MockResearchProvider([a, b])).run(self.nyra_brief)
        strat = build_intelligence_strategy(self.nyra_brief, report)
        self.assertTrue(len(report.conflicting_evidence) >= 1)
        self.assertIn("Conflict:", strat["strategy_md"])

    def test_empty_and_partial_reports_handled_honestly(self) -> None:
        empty_report = MarketIntelligenceEngine().run(self.motogear_brief)
        strat = build_intelligence_strategy(self.motogear_brief, empty_report)
        self.assertTrue(strat["required_sections_present"])
        self.assertEqual(strat["evidence_ids_cited"], [])
        self.assertEqual(strat["evidence_completeness_status"], "EMPTY_PARTIAL")
        self.assertTrue(len(strat["unsupported_recommendations"]) > 0)

    def test_human_approval_gate_enforced_when_requested(self) -> None:
        report = MarketIntelligenceEngine().run(self.nyra_brief, documents=self.nyra_fixture["documents"])
        with self.assertRaises(ValueError):
            build_intelligence_strategy(self.nyra_brief, report, require_approved_research=True)
        report.approved_by_human = True
        strat = build_intelligence_strategy(self.nyra_brief, report, require_approved_research=True)
        self.assertTrue(strat["required_sections_present"])

    def test_audience_prioritization_prefers_better_evidenced_segment(self) -> None:
        ev = EvidenceRecord(claim_id="ev_seg", claim_text="Segment A interviews.", source_ref="d1", source_title="D1", classification="observed_fact")
        report = MarketIntelligenceEngine(provider=MockResearchProvider([ev])).run(
            self.motogear_brief,
            audience_notes=[
                {"segment_name": "Unlinked Riders", "persona_summary": "Low evidence", "pain_points": ["Cost"], "evidence_ids": []},
                {"segment_name": "Commuters", "persona_summary": "High evidence", "pain_points": ["Clutter"], "evidence_ids": ["ev_seg"]},
            ],
        )
        strat = build_intelligence_strategy(self.motogear_brief, report)
        aud_decisions = [d for d in strat["decisions"] if d["area"] == "audience_prioritization"]
        self.assertIn("Commuters", aud_decisions[0]["recommendation"])
        self.assertEqual(aud_decisions[0]["confidence"], "medium")

    def test_original_motogear_workflow_remains_backward_compatible(self) -> None:
        strategy_md = (REPO_ROOT / "examples" / "motogear_strategy.md").read_text(encoding="utf-8")
        calendar_md = (REPO_ROOT / "content_calendar.md").read_text(encoding="utf-8")
        result = run_workflow(
            REPO_ROOT / "briefs" / "motogear.json",
            strategy_runner=lambda _: strategy_md,
            calendar_runner=lambda _, __: calendar_md,
        )
        self.assertEqual(result["evaluation"]["status"], "DRAFT_REQUIRES_VERIFICATION")
        self.assertFalse(result["evaluation"]["ready_to_publish"])
        for sec in REQUIRED_INTELLIGENCE_STRATEGY_SECTIONS:
            self.assertIn(sec, build_intelligence_strategy(self.motogear_brief, MarketIntelligenceEngine().run(self.motogear_brief))["strategy_md"])


if __name__ == "__main__":
    unittest.main()
