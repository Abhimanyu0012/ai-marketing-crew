"""Dedicated Phase 7 tests for Repository, Auth, Workspace Isolation, and ASGI API endpoints."""

from __future__ import annotations

import concurrent.futures
import json
import tempfile
import unittest
from pathlib import Path

from starlette.testclient import TestClient

from marketing_crew.api import PlatformBackendService, create_starlette_app
from marketing_crew.brief import load_brief
from marketing_crew.config import AppConfig
from marketing_crew.repository import (
    CorruptedRecordError,
    LocalJsonRepository,
    RecordConflictError,
    RecordNotFoundError,
    RepositoryError,
)

REPO_ROOT = Path(__file__).resolve().parents[1]


class Phase7BackendTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = LocalJsonRepository(self.tmp.name)
        self.cfg = AppConfig.from_env({"APP_ENV": "test", "GROQ_API_KEY": "gsk_secret_token_9999"})
        self.svc = PlatformBackendService(config=self.cfg, repository=self.repo, api_key="test-api-key")
        self.client = TestClient(create_starlette_app(self.svc))
        self.auth = {"Authorization": "Bearer test-api-key", "X-Workspace-Id": "ws_alpha"}
        self.brief = load_brief(REPO_ROOT / "briefs" / "motogear.json")
        self.strategy = (REPO_ROOT / "examples" / "motogear_strategy.md").read_text(encoding="utf-8")
        self.calendar = (REPO_ROOT / "content_calendar.md").read_text(encoding="utf-8")

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_repository_crud_isolation_conflict_and_corruption(self) -> None:
        self.repo.create("ws_a", "projects", "p1", {"name": "Alpha"})
        with self.assertRaises(RecordConflictError):
            self.repo.create("ws_a", "projects", "p1", {"name": "Dup"})

        with self.assertRaises(RecordNotFoundError):
            self.repo.get("ws_b", "projects", "p1")

        with self.assertRaises(RepositoryError):
            self.repo.create("../escape", "projects", "p2", {"name": "Bad"})

        corrupt_path = Path(self.tmp.name) / "workspaces" / "ws_a" / "projects" / "bad.json"
        corrupt_path.write_text("{corrupt", encoding="utf-8")
        with self.assertRaises(CorruptedRecordError):
            self.repo.get("ws_a", "projects", "bad")

    def test_health_ready_and_secret_masking(self) -> None:
        h = self.client.get("/health")
        self.assertEqual(h.status_code, 200)
        self.assertTrue(h.json()["auth_enabled"])
        self.assertNotIn("secret_token", h.text)

        r = self.client.get("/ready")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["status"], "ready")

    def test_auth_and_workspace_validation(self) -> None:
        self.assertEqual(self.client.get("/v1/projects").status_code, 401)
        self.assertEqual(self.client.get("/v1/projects", headers={"Authorization": "Bearer wrong"}).status_code, 401)
        self.assertEqual(
            self.client.get("/v1/projects", headers={"Authorization": "Bearer test-api-key", "X-Workspace-Id": "../bad"}).status_code,
            400,
        )

    def test_full_end_to_end_api_workflow(self) -> None:
        # Projects
        p = self.client.post("/v1/projects", json={"brief": self.brief, "project_id": "proj_1"}, headers=self.auth)
        self.assertEqual(p.status_code, 200)
        self.assertEqual(self.client.post("/v1/projects", json={"brief": self.brief, "project_id": "proj_1"}, headers=self.auth).status_code, 409)
        self.assertEqual(len(self.client.get("/v1/projects", headers=self.auth).json()["projects"]), 1)
        # Isolated from other workspace
        self.assertEqual(len(self.client.get("/v1/projects", headers={"Authorization": "Bearer test-api-key", "X-Workspace-Id": "ws_beta"}).json()["projects"]), 0)

        # Research + run lookup
        res = self.client.post("/v1/research", json={"brief": self.brief}, headers=self.auth)
        self.assertEqual(res.status_code, 200)
        research_id = res.json()["report"]["research_id"]
        run_id = res.json()["run_id"]
        self.assertEqual(self.client.get(f"/v1/research/{research_id}", headers=self.auth).status_code, 200)
        self.assertEqual(self.client.get(f"/v1/research/{research_id}", headers={"Authorization": "Bearer test-api-key", "X-Workspace-Id": "ws_beta"}).status_code, 404)
        self.assertEqual(self.client.get(f"/v1/runs/{run_id}", headers=self.auth).json()["run"]["status"], "completed")

        # Strategy
        strat = self.client.post("/v1/strategy", json={"brief": self.brief}, headers=self.auth)
        self.assertEqual(strat.status_code, 200)
        self.assertTrue(strat.json()["strategy"]["required_sections_present"])

        # Evaluation & Governance lifecycle
        ev = self.client.post(
            "/v1/evaluations",
            json={"brief": self.brief, "strategy_md": self.strategy, "calendar_md": self.calendar, "research_id": research_id},
            headers=self.auth,
        )
        self.assertEqual(ev.status_code, 200)
        eval_id = ev.json()["evaluation"]["evaluation_id"]
        # Direct approval blocked by failed mandatory gates
        blocked = self.client.post(
            f"/v1/evaluations/{eval_id}/transition",
            json={"actor": "Abhimanyu", "new_status": "APPROVED", "reason": "Try bypass"},
            headers=self.auth,
        )
        self.assertEqual(blocked.status_code, 400)

        # Campaign creation
        camp = self.client.post(
            "/v1/campaigns",
            json={"brief": self.brief, "strategy_md": self.strategy, "instagram_calendar_md": self.calendar, "research_id": research_id, "eval_id": eval_id},
            headers=self.auth,
        )
        self.assertEqual(camp.status_code, 200)
        self.assertFalse(camp.json()["campaign"]["ready_to_publish"])

        # CSV & JSON analytics import
        csv_res = self.client.post("/v1/analytics/import", json={"csv_text": "Date,Campaign,Impressions,Clicks,Spend\n2026-12-01,C,1000,20,100"}, headers=self.auth)
        self.assertEqual(csv_res.status_code, 200)
        json_res = self.client.post(
            "/v1/analytics/import",
            json={"json_text": json.dumps([{"date": "2026-12-01", "campaign": "J", "impressions": 1000, "clicks": 25, "spend": 50}])},
            headers=self.auth,
        )
        self.assertEqual(json_res.status_code, 200)

        # Invalid payload
        self.assertEqual(self.client.post("/v1/analytics/import", json={}, headers=self.auth).status_code, 422)

    def test_adversarial_auth_bypass_isolation_concurrent_writes_and_malformed_json(self) -> None:
        # Auth bypass attempts
        self.assertEqual(self.client.get("/v1/projects", headers={"Authorization": "Bearer "}).status_code, 401)
        self.assertEqual(self.client.get("/v1/projects", headers={"X-Api-Key": "wrong-key"}).status_code, 401)
        self.assertEqual(self.client.get("/v1/projects", headers={"Authorization": "Basic dXNlcjpwYXNz"}).status_code, 401)
        self.assertEqual(
            self.client.get("/v1/projects", headers={"X-Api-Key": "test-api-key", "X-Workspace-Id": "ws_ok"}).status_code,
            200,
        )

        # Malformed JSON body
        bad_json = self.client.post(
            "/v1/projects",
            content="{not valid json",
            headers={**self.auth, "Content-Type": "application/json"},
        )
        self.assertEqual(bad_json.status_code, 400)

        # Cross-workspace isolation on runs & evaluations
        res = self.client.post("/v1/research", json={"brief": self.brief}, headers=self.auth)
        run_id = res.json()["run_id"]
        other = {"Authorization": "Bearer test-api-key", "X-Workspace-Id": "ws_other"}
        self.assertEqual(self.client.get(f"/v1/runs/{run_id}", headers=other).status_code, 404)

        # Concurrent atomic writes to distinct IDs
        def _write(i: int) -> dict:
            return self.repo.create("ws_conc", "projects", f"proj_{i}", {"idx": i})

        with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
            written = list(pool.map(_write, range(12)))
        self.assertEqual(len(written), 12)
        self.assertEqual(len(self.repo.list_records("ws_conc", "projects")), 12)


if __name__ == "__main__":
    unittest.main()
