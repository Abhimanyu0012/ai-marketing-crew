"""Dedicated Phase 6 tests for Multi-Channel Campaign and Content Studio."""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from marketing_crew.analytics import parse_analytics_csv
from marketing_crew.brief import load_brief
from marketing_crew.governance import evaluate_with_governance
from marketing_crew.intelligence import MarketIntelligenceEngine, load_research_fixture
from marketing_crew.strategist import build_intelligence_strategy
from marketing_crew.studio import (
    CHANNEL_SPECS,
    SUPPORTED_CHANNELS,
    build_ab_test_plan,
    build_budget_scenarios,
    build_campaign_brief,
    build_campaign_package,
    export_campaign_package_json,
    format_campaign_package_markdown,
    generate_channel_asset,
)

REPO_ROOT = Path(__file__).resolve().parents[1]


class Phase6StudioTests(unittest.TestCase):
    def setUp(self) -> None:
        self.brief = load_brief(REPO_ROOT / "briefs" / "motogear.json")
        self.strategy = (REPO_ROOT / "examples" / "motogear_strategy.md").read_text(encoding="utf-8")
        self.calendar = (REPO_ROOT / "content_calendar.md").read_text(encoding="utf-8")

    def test_all_supported_channels_have_specs_and_assets(self) -> None:
        self.assertEqual(set(CHANNEL_SPECS.keys()), set(SUPPORTED_CHANNELS))
        for ch in SUPPORTED_CHANNELS:
            asset = generate_channel_asset(self.brief, ch)
            self.assertEqual(asset.channel, ch)
            self.assertTrue(len(asset.hooks) >= 2)
            self.assertTrue(len(asset.caption_variants) >= 2)
            self.assertTrue(len(asset.cta_variants) >= 2)
            self.assertEqual(asset.status, "draft_requires_human_review")

    def test_unsupported_channel_raises(self) -> None:
        with self.assertRaises(ValueError):
            build_campaign_package(
                self.brief,
                strategy_md=self.strategy,
                instagram_calendar_md=self.calendar,
                channels=["tiktok_live_api"],
            )

    def test_budget_scenarios_are_marked_simulated_and_validate_inputs(self) -> None:
        budget = build_budget_scenarios(12000.0, ["instagram", "linkedin", "email"])
        self.assertTrue(budget["is_simulation"])
        self.assertEqual(budget["even_split"]["instagram"], 4000.0)
        self.assertEqual(budget["scenarios"]["conservative_test"], 6000.0)
        with self.assertRaises(ValueError):
            build_budget_scenarios(0.0, ["instagram"])
        with self.assertRaises(ValueError):
            build_budget_scenarios(5000.0, [])

    def test_ab_test_plan_and_campaign_brief_structure(self) -> None:
        ab = build_ab_test_plan(brand_name="MotoGear", hypothesis="Problem hooks win.")
        self.assertEqual(ab["status"], "planned_not_run")
        self.assertIn("guardrail_metrics", ab)

        cb = build_campaign_brief(self.brief, channels=["instagram", "email"])
        self.assertFalse(cb["ready_to_publish"])
        self.assertEqual(len(cb["creative_requirements"]), 2)

    def test_campaign_package_preserves_instagram_calendar_and_renders_md(self) -> None:
        pkg = build_campaign_package(
            self.brief,
            strategy_md=self.strategy,
            instagram_calendar_md=self.calendar,
            channels=["instagram", "facebook", "linkedin", "ad_copy", "landing_page"],
            total_budget_inr=15000.0,
        )
        self.assertFalse(pkg["ready_to_publish"])
        self.assertEqual(pkg["instagram_calendar_md"], self.calendar)
        self.assertTrue(pkg["package_id"].startswith("camp_"))
        md = format_campaign_package_markdown(pkg)
        self.assertIn("## Budget Allocation (Simulated)", md)
        self.assertIn("## A/B Test Plan", md)

    def test_cross_phase_integration_with_phases_2_to_5_and_json_export(self) -> None:
        nyra = load_brief(REPO_ROOT / "briefs" / "nyra_skincare.json")
        fx = load_research_fixture(REPO_ROOT / "examples" / "nyra_skincare_research_fixture.json")
        research = MarketIntelligenceEngine().run(
            nyra,
            documents=fx["documents"],
            competitors=fx["competitors"],
            audience_notes=fx["audience_notes"],
            trends=fx["trends"],
        )
        strat = build_intelligence_strategy(nyra, research)
        gov = evaluate_with_governance(nyra, strat["strategy_md"], self.calendar, research=research)
        analytics = parse_analytics_csv(
            "Date,Campaign,Impressions,Clicks,Spend,Conversions,Revenue\n2026-12-01,Test,1000,5,500,0,0"
        )
        pkg = build_campaign_package(
            nyra,
            strategy_md=strat["strategy_md"],
            instagram_calendar_md=self.calendar,
            research=research,
            strategy=strat,
            governance_record=gov,
            analytics_recommendations=analytics["structured_recommendations"],
        )
        self.assertTrue(pkg["brand_voice_applied"])
        self.assertTrue(pkg["is_illustrative"])
        self.assertFalse(pkg["ready_to_publish"])
        self.assertIn("ev_nyra_01", pkg["evidence_ids_cited"])
        self.assertTrue(len(pkg["optimization_inputs"]) >= 1)

        parsed_json = json.loads(export_campaign_package_json(pkg))
        self.assertEqual(parsed_json["package_id"], pkg["package_id"])


if __name__ == "__main__":
    unittest.main()
