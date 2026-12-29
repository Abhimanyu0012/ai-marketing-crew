"""Tests for Render Free automatic idempotent startup demo seeding."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from marketing_crew.demo_seed import DEMO_IDS, DEMO_WORKSPACE_ID
from marketing_crew.repository import LocalJsonRepository

REPO_ROOT = Path(__file__).resolve().parents[1]


class StartupSeedTests(unittest.TestCase):
    def test_dockerfile_runs_idempotent_seed_before_uvicorn(self) -> None:
        dockerfile = (REPO_ROOT / "Dockerfile").read_text(encoding="utf-8")
        self.assertIn("python -m marketing_crew.demo_seed && exec uvicorn", dockerfile)
        self.assertLess(
            dockerfile.index("python -m marketing_crew.demo_seed"),
            dockerfile.index("exec uvicorn"),
        )
        self.assertIn("${PORT:-8000}", dockerfile)
        self.assertIn("USER appuser", dockerfile)

    def test_startup_seed_subprocess_is_idempotent_and_preserves_user_records(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = LocalJsonRepository(tmp)
            # Pre-create both a user-owned project and an edited demo record
            repo.create(DEMO_WORKSPACE_ID, "projects", "proj_user_owned", {"brand_name": "Keep User Project"})
            repo.create(DEMO_WORKSPACE_ID, "projects", DEMO_IDS["motogear_project"], {"brand_name": "User Edited MotoGear"})

            env = dict(os.environ, STORAGE_DIR=tmp)
            r1 = subprocess.run(
                [sys.executable, "-m", "marketing_crew.demo_seed"],
                cwd=str(REPO_ROOT),
                env=env,
                capture_output=True,
                text=True,
                check=True,
            )
            p1 = json.loads(r1.stdout)
            self.assertEqual(p1["created_count"], 9)
            self.assertEqual(p1["skipped_count"], 1)

            r2 = subprocess.run(
                [sys.executable, "-m", "marketing_crew.demo_seed"],
                cwd=str(REPO_ROOT),
                env=env,
                capture_output=True,
                text=True,
                check=True,
            )
            p2 = json.loads(r2.stdout)
            self.assertEqual(p2["created_count"], 0)
            self.assertEqual(p2["skipped_count"], 10)

            self.assertEqual(repo.get(DEMO_WORKSPACE_ID, "projects", "proj_user_owned")["data"]["brand_name"], "Keep User Project")
            self.assertEqual(repo.get(DEMO_WORKSPACE_ID, "projects", DEMO_IDS["motogear_project"])["data"]["brand_name"], "User Edited MotoGear")
            self.assertEqual(len(repo.list_records(DEMO_WORKSPACE_ID, "projects")), 3)


if __name__ == "__main__":
    unittest.main()
