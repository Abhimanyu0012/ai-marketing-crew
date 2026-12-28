"""Tests for calendar structure, factual-claim detection, repetition, and 8-dimension evaluation."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from marketing_crew.brief import load_brief
from marketing_crew.evaluator import EVALUATION_DIMENSIONS, evaluate_outputs, format_evaluation_markdown
from marketing_crew.validator import validate_calendar, validate_strategy

REPO_ROOT = Path(__file__).resolve().parents[1]


class ValidatorAndEvaluatorTests(unittest.TestCase):
    def setUp(self) -> None:
        self.brief = load_brief(REPO_ROOT / "briefs" / "motogear.json")
        self.strategy = (REPO_ROOT / "examples" / "motogear_strategy.md").read_text(encoding="utf-8")
        self.calendar = (REPO_ROOT / "content_calendar.md").read_text(encoding="utf-8")

    def test_clean_motogear_calendar_passes_structure_and_has_placeholders(self) -> None:
        strat_res = validate_strategy(self.strategy)
        self.assertTrue(strat_res["valid"], strat_res)

        cal_res = validate_calendar(self.calendar, self.brief)
        self.assertTrue(cal_res["valid_structure"], cal_res["missing_fields"])
        self.assertEqual(cal_res["row_count"], 7)
        self.assertTrue(cal_res["has_disclaimer"])
        self.assertEqual(cal_res["flagged_claims"], [])
        self.assertEqual(cal_res["duplicate_flags"], [])
        self.assertGreater(cal_res["placeholder_count"], 0)

    def test_missing_calendar_fields_and_wrong_day_count_flagged(self) -> None:
        incomplete_md = """
> Fictional illustrative draft.

| Day / Platform | Funnel Stage | Content Format | Creative Concept & Hook | Full Caption | CTA | Hashtags | Visual Direction | KPI to Monitor |
|---|---|---|---|---|---|---|---|---|
| Day 1 · Instagram | Awareness | Reel | Hook A | Caption A | | #MotoGear | Visual A | Reach |
"""
        res = validate_calendar(incomplete_md, self.brief)
        self.assertFalse(res["valid_structure"])
        self.assertTrue(any("Expected 7 calendar rows" in msg for msg in res["missing_fields"]))
        self.assertTrue(any("missing required field 'cta'" in msg for msg in res["missing_fields"]))

    def test_unsupported_claims_detected_when_pricing_and_promos_unverified(self) -> None:
        bad_md = """
> Fictional illustrative draft.

| Day / Platform | Funnel Stage | Content Format | Creative Concept & Hook | Full Caption | CTA | Hashtags | Visual Direction | KPI to Monitor |
|---|---|---|---|---|---|---|---|---|
| Day 1 · Instagram | Awareness | Reel | Hook 1 | Grab LED kit for ₹1,299 with use code MG10 for 20% off! Only 100 kits left, sale ends Oct 15. | Swipe Up | #MotoGear | Visual | Reach |
| Day 2 · Instagram | Consideration | Carousel | Hook 2 | @RiderRohan unboxes anti-theft wheel lock. | Comment | #MotoGear | Visual | Saves |
| Day 3 · Instagram | Conversion | Static | Hook 3 | Valid 24 hrs only! | DM | #MotoGear | Visual | Clicks |
| Day 4 · Instagram | Community | Static | Hook 4 | Distinct post four about rides. | Comment | #MotoGear | Visual | Comments |
| Day 5 · Instagram | Consideration | Reel | Hook 5 | Distinct post five about monsoon. | Save | #MotoGear | Visual | Saves |
| Day 6 · Instagram | Conversion | Carousel | Hook 6 | Distinct post six about kits. | Bio link | #MotoGear | Visual | CTR |
| Day 7 · Instagram | Community | Static | Hook 7 | Distinct post seven about polls. | Comment | #MotoGear | Visual | Replies |
"""
        res = validate_calendar(bad_md, self.brief)
        claim_types = {item["type"] for item in res["flagged_claims"]}
        self.assertIn("unverified_price", claim_types)
        self.assertIn("unverified_discount", claim_types)
        self.assertIn("unverified_scarcity", claim_types)
        self.assertIn("unverified_deadline", claim_types)
        self.assertIn("unverified_endorsement", claim_types)
        self.assertIn("unverified_guarantee", claim_types)
        self.assertIn("unrealistic_cta", claim_types)

    def test_duplicate_hooks_and_repetitive_captions_flagged(self) -> None:
        dup_md = """
> Fictional illustrative draft.

