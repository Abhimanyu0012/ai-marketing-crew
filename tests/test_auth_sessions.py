"""Tests for Phase 2B server-managed HttpOnly session authentication and CSRF/lock controls."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from starlette.testclient import TestClient

from marketing_crew.api import SESSION_COOKIE_NAME, PlatformBackendService, create_starlette_app
from marketing_crew.config import AppConfig
from marketing_crew.demo_seed import seed_demo_workspace
from marketing_crew.repository import LocalJsonRepository

REPO_ROOT = Path(__file__).resolve().parents[1]


class AuthSessionTests(unittest.TestCase):
    def _make_service(
        self,
        tmp: str,
        *,
        env: str = "production",
        api_key: str = "master-api-key-999",
        demo_passcode: str = "demo-pass-123",
        workspace_lock: str | None = None,
        ttl: int = 28800,
        rate_limit: int = 60,
    ) -> tuple[TestClient, PlatformBackendService]:
        repo = LocalJsonRepository(tmp)
        seed_demo_workspace(repository=repo, repo_root=REPO_ROOT)
        cfg = AppConfig.from_env({"APP_ENV": env, "STORAGE_DIR": tmp})
        svc = PlatformBackendService(
            config=cfg,
            repository=repo,
            api_key=api_key,
            demo_passcode=demo_passcode,
            demo_workspace_lock=workspace_lock,
            session_ttl_seconds=ttl,
            rate_limit_requests=rate_limit,
            rate_limit_window_seconds=60,
        )
        return TestClient(create_starlette_app(svc)), svc

    def test_unauthenticated_demo_redirects_to_login_and_serves_login_page(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            client, _ = self._make_service(tmp)
            r = client.get("/demo", follow_redirects=False)
            self.assertEqual(r.status_code, 302)
            self.assertEqual(r.headers["location"], "/login")

            login = client.get("/login")
            self.assertEqual(login.status_code, 200)
            self.assertIn("text/html", login.headers["content-type"])
            self.assertNotIn("master-api-key-999", login.text)
            self.assertNotIn("demo-pass-123", login.text)

            # Homepage / reuses _demo_html (GET & HEAD never 404)
            root_get = client.get("/", follow_redirects=False)
            self.assertEqual(root_get.status_code, 302)
            self.assertEqual(root_get.headers["location"], "/login")
            root_head = client.head("/", follow_redirects=False)
            self.assertEqual(root_head.status_code, 302)
            self.assertEqual(root_head.headers["location"], "/login")

            # /health and /ready remain accessible without session
            self.assertEqual(client.get("/health").status_code, 200)
            self.assertEqual(client.get("/ready").status_code, 200)

    def test_valid_login_cookie_attributes_persistence_and_logout(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            client, _ = self._make_service(tmp, env="production")

            bad = client.post("/auth/login", json={"passcode": "wrong"})
            self.assertEqual(bad.status_code, 401)
            self.assertNotIn("set-cookie", bad.headers)

            ok = client.post("/auth/login", json={"passcode": "demo-pass-123"})
            self.assertEqual(ok.status_code, 200)
            body = ok.json()
            self.assertTrue(body["authenticated"])
            self.assertNotIn("demo-pass-123", ok.text)
            self.assertNotIn("master-api-key-999", ok.text)

            set_cookie = ok.headers.get("set-cookie", "").lower()
            self.assertIn(f"{SESSION_COOKIE_NAME}=", set_cookie)
            self.assertIn("httponly", set_cookie)
            self.assertIn("samesite=lax", set_cookie)
            self.assertIn("secure", set_cookie)

            # Session persists across requests & allows /demo directly (no redirect)
            # In TestClient (http://testserver), pass cookie explicitly when testing Secure flag.
            tok = ok.cookies.get(SESSION_COOKIE_NAME)
            self.assertTrue(tok)
            self.assertNotIn(tok, ok.text)

            sess = client.get("/auth/session", cookies={SESSION_COOKIE_NAME: tok})
            self.assertEqual(sess.status_code, 200)
            self.assertTrue(sess.json()["authenticated"])
            self.assertEqual(sess.json()["auth_mode"], "cookie")
            self.assertNotIn(tok, sess.text)

            demo = client.get("/demo", cookies={SESSION_COOKIE_NAME: tok}, follow_redirects=False)
            self.assertEqual(demo.status_code, 200)

            home = client.get("/", cookies={SESSION_COOKIE_NAME: tok}, follow_redirects=False)
            self.assertEqual(home.status_code, 200)
            self.assertIn("text/html", home.headers["content-type"])
            self.assertIn("AI Marketing Crew", home.text)

            summary = client.get(
                "/v1/workspace/summary",
                headers={"X-Workspace-Id": "demo"},
                cookies={SESSION_COOKIE_NAME: tok},
            )
            self.assertEqual(summary.status_code, 200)
            self.assertEqual(len(summary.json()["projects"]), 2)

            # Logout revokes server-side session and clears cookie with matching prod flags
            lo = client.post("/auth/logout", cookies={SESSION_COOKIE_NAME: tok})
            self.assertEqual(lo.status_code, 200)
            self.assertFalse(lo.json()["authenticated"])
            lo_cookie = lo.headers.get("set-cookie", "").lower()
            self.assertIn(f"{SESSION_COOKIE_NAME}=", lo_cookie)
            self.assertIn("httponly", lo_cookie)
            self.assertIn("samesite=lax", lo_cookie)
            self.assertIn("path=/", lo_cookie)
            self.assertIn("secure", lo_cookie)

            after = client.get(
                "/v1/workspace/summary",
                headers={"X-Workspace-Id": "demo"},
                cookies={SESSION_COOKIE_NAME: tok},
            )
            self.assertEqual(after.status_code, 401)

    def test_forged_and_expired_sessions_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            client, svc = self._make_service(tmp, env="development", ttl=60)
            forged = client.get("/v1/projects", cookies={SESSION_COOKIE_NAME: "forged-token-abc"})
            self.assertEqual(forged.status_code, 401)

            tok, _ = svc.sessions.create()
            # Force expiry beyond TTL
            with patch("marketing_crew.api.time.time", return_value=10**12):
                expired = client.get("/v1/projects", cookies={SESSION_COOKIE_NAME: tok})
            self.assertEqual(expired.status_code, 401)

    def test_csrf_and_workspace_lock_enforced_for_cookie_auth(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            client, svc = self._make_service(tmp, env="development", workspace_lock="demo")
            tok, _ = svc.sessions.create(workspace_scope="demo")

            # Cross-origin cookie POST blocked (CSRF)
            csrf = client.post(
                "/v1/analytics/import",
                headers={"Origin": "https://evil.example", "X-Workspace-Id": "demo"},
                cookies={SESSION_COOKIE_NAME: tok},
                json={"csv_text": "a,b\n1,2"},
            )
            self.assertEqual(csrf.status_code, 403)

            # Workspace lock prevents cookie session from switching workspace
            locked = client.get(
                "/v1/workspace/summary",
                headers={"X-Workspace-Id": "other_ws"},
                cookies={SESSION_COOKIE_NAME: tok},
            )
            self.assertEqual(locked.status_code, 403)

            allowed = client.get(
                "/v1/workspace/summary",
                headers={"X-Workspace-Id": "demo"},
                cookies={SESSION_COOKIE_NAME: tok},
            )
            self.assertEqual(allowed.status_code, 200)

            # API key header still works across workspaces for automation
            api_ok = client.get(
                "/v1/workspace/summary",
                headers={"X-API-Key": "master-api-key-999", "X-Workspace-Id": "other_ws"},
            )
            self.assertEqual(api_ok.status_code, 200)

    def test_login_rate_limited(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            client, _ = self._make_service(tmp, env="development", rate_limit=3)
            codes = [client.post("/auth/login", json={"passcode": "bad"}).status_code for _ in range(5)]
            self.assertEqual(codes[:3], [401, 401, 401])
            self.assertEqual(codes[3:], [429, 429])

    def test_frontend_js_and_html_contain_no_api_key_handling(self) -> None:
        html = (REPO_ROOT / "src" / "marketing_crew" / "static" / "demo.html").read_text(encoding="utf-8")
        js = (REPO_ROOT / "src" / "marketing_crew" / "static" / "demo.js").read_text(encoding="utf-8")
        self.assertNotIn("apiKeyInput", html)
        self.assertNotIn("apiKeyInput", js)
        self.assertNotIn("X-API-Key", js)
        self.assertIn("logoutBtn", html)


if __name__ == "__main__":
    unittest.main()
