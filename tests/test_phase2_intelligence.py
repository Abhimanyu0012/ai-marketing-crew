"""Dedicated Phase 2 tests for Market Intelligence Engine hardening."""

from __future__ import annotations

import unittest
from pathlib import Path

from marketing_crew.brief import load_brief
from marketing_crew.intelligence import (
    MarketIntelligenceEngine,
    assess_evidence_completeness,
    deduplicate_evidence,
    detect_conflicting_evidence,
    format_research_markdown,
    load_research_fixture,
)
from marketing_crew.providers.base import ResearchProvider
from marketing_crew.providers.research_provider import MockResearchProvider
from marketing_crew.schemas import EvidenceRecord

REPO_ROOT = Path(__file__).resolve().parents[1]


class Phase2IntelligenceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.brief = load_brief(REPO_ROOT / "briefs" / "nyra_skincare.json")
        self.fixture = load_research_fixture(REPO_ROOT / "examples" / "nyra_skincare_research_fixture.json")

    def test_01_evidence_ingestion(self) -> None:
        report = MarketIntelligenceEngine().run(self.brief, documents=self.fixture["documents"])
        self.assertEqual(len(report.evidence_registry), 3)
        self.assertFalse(report.is_partial)

    def test_02_evidence_deduplication(self) -> None:
        r1 = EvidenceRecord(claim_id="ev_a", claim_text="Humidity affects barrier care.", source_ref="doc1", source_title="D1")
        r2 = EvidenceRecord(claim_id="ev_b", claim_text="Humidity  affects barrier care.", source_ref="DOC1", source_title="D1")
        self.assertEqual(len(deduplicate_evidence([r1, r2])), 1)

    def test_03_duplicate_evidence_ids_flagged(self) -> None:
        r1 = EvidenceRecord(claim_id="ev_dup", claim_text="Claim one about skincare.", source_ref="s1", source_title="S1")
        r2 = EvidenceRecord(claim_id="ev_dup", claim_text="Claim two about moisturizers.", source_ref="s2", source_title="S2")
        report = MarketIntelligenceEngine(provider=MockResearchProvider([r1, r2])).run(self.brief)
        self.assertEqual(len(report.evidence_registry), 1)
        self.assertTrue(any("Duplicate evidence claim_id" in msg for msg in report.unsupported_claims))

    def test_04_invalid_evidence_references_reported_not_discarded(self) -> None:
        report = MarketIntelligenceEngine().run(
            self.brief,
            documents=self.fixture["documents"],
            trends=[{"topic": "Fake Ref Trend", "evidence_ids": ["ev_missing_999"]}],
        )
        self.assertTrue(any("ev_missing_999" in msg for msg in report.unsupported_claims))

    def test_05_competitor_evidence_coverage(self) -> None:
        report = MarketIntelligenceEngine().run(
            self.brief,
            documents=self.fixture["documents"],
            competitors=self.fixture["competitors"],
        )
        self.assertTrue(any("GlowLeaf Naturals" in msg for msg in report.unsupported_claims))

    def test_06_audience_pain_point_evidence_coverage(self) -> None:
        report = MarketIntelligenceEngine().run(
            self.brief,
            documents=self.fixture["documents"],
            audience_notes=[{"segment_name": "Unlinked Seg", "persona_summary": "S", "pain_points": ["Sticky feel"], "evidence_ids": []}],
        )
        self.assertTrue(any("pain points" in msg and "Unlinked Seg" in msg for msg in report.unsupported_claims))

    def test_07_trend_evidence_coverage(self) -> None:
        report = MarketIntelligenceEngine().run(
            self.brief,
            documents=self.fixture["documents"],
            trends=[{"topic": "Unlinked Trend", "evidence_ids": []}],
        )
        self.assertTrue(any("Unlinked Trend" in msg for msg in report.unsupported_claims))

    def test_08_numeric_conflict_detection(self) -> None:
        a = EvidenceRecord(claim_id="ev_n1", claim_text="Survey in India found 15% of skincare buyers prefer fragrance-free serums.", source_ref="s1", source_title="S1")
        b = EvidenceRecord(claim_id="ev_n2", claim_text="Survey in India found 40% of skincare buyers prefer fragrance-free serums.", source_ref="s2", source_title="S2")
        conflicts = detect_conflicting_evidence([a, b])
        self.assertEqual(len(conflicts), 1)
        self.assertIn("numeric_mismatch", conflicts[0])
        self.assertIn("ev_n1", conflicts[0])
        self.assertIn("ev_n2", conflicts[0])

    def test_09_negation_conflict_detection(self) -> None:
        a = EvidenceRecord(claim_id="ev_p1", claim_text="Demand for minimalist skincare routines is growing in metro cities.", source_ref="s1", source_title="S1")
        b = EvidenceRecord(claim_id="ev_p2", claim_text="Demand for minimalist skincare routines is declining in metro cities.", source_ref="s2", source_title="S2")
        conflicts = detect_conflicting_evidence([a, b])
        self.assertEqual(len(conflicts), 1)
        self.assertIn("negation_polarity", conflicts[0])

    def test_10_false_positive_conflict_prevention_different_context(self) -> None:
        yr_a = EvidenceRecord(claim_id="ev_y1", claim_text="Skincare serums grew 15% in 2024 in India.", source_ref="s1", source_title="S1")
        yr_b = EvidenceRecord(claim_id="ev_y2", claim_text="Skincare serums grew 40% in 2026 in India.", source_ref="s2", source_title="S2")
        geo_a = EvidenceRecord(claim_id="ev_g1", claim_text="Skincare serums demand is growing in India.", source_ref="s3", source_title="S3")
        geo_b = EvidenceRecord(claim_id="ev_g2", claim_text="Skincare serums demand is declining in USA.", source_ref="s4", source_title="S4")
        pop_a = EvidenceRecord(claim_id="ev_pop1", claim_text="Among college students, 15% prefer skincare serums.", source_ref="s5", source_title="S5")
        pop_b = EvidenceRecord(claim_id="ev_pop2", claim_text="Among retired seniors, 40% prefer skincare serums.", source_ref="s6", source_title="S6")
        same_pct_a = EvidenceRecord(claim_id="ev_sp1", claim_text="Survey in India found 15% prefer fragrance-free serums.", source_ref="s7", source_title="S7")
        same_pct_b = EvidenceRecord(claim_id="ev_sp2", claim_text="Survey in India found 15% prefer fragrance-free serums.", source_ref="s8", source_title="S8")
        diff_metric_a = EvidenceRecord(claim_id="ev_dm1", claim_text="Skincare campaign achieved 15% click rate on Instagram.", source_ref="s9", source_title="S9")
        diff_metric_b = EvidenceRecord(claim_id="ev_dm2", claim_text="Skincare campaign achieved 15% return rate on Instagram.", source_ref="s10", source_title="S10")
        self.assertEqual(detect_conflicting_evidence([yr_a, yr_b]), [])
        self.assertEqual(detect_conflicting_evidence([geo_a, geo_b]), [])
        self.assertEqual(detect_conflicting_evidence([pop_a, pop_b]), [])
        self.assertEqual(detect_conflicting_evidence([same_pct_a, same_pct_b]), [])
        self.assertEqual(detect_conflicting_evidence([diff_metric_a, diff_metric_b]), [])

    def test_16_execution_completion_distinct_from_evidence_completeness(self) -> None:
        report = MarketIntelligenceEngine().run(
            self.brief,
            documents=self.fixture["documents"],
            competitors=self.fixture["competitors"],
            audience_notes=self.fixture["audience_notes"],
            trends=self.fixture["trends"],
        )
        self.assertFalse(report.is_partial)
        self.assertEqual(assess_evidence_completeness(report), "INCOMPLETE_UNSUPPORTED_CLAIMS")
        self.assertIn("INCOMPLETE_UNSUPPORTED_CLAIMS", format_research_markdown(report))

    def test_11_complete_markdown_formatting_includes_all_sections(self) -> None:
        report = MarketIntelligenceEngine().run(
            self.brief,
            documents=self.fixture["documents"],
            competitors=self.fixture["competitors"],
            audience_notes=self.fixture["audience_notes"],
            trends=self.fixture["trends"],
        )
        md = format_research_markdown(report)
        for heading in (
            "## Overview",
            "## Competitor Matrix",
            "## Audience Segments",
            "## Pain Points",
            "## Trends",
            "## Opportunities",
            "## Risks",
            "## Evidence Registry",
            "## Conflicts",
            "## Unsupported Claims",
            "## Source Limitations",
        ):
            self.assertIn(heading, md)
        self.assertIn("ev_nyra_01", md)
        self.assertIn("GlowLeaf Naturals", md)

    def test_12_empty_research_input_handling(self) -> None:
        report = MarketIntelligenceEngine().run(self.brief)
        md = format_research_markdown(report)
        self.assertTrue(report.is_partial)
        self.assertIn("## Competitor Matrix", md)
        self.assertIn("None supplied.", md)

    def test_13_synthetic_demo_fixture_generation(self) -> None:
        report = MarketIntelligenceEngine().run(
            self.brief,
            documents=self.fixture["documents"],
            competitors=self.fixture["competitors"],
            audience_notes=self.fixture["audience_notes"],
            trends=self.fixture["trends"],
        )
        self.assertEqual(len(report.competitor_matrix), 2)
        self.assertEqual(len(report.audience_segments), 1)
        self.assertEqual(len(report.trends), 1)
        self.assertTrue(len(report.pain_points) >= 1)

    def test_14_verified_vs_illustrative_classification(self) -> None:
        report = MarketIntelligenceEngine().run(self.brief, documents=self.fixture["documents"])
        classes = {e.classification for e in report.evidence_registry}
        self.assertIn("hypothesis", classes)
        self.assertIn("estimate", classes)
        self.assertIn("interpretation", classes)
        self.assertNotIn("observed_fact", classes)

    def test_15_partial_report_honesty_and_provider_contract(self) -> None:
        class ContractResearchProvider(ResearchProvider):
            def collect_evidence(self, *, brand_name, category, audience, documents=None, competitors=None):  # type: ignore[no-untyped-def]
                return [], ["External API credentials not configured."]

        report = MarketIntelligenceEngine(provider=ContractResearchProvider()).run(self.brief)
        self.assertTrue(report.is_partial)
        self.assertTrue(report.human_review_required)
        self.assertFalse(report.approved_by_human)
        self.assertIn("External API credentials not configured.", report.source_limitations)


if __name__ == "__main__":
    unittest.main()
