"""Tests for configurable brand brief loading and validation."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from marketing_crew.brief import BriefValidationError, load_brief, to_crew_inputs, validate_brief


class BriefTests(unittest.TestCase):
    def test_load_motogear_brief_succeeds(self) -> None:
        brief_path = Path(__file__).resolve().parents[1] / "briefs" / "motogear.json"
        brief = load_brief(brief_path)
        self.assertEqual(brief["brand_name"], "MotoGear")
        self.assertEqual(brief["platforms"], ["Instagram"])
        self.assertIn("verified_info", brief)

        inputs = to_crew_inputs(brief)
        self.assertEqual(inputs["brand_name"], "MotoGear")
        self.assertIn("VERIFY", inputs["verified_facts"])

    def test_missing_required_fields_raises(self) -> None:
        with self.assertRaises(BriefValidationError) as ctx:
            validate_brief({"brand_name": "TestBrand"})
        self.assertIn("Missing required field", str(ctx.exception))

    def test_invalid_types_rejected(self) -> None:
        bad = {
            "brand_name": "TestBrand",
            "brand_description": "Desc",
            "product_category": "Cat",
            "target_audience": "Audience",
            "marketing_objective": "Objective",
            "brand_voice": "Direct",
            "content_pillars": "not-a-list",
            "platforms": [],
            "campaign_duration": "7 days",
        }
        with self.assertRaises(BriefValidationError) as ctx:
            validate_brief(bad)
        msg = str(ctx.exception)
        self.assertIn("content_pillars", msg)
        self.assertIn("platforms", msg)

    def test_apply_defaults_fills_missing_fields_safely(self) -> None:
        brief = validate_brief({"brand_name": "CustomRide"}, apply_defaults=True)
        self.assertEqual(brief["brand_name"], "CustomRide")
        self.assertTrue(len(brief["content_pillars"]) >= 1)
        self.assertEqual(brief["verified_info"]["pricing"], [])

    def test_invalid_json_file_raises(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bad_file = Path(tmp) / "bad.json"
            bad_file.write_text("{not valid json", encoding="utf-8")
            with self.assertRaises(BriefValidationError):
                load_brief(bad_file)


if __name__ == "__main__":
    unittest.main()
