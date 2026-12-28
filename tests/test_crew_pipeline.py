"""Tests for two-agent strategy-to-content handoff with mocked LLM responses."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from marketing_crew.runner import run_workflow

REPO_ROOT = Path(__file__).resolve().parents[1]


class CrewPipelineTests(unittest.TestCase):
    def test_strategy_output_is_passed_as_context_to_content_creator(self) -> None:
        brief_path = REPO_ROOT / "briefs" / "motogear.json"
        strategy_text = (REPO_ROOT / "examples" / "motogear_strategy.md").read_text(encoding="utf-8")
        calendar_text = (REPO_ROOT / "content_calendar.md").read_text(encoding="utf-8")

        mock_strategist = MagicMock(return_value=strategy_text)
        mock_creator = MagicMock(return_value=calendar_text)

        with tempfile.TemporaryDirectory() as tmp:
            result = run_workflow(
                brief_path,
                strategy_runner=mock_strategist,
                calendar_runner=mock_creator,
                output_dir=tmp,
            )

            mock_strategist.assert_called_once()
            mock_creator.assert_called_once()
            passed_inputs, passed_strategy = mock_creator.call_args[0]
            self.assertEqual(passed_inputs["brand_name"], "MotoGear")
            self.assertEqual(passed_strategy, strategy_text)

            self.assertEqual(result["evaluation"]["status"], "DRAFT_REQUIRES_VERIFICATION")
            self.assertFalse(result["evaluation"]["ready_to_publish"])
            self.assertTrue((Path(tmp) / "evaluation_report.md").exists())
            self.assertTrue((Path(tmp) / "execution.log").exists())


if __name__ == "__main__":
    unittest.main()
