"""Focused P2 integration tests for the local /demo web dashboard and read routes."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from starlette.testclient import TestClient

from marketing_crew.api import PlatformBackendService, create_starlette_app
from marketing_crew.config import AppConfig
from marketing_crew.demo_seed import DEMO_WORKSPACE_ID, seed_demo_workspace
from marketing_crew.repository import LocalJsonRepository

REPO_ROOT = Path(__file__).resolve().parents[1]


class DemoDashboardTests(unittest.TestCase):
    def _make_client(self, tmp: str, *, api_key: str | None = None) -> TestClient:
        repo = LocalJsonRepository(tmp)
        seed_demo_workspace(repository=repo, repo_root=REPO_ROOT)
        cfg = AppConfig.from_env({"APP_ENV": "test", "STORAGE_DIR": tmp})
        svc = PlatformBackendService(config=cfg, repository=repo, api_key=api_key)
        return TestClient(create_starlette_app(svc))

    def test_demo_static_assets_served(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            client = self._make_client(tmp)
            html = client.get("/demo")
            self.assertEqual(html.status_code, 200)
            self.assertIn("text/html", html.headers["content-type"])
            for label in ("Overview", "Research", "Strategy", "Campaign Studio", "Approvals", "Analytics", "Reports"):
                self.assertIn(label, html.text)
            self.assertIn("ILLUSTRATIVE DEMO", html.text)

            css = client.get("/demo/demo.css")
            self.assertEqual(css.status_code, 200)
            self.assertIn("text/css", css.headers["content-type"])

            js = client.get("/demo/demo.js")
            self.assertEqual(js.status_code, 200)
            self.assertIn("javascript", js.headers["content-type"])

    def test_workspace_summary_and_isolation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            client = self._make_client(tmp)
            r_demo = client.get("/v1/workspace/summary", headers={"X-Workspace-Id": DEMO_WORKSPACE_ID})
            self.assertEqual(r_demo.status_code, 200)
            data = r_demo.json()
            self.assertEqual(len(data["projects"]), 2)
            self.assertEqual(len(data["research"]), 2)
            self.assertEqual(len(data["strategies"]), 2)
            self.assertEqual(len(data["campaigns"]), 2)
            self.assertEqual(len(data["evaluations"]), 2)

            js = client.get("/demo/demo.js").text
            self.assertIn("resetReportPreview", js)
            self.assertIn("projectEvals", js)
            self.assertIn("No human review transitions recorded yet for this project.", js)

            r_other = client.get("/v1/workspace/summary", headers={"X-Workspace-Id": "empty_ws"})
            self.assertEqual(r_other.status_code, 200)
            self.assertEqual(r_other.json()["projects"], [])

    def test_sample_csv_endpoint_and_import_flow(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            client = self._make_client(tmp)
            r_csv = client.get("/v1/demo/sample-csv")
            self.assertEqual(r_csv.status_code, 200)
            self.assertIn("text/csv", r_csv.headers["content-type"])
            self.assertIn("[SAMPLE]", r_csv.text)

            r_imp = client.post(
                "/v1/analytics/import",
                headers={"X-Workspace-Id": DEMO_WORKSPACE_ID},
                json={"csv_text": r_csv.text, "source_name": "p1_sample"},
            )
            self.assertEqual(r_imp.status_code, 200)
            self.assertEqual(len(r_imp.json()["analytics"]["rows"]), 8)

    def test_auth_enforced_on_demo_api_routes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            client = self._make_client(tmp, api_key="demo-secret-key")
            self.assertEqual(client.get("/v1/workspace/summary").status_code, 401)
            self.assertEqual(client.get("/v1/demo/sample-csv").status_code, 401)
            self.assertEqual(
                client.get("/v1/workspace/summary", headers={"X-API-Key": "demo-secret-key"}).status_code,
                200,
            )


if __name__ == "__main__":
    unittest.main()