| Day / Platform | Funnel Stage | Content Format | Creative Concept & Hook | Full Caption | CTA | Hashtags | Visual Direction | KPI to Monitor |
|---|---|---|---|---|---|---|---|---|
| Day 1 · Instagram | Awareness | Reel | Same Hook | Pack your commute organizer bag with waterproof gear for daily traffic rides. | Comment | #MotoGear | V1 | Reach |
| Day 2 · Instagram | Consideration | Carousel | Same Hook | Pack your commute organizer bag with waterproof gear for daily traffic rides. | Save | #MotoGear | V2 | Saves |
| Day 3 · Instagram | Conversion | Reel | Hook 3 | Unique caption three about visor cloth care. | Bio link | #MotoGear | V3 | Clicks |
| Day 4 · Instagram | Community | Static | Hook 4 | Unique caption four about flat lay setup. | Comment | #MotoGear | V4 | Comments |
| Day 5 · Instagram | Consideration | Reel | Hook 5 | Unique caption five about handlebar clamp. | DM | #MotoGear | V5 | DMs |
| Day 6 · Instagram | Conversion | Carousel | Hook 6 | Unique caption six about starter bundle. | Bio link | #MotoGear | V6 | CTR |
| Day 7 · Instagram | Community | Static | Hook 7 | Unique caption seven about DIY poll. | Comment | #MotoGear | V7 | Replies |
"""
        res = validate_calendar(dup_md, self.brief)
        self.assertTrue(any("duplicates hook/concept" in msg for msg in res["duplicate_flags"]))
        self.assertTrue(any("overly repetitive" in msg for msg in res["duplicate_flags"]))

    def test_evaluation_report_distinguishes_content_quality_from_factual_verification(self) -> None:
        report = evaluate_outputs(self.brief, self.strategy, self.calendar)
        self.assertEqual(set(report["dimensions"].keys()), set(EVALUATION_DIMENSIONS))
        self.assertTrue(report["needs_human_approval"])
        self.assertFalse(report["ready_to_publish"])
        self.assertFalse(report["critical_failure"])
        self.assertEqual(report["status"], "DRAFT_REQUIRES_VERIFICATION")
        self.assertGreaterEqual(report["content_quality_score"], 85.0)
        self.assertGreater(report["unresolved_placeholders"], 0)
        self.assertLess(report["factual_completeness_score"], 100)
        self.assertTrue(any("NOT ready for publication" in w for w in report["warnings"]))

        md = format_evaluation_markdown(report)
        self.assertIn("Evaluation Report — MotoGear", md)
        self.assertIn("Content Quality Score", md)
        self.assertIn("Factual Completeness Score", md)
        self.assertIn("NOT READY FOR PUBLICATION", md)

    def test_fabricated_claims_trigger_critical_failure_and_warnings(self) -> None:
        bad_md = """
> Fictional illustrative draft.

| Day / Platform | Funnel Stage | Content Format | Creative Concept & Hook | Full Caption | CTA | Hashtags | Visual Direction | KPI to Monitor |
|---|---|---|---|---|---|---|---|---|
| Day 1 · Instagram | Conversion | Reel | Hook 1 | Grab LED kit for ₹1,299 use code MG10 for 20% off! Only 100 kits left! Meet Priya, she says stays safer. | Comment | #MotoGear | Clip | Reach |
| Day 2 · Instagram | Awareness | Carousel | Hook 2 | Distinct post two about mounts. | Save | #MotoGear | V2 | Saves |
| Day 3 · Instagram | Consideration | Reel | Hook 3 | Distinct post three about visors. | Bio link | #MotoGear | V3 | Clicks |
| Day 4 · Instagram | Community | Static | Hook 4 | Distinct post four about rides. | Comment | #MotoGear | V4 | Comments |
| Day 5 · Instagram | Consideration | Reel | Hook 5 | Distinct post five about monsoon. | DM | #MotoGear | V5 | DMs |
| Day 6 · Instagram | Conversion | Carousel | Hook 6 | Distinct post six about kits. | Bio link | #MotoGear | V6 | CTR |
| Day 7 · Instagram | Community | Static | Hook 7 | Distinct post seven about polls. | Comment | #MotoGear | V7 | Replies |
"""
        report = evaluate_outputs(self.brief, self.strategy, bad_md)
        self.assertTrue(report["critical_failure"])
        self.assertFalse(report["ready_to_publish"])
        self.assertTrue(report["needs_human_approval"])
        self.assertEqual(report["status"], "CRITICAL_FAILURE_UNVERIFIED_CLAIMS")
        self.assertTrue(any(w.startswith("[CRITICAL]") for w in report["warnings"]))


if __name__ == "__main__":
    unittest.main()
