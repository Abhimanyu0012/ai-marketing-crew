"""Regression tests for Phase 5 product quality and reliability fixes."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from starlette.testclient import TestClient

from marketing_crew.analytics import calculate_kpis, ingest_records
from marketing_crew.api import PlatformBackendService, create_starlette_app
from marketing_crew.config import AppConfig
from marketing_crew.repository import LocalJsonRepository
from marketing_crew.studio import build_budget_scenarios

REPO_ROOT = Path(__file__).resolve().parents[1]


class Phase5QualityFixTests(unittest.TestCase):
    def test_non_finite_metric_values_rejected_and_json_safe(self) -> None:
        res = ingest_records([
            {"date": "2026-12-01", "platform": "Meta", "campaign": "Camp A", "spend": "nan", "impressions": "inf", "clicks": 10},
            {"date": "2026-12-02", "platform": "Meta", "campaign": "Camp A", "spend": 100, "impressions": 1000, "clicks": 20},
        ])
        self.assertIsNone(res["error"])
        self.assertIsNone(res["rows"][0]["spend"])
        self.assertIsNone(res["rows"][0]["impressions"])
        self.assertTrue(any("non-numeric" in i.lower() for i in res["issues"]))
        # Must remain strictly JSON-serializable without NaN/Infinity tokens
        encoded = json.dumps(res, allow_nan=False)
        self.assertIn('"mer"', encoded)

    def test_multi_platform_same_date_not_dropped_as_duplicate(self) -> None:
        res = ingest_records([
            {"date": "2026-12-01", "platform": "Instagram", "campaign": "Launch", "device": "mobile", "spend": 500, "impressions": 5000, "clicks": 100, "revenue": 1500},
            {"date": "2026-12-01", "platform": "Google", "campaign": "Launch", "device": "desktop", "spend": 300, "impressions": 3000, "clicks": 90, "revenue": 1200},
            {"date": "2026-12-01", "platform": "Instagram", "campaign": "Launch", "device": "mobile", "spend": 500, "impressions": 5000, "clicks": 100, "revenue": 1500},
        ])
        self.assertEqual(len(res["rows"]), 2)
        self.assertEqual(res["duplicate_count"], 1)
        self.assertEqual(res["summary"]["spend"], 800.0)
        self.assertEqual(res["summary"]["revenue"], 2700.0)
        self.assertEqual(res["summary"]["mer"], res["summary"]["roas"])

    def test_mer_kpi_calculated_and_zero_safe(self) -> None:
        k = calculate_kpis(spend=500, revenue=2000)
        self.assertEqual(k["roas"], 4.0)
        self.assertEqual(k["mer"], 4.0)
        self.assertIsNone(calculate_kpis(spend=0, revenue=100)["mer"])

    def test_studio_budget_rejects_non_finite_values(self) -> None:
        with self.assertRaises(ValueError):
            build_budget_scenarios(float("inf"), ["instagram"])
        with self.assertRaises(ValueError):
            build_budget_scenarios(float("nan"), ["instagram"])

    def test_cpc_cpm_zero_safe_and_dashboard_uses_all_eight_cards(self) -> None:
        k = calculate_kpis(spend=1000, impressions=20000, clicks=250, conversions=20, revenue=5000)
        self.assertEqual(k["cpc"], 4.0)
        self.assertEqual(k["cpm"], 50.0)
        z = calculate_kpis(spend=500, impressions=0, clicks=0, conversions=0, revenue=0)
        self.assertIsNone(z["cpc"])
        self.assertIsNone(z["cpm"])

        js = (REPO_ROOT / "src" / "marketing_crew" / "static" / "demo.js").read_text(encoding="utf-8")
        for needle in ("summary.cpc", "summary.cpm", "summary.cpa", "summary.ctr_pct", "summary.roas ?? summary.mer", "summary.spend", "summary.revenue"):
            self.assertIn(needle, js)

    def test_favicon_served_http_200(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = AppConfig.from_env({"APP_ENV": "test", "STORAGE_DIR": tmp})
            client = TestClient(create_starlette_app(PlatformBackendService(config=cfg, repository=LocalJsonRepository(tmp))))
            res = client.get("/favicon.ico")
            self.assertEqual(res.status_code, 200)
            self.assertIn("image/svg+xml", res.headers["content-type"])
            self.assertIn("AMC", res.text)


if __name__ == "__main__":
    unittest.main()
