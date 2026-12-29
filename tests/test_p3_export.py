"""Focused P3 tests for GET /v1/export/{project_id} combined Markdown report export."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from starlette.testclient import TestClient

from marketing_crew.api import PlatformBackendService, create_starlette_app
from marketing_crew.config import AppConfig
from marketing_crew.demo_seed import DEMO_IDS, DEMO_WORKSPACE_ID, seed_demo_workspace
from marketing_crew.repository import LocalJsonRepository

REPO_ROOT = Path(__file__).resolve().parents[1]


class ExportEndpointTests(unittest.TestCase):
    def _make_app(self, tmp: str, *, api_key: str | None = None) -> tuple[TestClient, LocalJsonRepository]:
        repo = LocalJsonRepository(tmp)
        seed_demo_workspace(repository=repo, repo_root=REPO_ROOT)
        cfg = AppConfig.from_env({"APP_ENV": "test", "STORAGE_DIR": tmp})
        svc = PlatformBackendService(config=cfg, repository=repo, api_key=api_key)
        return TestClient(create_starlette_app(svc)), repo

    def test_successful_export_motogear_and_nyra(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            client, _ = self._make_app(tmp)

            # MotoGear has complete illustrative workflow (project + research + strategy + evaluation + campaign)
            r1 = client.get(
                f"/v1/export/{DEMO_IDS['motogear_project']}",
                headers={"X-Workspace-Id": DEMO_WORKSPACE_ID},
            )
            self.assertEqual(r1.status_code, 200)
            self.assertIn("text/markdown", r1.headers["content-type"])
            self.assertIn(
                f'filename="{DEMO_IDS["motogear_project"]}-report.md"',
                r1.headers["content-disposition"],
            )
            body1 = r1.text
            self.assertIn("ILLUSTRATIVE DRAFT — NOT PUBLISHED", body1)
            self.assertIn(DEMO_IDS["motogear_research"], body1)
            self.assertIn(DEMO_IDS["motogear_strategy"], body1)
            self.assertIn(DEMO_IDS["motogear_evaluation"], body1)
            self.assertIn(DEMO_IDS["motogear_campaign"], body1)
            self.assertIn("Budget Allocation Simulated:** `True`", body1)
            self.assertIn("Ready to Publish:** `False`", body1)
            self.assertIn("## 6. Analytics", body1)

            # Nyra also has complete illustrative workflow (project + research + strategy + evaluation + campaign)
            r2 = client.get(
                f"/v1/export/{DEMO_IDS['nyra_project']}",
                headers={"X-Workspace-Id": DEMO_WORKSPACE_ID},
            )
            self.assertEqual(r2.status_code, 200)
            body2 = r2.text
            self.assertIn(DEMO_IDS["nyra_research"], body2)
            self.assertIn(DEMO_IDS["nyra_strategy"], body2)
            self.assertIn(DEMO_IDS["nyra_evaluation"], body2)
            self.assertIn(DEMO_IDS["nyra_campaign"], body2)
            self.assertIn("ev_nyra_01", body2)
            self.assertIn("Approved by Human:** `False`", body2)
            self.assertIn("Ready to Publish:** `False`", body2)

    def test_approval_history_accuracy_after_transition(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            client, _ = self._make_app(tmp)
            tr = client.post(
                f"/v1/evaluations/{DEMO_IDS['motogear_evaluation']}/transition",
                headers={"X-Workspace-Id": DEMO_WORKSPACE_ID},
                json={
                    "actor": "Abhimanyu",
                    "new_status": "REVISION_REQUIRED",
                    "reason": "Need verified pricing before approval",
                },
            )
            self.assertEqual(tr.status_code, 200)

            res = client.get(
                f"/v1/export/{DEMO_IDS['motogear_project']}",
                headers={"X-Workspace-Id": DEMO_WORKSPACE_ID},
            )
            self.assertEqual(res.status_code, 200)
            self.assertIn("Abhimanyu", res.text)
            self.assertIn("REVISION_REQUIRED", res.text)
            self.assertIn("Need verified pricing before approval", res.text)

    def test_workspace_isolation_unknown_and_invalid_ids(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            client, _ = self._make_app(tmp)

            # Unknown workspace
            r_ws = client.get(
                f"/v1/export/{DEMO_IDS['motogear_project']}",
                headers={"X-Workspace-Id": "other_ws"},
            )
            self.assertEqual(r_ws.status_code, 404)

            # Unknown project
            r_proj = client.get(
                "/v1/export/proj_does_not_exist",
                headers={"X-Workspace-Id": DEMO_WORKSPACE_ID},
            )
            self.assertEqual(r_proj.status_code, 404)

            # Invalid project ID
            r_bad = client.get(
                "/v1/export/bad!id",
                headers={"X-Workspace-Id": DEMO_WORKSPACE_ID},
            )
            self.assertEqual(r_bad.status_code, 400)

    def test_authentication_and_secret_redaction(self) -> None:
        secret = "gsk_export_leak_test_secret_12345"
        with tempfile.TemporaryDirectory() as tmp:
            client, repo = self._make_app(tmp, api_key="top-secret-api-key")

            # Missing auth -> 401
            r_unauth = client.get(
                f"/v1/export/{DEMO_IDS['motogear_project']}",
                headers={"X-Workspace-Id": DEMO_WORKSPACE_ID},
            )
            self.assertEqual(r_unauth.status_code, 401)

            # Wrong key -> 401
            r_wrong = client.get(
                f"/v1/export/{DEMO_IDS['motogear_project']}",
                headers={"X-Workspace-Id": DEMO_WORKSPACE_ID, "X-API-Key": "wrong"},
            )
            self.assertEqual(r_wrong.status_code, 401)

            # Inject secret-like string into a project description to verify redaction
            rec = repo.get(DEMO_WORKSPACE_ID, "projects", DEMO_IDS["motogear_project"])["data"]
            rec["marketing_objective"] = f"Test {secret}"
            repo.upsert(DEMO_WORKSPACE_ID, "projects", DEMO_IDS["motogear_project"], rec)

            r_ok = client.get(
                f"/v1/export/{DEMO_IDS['motogear_project']}",
                headers={"X-Workspace-Id": DEMO_WORKSPACE_ID, "Authorization": "Bearer top-secret-api-key"},
            )
            self.assertEqual(r_ok.status_code, 200)
            self.assertNotIn(secret, r_ok.text)
            self.assertIn("[REDACTED_SECRET]", r_ok.text)

    def test_corrupted_project_record_returns_400(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            client, repo = self._make_app(tmp)
            corrupt_path = repo.root_dir / "workspaces" / DEMO_WORKSPACE_ID / "projects" / "proj_corrupt.json"
            corrupt_path.parent.mkdir(parents=True, exist_ok=True)
            corrupt_path.write_text("{not valid json", encoding="utf-8")

            res = client.get(
                "/v1/export/proj_corrupt",
                headers={"X-Workspace-Id": DEMO_WORKSPACE_ID},
            )
            self.assertEqual(res.status_code, 400)


if __name__ == "__main__":
    unittest.main()
