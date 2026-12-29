"""Integration tests for Master Completion: analytics persistence, workspace isolation, and full workflow."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from starlette.testclient import TestClient

from marketing_crew.api import PlatformBackendService, create_starlette_app
from marketing_crew.config import AppConfig
from marketing_crew.repository import LocalJsonRepository

REPO_ROOT = Path(__file__).resolve().parents[1]


class MasterCompletionTests(unittest.TestCase):
    def test_analytics_persists_across_restart_and_is_workspace_isolated(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = AppConfig.from_env({"APP_ENV": "test", "STORAGE_DIR": tmp})
            svc1 = PlatformBackendService(config=cfg, repository=LocalJsonRepository(tmp))
            c1 = TestClient(create_starlette_app(svc1))
            csv_text = (REPO_ROOT / "examples" / "sample_campaign_analytics.csv").read_text(encoding="utf-8")

            r_imp = c1.post(
                "/v1/analytics/import",
                headers={"X-Workspace-Id": "demo"},
                json={"csv_text": csv_text, "source_name": "sample_fixture"},
            )
            self.assertEqual(r_imp.status_code, 200)
            self.assertEqual(len(r_imp.json()["analytics"]["rows"]), 8)

            # Re-importing updates latest cleanly without duplicating repository records
            r_imp2 = c1.post(
                "/v1/analytics/import",
                headers={"X-Workspace-Id": "demo"},
                json={"csv_text": csv_text, "source_name": "sample_fixture_v2"},
            )
            self.assertEqual(r_imp2.status_code, 200)
            self.assertEqual(len(LocalJsonRepository(tmp).list_records("demo", "analytics")), 1)

            # Simulate server restart with brand new service & repository instance
            svc2 = PlatformBackendService(config=cfg, repository=LocalJsonRepository(tmp))
            c2 = TestClient(create_starlette_app(svc2))

            s_demo = c2.get("/v1/workspace/summary", headers={"X-Workspace-Id": "demo"}).json()
            self.assertIsNotNone(s_demo["analytics"])
            self.assertEqual(s_demo["analytics"]["summary"]["source_name"], "sample_fixture_v2")
            self.assertEqual(s_demo["analytics"]["summary"]["row_count"], 8)

            # Other workspace must not see demo analytics
            s_other = c2.get("/v1/workspace/summary", headers={"X-Workspace-Id": "other_ws"}).json()
            self.assertIsNone(s_other["analytics"])

    def test_full_end_to_end_api_journey_and_governance_enforcement(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = AppConfig.from_env({"APP_ENV": "test", "STORAGE_DIR": tmp})
            client = TestClient(create_starlette_app(PlatformBackendService(config=cfg, repository=LocalJsonRepository(tmp))))
            ws = {"X-Workspace-Id": "journey_ws"}
            brief = {
                "brand_name": "Kairo Roasters",
                "brand_description": "Small-batch specialty coffee brand in India.",
                "product_category": "Specialty Coffee",
                "target_audience": "Remote workers in Indian metros",
                "marketing_objective": "Grow organic reach and sample inquiries",
                "brand_voice": "Warm, direct, zero hype",
                "content_pillars": ["Brew Guides", "Origin Stories"],
                "platforms": ["Instagram", "LinkedIn"],
                "campaign_duration": "7-day pilot sprint",
            }

            # 1. Create project
            p = client.post("/v1/projects", headers=ws, json={"brief": brief})
            self.assertEqual(p.status_code, 200)
            pid = p.json()["project"]["project_id"]

            # 2. Research
            res = client.post("/v1/research", headers=ws, json={"brief": brief})
            self.assertEqual(res.status_code, 200)
            rid = res.json()["report"]["research_id"]

            # 3. Strategy
            st = client.post("/v1/strategy", headers=ws, json={"brief": brief})
            self.assertEqual(st.status_code, 200)
            strategy_md = st.json()["strategy"]["strategy_md"]

            # 4. Campaign draft
            camp = client.post(
                "/v1/campaigns",
                headers=ws,
                json={
                    "brief": brief,
                    "strategy_md": strategy_md,
                    "instagram_calendar_md": "# Calendar\n- Day 1: Brew guide [VERIFY PRICE]",
                    "channels": ["instagram", "linkedin"],
                    "research_id": rid,
                },
            )
            self.assertEqual(camp.status_code, 200)
            self.assertFalse(camp.json()["campaign"]["ready_to_publish"])

            # 5. Governance evaluation
            ev = client.post(
                "/v1/evaluations",
                headers=ws,
                json={
                    "brief": brief,
                    "strategy_md": strategy_md,
                    "calendar_md": "# Calendar\n- Day 1: Brew guide [VERIFY PRICE]",
                    "research_id": rid,
                },
            )
            self.assertEqual(ev.status_code, 200)
            eid = ev.json()["evaluation"]["evaluation_id"]

            # 6. Approval blocked when gates fail; revision allowed with reason
            blocked = client.post(
                f"/v1/evaluations/{eid}/transition",
                headers=ws,
                json={"actor": "Reviewer", "new_status": "APPROVED", "reason": "Try bypass"},
            )
            self.assertEqual(blocked.status_code, 400)

            rev = client.post(
                f"/v1/evaluations/{eid}/transition",
                headers=ws,
                json={"actor": "Reviewer", "new_status": "REVISION_REQUIRED", "reason": "Verify price first"},
            )
            self.assertEqual(rev.status_code, 200)
            self.assertEqual(rev.json()["evaluation"]["approval_state"], "REVISION_REQUIRED")

            # 7. Analytics import persisted and included in export
            csv_text = (REPO_ROOT / "examples" / "sample_campaign_analytics.csv").read_text(encoding="utf-8")
            self.assertEqual(client.post("/v1/analytics/import", headers=ws, json={"csv_text": csv_text}).status_code, 200)

            exp = client.get(f"/v1/export/{pid}", headers=ws)
            self.assertEqual(exp.status_code, 200)
            self.assertIn("Kairo Roasters", exp.text)
            self.assertIn("REVISION_REQUIRED", exp.text)
            self.assertIn("api_upload", exp.text)
            self.assertIn("Rows:** `8`", exp.text)

    def test_demo_html_wires_all_workflow_controls(self) -> None:
        html = (REPO_ROOT / "src" / "marketing_crew" / "static" / "demo.html").read_text(encoding="utf-8")
        js = (REPO_ROOT / "src" / "marketing_crew" / "static" / "demo.js").read_text(encoding="utf-8")
        for control_id in ("createProjectForm", "runResearchBtn", "generateStrategyBtn", "createCampaignBtn", "runEvaluationBtn", "submitTransitionBtn", "loadSampleCsvBtn", "previewReportBtn", "downloadReportBtn"):
            self.assertIn(control_id, html)
            self.assertIn(control_id, js)
        # Unsupported-platform guard: never sends empty channels, shows clear warning instead of silent Instagram fallback
        self.assertIn("if (!channels.length)", js)
        self.assertIn("No supported Campaign Studio channels found for this project.", js)

    def test_campaign_api_rejects_empty_and_unsupported_channels(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = AppConfig.from_env({"APP_ENV": "test", "STORAGE_DIR": tmp})
            client = TestClient(create_starlette_app(PlatformBackendService(config=cfg, repository=LocalJsonRepository(tmp))))
            ws = {"X-Workspace-Id": "chan_ws"}
            brief = {
                "brand_name": "ChanTest",
                "brand_description": "Test brand.",
                "product_category": "Retail",
                "target_audience": "Adults",
                "marketing_objective": "Awareness",
                "brand_voice": "Direct",
                "content_pillars": ["Tips"],
                "platforms": ["YouTube", "WhatsApp"],
                "campaign_duration": "7 days",
            }
            r_empty = client.post(
                "/v1/campaigns",
                headers=ws,
                json={"brief": brief, "strategy_md": "# Strat", "instagram_calendar_md": "# Cal", "channels": []},
            )
            self.assertEqual(r_empty.status_code, 400)
            r_bad = client.post(
                "/v1/campaigns",
                headers=ws,
                json={"brief": brief, "strategy_md": "# Strat", "instagram_calendar_md": "# Cal", "channels": ["youtube"]},
            )
            self.assertEqual(r_bad.status_code, 400)
            r_ok = client.post(
                "/v1/campaigns",
                headers=ws,
                json={"brief": brief, "strategy_md": "# Strat", "instagram_calendar_md": "# Cal", "channels": ["instagram"]},
            )
            self.assertEqual(r_ok.status_code, 200)
            self.assertEqual(r_ok.json()["campaign"]["channels"], ["instagram"])


if __name__ == "__main__":
    unittest.main()
