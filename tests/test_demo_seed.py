"""Focused P1 tests for sample analytics CSV and idempotent local demo seeding."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from marketing_crew.analytics import parse_analytics_csv
from marketing_crew.demo_seed import DEMO_IDS, DEMO_WORKSPACE_ID, seed_demo_workspace
from marketing_crew.repository import LocalJsonRepository, RepositoryError

REPO_ROOT = Path(__file__).resolve().parents[1]


class DemoSeedTests(unittest.TestCase):
    def test_sample_analytics_csv_imports_cleanly(self) -> None:
        csv_path = REPO_ROOT / "examples" / "sample_campaign_analytics.csv"
        self.assertTrue(csv_path.exists())
        result = parse_analytics_csv(csv_path.read_text(encoding="utf-8"), source_name=csv_path.name)
        self.assertIsNone(result["error"])
        self.assertEqual(result["issues"], [])
        self.assertEqual(len(result["rows"]), 8)
        for row in result["rows"]:
            self.assertIn("[SAMPLE]", row["campaign"])
            self.assertEqual(row["currency"], "INR")
            self.assertIsNotNone(row["ctr_pct"])
            self.assertIsNotNone(row["cpc"])
            self.assertIsNotNone(row["cpa"])
            self.assertIsNotNone(row["roas"])

    def test_first_seed_and_idempotent_repeat_without_duplicates(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            first = seed_demo_workspace(storage_dir=tmp, repo_root=REPO_ROOT)
            self.assertEqual(first["workspace_id"], DEMO_WORKSPACE_ID)
            self.assertEqual(first["created_count"], 10)
            self.assertEqual(first["skipped_count"], 0)
            self.assertEqual(first["analytics_preview"]["provenance"], "sample_simulated")
            self.assertEqual(first["analytics_preview"]["row_count"], 8)
            self.assertIsNone(first["analytics_preview"]["error"])
            self.assertTrue(any("analytics" in item.lower() for item in first["limitations"]))

            second = seed_demo_workspace(storage_dir=tmp, repo_root=REPO_ROOT)
            self.assertEqual(second["created_count"], 0)
            self.assertEqual(second["skipped_count"], 10)

            repo = LocalJsonRepository(tmp)
            self.assertEqual(len(repo.list_records(DEMO_WORKSPACE_ID, "projects")), 2)
            self.assertEqual(len(repo.list_records(DEMO_WORKSPACE_ID, "research")), 2)
            self.assertEqual(len(repo.list_records(DEMO_WORKSPACE_ID, "strategies")), 2)
            self.assertEqual(len(repo.list_records(DEMO_WORKSPACE_ID, "evaluations")), 2)
            self.assertEqual(len(repo.list_records(DEMO_WORKSPACE_ID, "campaigns")), 2)

    def test_existing_records_are_never_overwritten(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = LocalJsonRepository(tmp)
            custom = {"project_id": DEMO_IDS["motogear_project"], "brand_name": "User Custom Name"}
            repo.create(DEMO_WORKSPACE_ID, "projects", DEMO_IDS["motogear_project"], custom)

            res = seed_demo_workspace(repository=repo, repo_root=REPO_ROOT)
            self.assertIn(f"projects/{DEMO_IDS['motogear_project']}", res["skipped"])
            stored = repo.get(DEMO_WORKSPACE_ID, "projects", DEMO_IDS["motogear_project"])["data"]
            self.assertEqual(stored["brand_name"], "User Custom Name")

    def test_workspace_isolation_and_identifier_validation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = LocalJsonRepository(tmp)
            repo.create("client_ws", "projects", "proj_private", {"brand_name": "Private Client"})

            seed_demo_workspace(repository=repo, workspace_id="demo", repo_root=REPO_ROOT)

            self.assertEqual(len(repo.list_records("client_ws", "projects")), 1)
            self.assertEqual(repo.list_records("client_ws", "research"), [])
            self.assertEqual(repo.list_records("client_ws", "campaigns"), [])

            with self.assertRaises(RepositoryError):
                seed_demo_workspace(repository=repo, workspace_id="../escape", repo_root=REPO_ROOT)

    def test_approval_gates_preserved_and_no_secret_leakage(self) -> None:
        fake_groq = "gsk_super_secret_demo_key_999"
        fake_api = "api_secret_demo_token_888"
        with tempfile.TemporaryDirectory() as tmp, patch.dict(
            os.environ,
            {"GROQ_API_KEY": fake_groq, "API_KEY": fake_api},
            clear=False,
        ):
            repo = LocalJsonRepository(tmp)
            result = seed_demo_workspace(repository=repo, repo_root=REPO_ROOT)

            research = repo.get(DEMO_WORKSPACE_ID, "research", DEMO_IDS["nyra_research"])["data"]
            strategy = repo.get(DEMO_WORKSPACE_ID, "strategies", DEMO_IDS["nyra_strategy"])["data"]
            evaluation = repo.get(DEMO_WORKSPACE_ID, "evaluations", DEMO_IDS["motogear_evaluation"])["data"]
            campaign = repo.get(DEMO_WORKSPACE_ID, "campaigns", DEMO_IDS["motogear_campaign"])["data"]

            self.assertFalse(research["approved_by_human"])
            self.assertFalse(strategy["approved_by_human"])
            self.assertNotEqual(evaluation.get("approval_state"), "approved")
            self.assertFalse(campaign["ready_to_publish"])
            self.assertEqual(result["analytics_preview"]["provenance"], "sample_simulated")

            dump = json.dumps(
                [research, strategy, evaluation, campaign, result],
                ensure_ascii=False,
            )
            self.assertNotIn(fake_groq, dump)
            self.assertNotIn(fake_api, dump)


if __name__ == "__main__":
    unittest.main()
