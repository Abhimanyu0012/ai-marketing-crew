"""Regression tests for Phase 2 deployment readiness, prod auth, body limits, and rate limiting."""

from __future__ import annotations

import concurrent.futures
import tempfile
import unittest
from pathlib import Path

from starlette.testclient import TestClient

from marketing_crew.api import PlatformBackendService, create_starlette_app
from marketing_crew.config import AppConfig
from marketing_crew.demo_seed import seed_demo_workspace
from marketing_crew.logging_utils import redact_secrets
from marketing_crew.repository import LocalJsonRepository

REPO_ROOT = Path(__file__).resolve().parents[1]


class DeploymentReadinessTests(unittest.TestCase):
    def test_production_fails_closed_without_api_key(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = AppConfig.from_env({"APP_ENV": "production", "STORAGE_DIR": tmp})
            repo = LocalJsonRepository(tmp)
            with self.assertRaises(ValueError):
                PlatformBackendService(config=cfg, repository=repo, api_key="", demo_passcode="prod-demo-pass-xyz")
            with self.assertRaises(ValueError):
                PlatformBackendService(config=cfg, repository=repo, api_key="   ", demo_passcode="prod-demo-pass-xyz")

    def test_production_fails_closed_without_demo_passcode(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = AppConfig.from_env({"APP_ENV": "production", "STORAGE_DIR": tmp})
            repo = LocalJsonRepository(tmp)
            with self.assertRaises(ValueError) as ctx_empty:
                PlatformBackendService(config=cfg, repository=repo, api_key="prod-secret-key-xyz", demo_passcode="")
            self.assertIn("DEMO_PASSCODE", str(ctx_empty.exception))
            self.assertNotIn("prod-secret-key-xyz", str(ctx_empty.exception))
            with self.assertRaises(ValueError):
                PlatformBackendService(config=cfg, repository=repo, api_key="prod-secret-key-xyz", demo_passcode="   ")

    def test_production_auth_enforced_and_dev_mode_preserved(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = LocalJsonRepository(tmp)
            # Development mode still permits empty API_KEY and DEMO_PASSCODE
            dev_cfg = AppConfig.from_env({"APP_ENV": "development", "STORAGE_DIR": tmp})
            dev_client = TestClient(create_starlette_app(PlatformBackendService(config=dev_cfg, repository=repo, api_key="", demo_passcode="")))
            self.assertEqual(dev_client.get("/v1/projects").status_code, 200)

            # Production mode requires both API_KEY and DEMO_PASSCODE
            prod_cfg = AppConfig.from_env({"APP_ENV": "production", "STORAGE_DIR": tmp})
            prod_client = TestClient(
                create_starlette_app(
                    PlatformBackendService(
                        config=prod_cfg,
                        repository=repo,
                        api_key="prod-secret-key-xyz",
                        demo_passcode="prod-demo-pass-xyz",
                    )
                )
            )
            self.assertEqual(prod_client.get("/health").status_code, 200)
            self.assertEqual(prod_client.get("/v1/projects").status_code, 401)
            self.assertEqual(prod_client.get("/v1/projects", headers={"X-API-Key": "wrong"}).status_code, 401)
            self.assertEqual(prod_client.get("/v1/projects", headers={"X-API-Key": "prod-secret-key-xyz"}).status_code, 200)
            self.assertEqual(prod_client.get("/v1/projects", headers={"Authorization": "Bearer prod-secret-key-xyz"}).status_code, 200)

    def test_api_key_and_demo_passcode_redacted_in_messages(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            api_secret = "custom-runtime-api-key-7741"
            pass_secret = "custom-runtime-demo-pass-8829"
            cfg = AppConfig.from_env({"APP_ENV": "production", "STORAGE_DIR": tmp})
            PlatformBackendService(
                config=cfg,
                repository=LocalJsonRepository(tmp),
                api_key=api_secret,
                demo_passcode=pass_secret,
            )
            msg = redact_secrets(f"Failed auth with {api_secret} and passcode {pass_secret}")
            self.assertNotIn(api_secret, msg)
            self.assertNotIn(pass_secret, msg)
            self.assertEqual(msg.count("[REDACTED_SECRET]"), 2)

    def test_request_body_size_limit_returns_413(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = AppConfig.from_env({"APP_ENV": "test", "STORAGE_DIR": tmp})
            svc = PlatformBackendService(config=cfg, repository=LocalJsonRepository(tmp), max_body_bytes=1024)
            client = TestClient(create_starlette_app(svc))
            oversized = "x" * 2048
            res = client.post(
                "/v1/analytics/import",
                headers={"X-Workspace-Id": "demo"},
                json={"csv_text": oversized},
            )
            self.assertEqual(res.status_code, 413)
            self.assertEqual(client.get("/health").status_code, 200)

    def test_rate_limiter_returns_429_and_keeps_health_exempt(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = AppConfig.from_env({"APP_ENV": "test", "STORAGE_DIR": tmp})
            svc = PlatformBackendService(
                config=cfg,
                repository=LocalJsonRepository(tmp),
                rate_limit_requests=3,
                rate_limit_window_seconds=60,
            )
            client = TestClient(create_starlette_app(svc))
            statuses = [client.get("/v1/projects").status_code for _ in range(5)]
            self.assertEqual(statuses[:3], [200, 200, 200])
            self.assertEqual(statuses[3:], [429, 429])

            # /health and /ready remain exempt
            self.assertEqual(client.get("/health").status_code, 200)
            self.assertEqual(client.get("/ready").status_code, 200)

    def test_rate_limiter_thread_safe_under_concurrent_requests(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = AppConfig.from_env({"APP_ENV": "test", "STORAGE_DIR": tmp})
            svc = PlatformBackendService(
                config=cfg,
                repository=LocalJsonRepository(tmp),
                rate_limit_requests=4,
                rate_limit_window_seconds=60,
            )
            client = TestClient(create_starlette_app(svc))
            with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
                codes = list(pool.map(lambda _: client.get("/v1/projects").status_code, range(10)))
            self.assertEqual(codes.count(200), 4)
            self.assertEqual(codes.count(429), 6)

    def test_dockerfile_includes_runtime_assets_and_port_support(self) -> None:
        dockerfile = (REPO_ROOT / "Dockerfile").read_text(encoding="utf-8")
        self.assertIn("examples ./examples", dockerfile)
        self.assertIn("content_calendar.md", dockerfile)
        self.assertIn("${PORT:-8000}", dockerfile)
        self.assertIn("USER appuser", dockerfile)
        self.assertIn("exec uvicorn", dockerfile)
        self.assertTrue((REPO_ROOT / "examples" / "sample_campaign_analytics.csv").is_file())
        self.assertTrue((REPO_ROOT / "content_calendar.md").is_file())

    def test_demo_seed_idempotent_without_touching_existing_workspace(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = LocalJsonRepository(tmp)
            repo.create("user_ws", "projects", "proj_user", {"brand_name": "Keep Me"})
            r1 = seed_demo_workspace(repository=repo, repo_root=REPO_ROOT)
            r2 = seed_demo_workspace(repository=repo, repo_root=REPO_ROOT)
            self.assertEqual(r1["created_count"], 10)
            self.assertEqual(r2["created_count"], 0)
            self.assertEqual(r2["skipped_count"], 10)
            self.assertEqual(repo.get("user_ws", "projects", "proj_user")["data"]["brand_name"], "Keep Me")


if __name__ == "__main__":
    unittest.main()
