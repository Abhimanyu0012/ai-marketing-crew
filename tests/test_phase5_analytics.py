"""Dedicated Phase 5 tests for Marketing Analytics and Optimization Engine."""

from __future__ import annotations

import json
import unittest

from marketing_crew.analytics import (
    analyze_budget_utilization,
    analyze_trends,
    calculate_kpis,
    compare_against_targets,
    compare_campaigns,
    compare_periods,
    detect_anomalies,
    ingest_json_records,
    parse_analytics_csv,
)


class Phase5AnalyticsTests(unittest.TestCase):
    def test_all_kpi_formulas_and_zero_denominators(self) -> None:
        k = calculate_kpis(
            spend=1000,
            impressions=20000,
            reach=10000,
            clicks=400,
            conversions=20,
            revenue=5000,
            orders=10,
            leads=25,
            engagements=600,
        )
        self.assertEqual(k["ctr_pct"], 2.0)
        self.assertEqual(k["cpc"], 2.5)
        self.assertEqual(k["cpm"], 50.0)
        self.assertEqual(k["cpa"], 50.0)
        self.assertEqual(k["conversion_rate_pct"], 5.0)
        self.assertEqual(k["roas"], 5.0)
        self.assertEqual(k["cpl"], 40.0)
        self.assertEqual(k["aov"], 500.0)
        self.assertEqual(k["frequency"], 2.0)
        self.assertEqual(k["engagement_rate_pct"], 3.0)

        z = calculate_kpis(spend=0, impressions=0, reach=0, clicks=0, conversions=0, revenue=0, orders=0, leads=0)
        self.assertIsNone(z["ctr_pct"])
        self.assertIsNone(z["cpc"])
        self.assertIsNone(z["roas"])
        self.assertIsNone(z["frequency"])

    def test_csv_and_json_ingestion_and_data_quality(self) -> None:
        csv_text = """Date,Campaign Name,Currency,Attribution Window,Timezone,Impressions,Clicks,Spend,Conversions,Revenue
2026-12-01,Camp A,INR,7d_click,IST,2000,10,500,0,0
2026-12-01,Camp A,INR,7d_click,IST,2000,10,500,0,0
2026-12-02,Camp B,USD,1d_view,UTC,1000,5,-20,1,100
"""
        res = parse_analytics_csv(csv_text)
        self.assertIsNone(res["error"])
        self.assertTrue(any("duplicate" in i.lower() for i in res["issues"]))
        self.assertTrue(any("negative" in i.lower() for i in res["issues"]))
        self.assertTrue(any("currency mismatch" in i.lower() for i in res["issues"]))
        self.assertTrue(any("attribution windows" in i.lower() for i in res["issues"]))
        self.assertTrue(any("time zones" in i.lower() for i in res["issues"]))

        payload = json.dumps([{"date": "2026-12-01", "campaign": "JsonCamp", "currency": "INR", "impressions": 1000, "clicks": 20, "spend": 100}])
        jres = ingest_json_records(payload)
        self.assertIsNone(jres["error"])
        self.assertEqual(jres["summary"]["ctr_pct"], 2.0)

        self.assertIsNotNone(ingest_json_records("{bad")["error"])
        self.assertIsNotNone(parse_analytics_csv("")["error"])

    def test_comparisons_trends_budget_and_targets(self) -> None:
        p1 = [{"date": "2026-12-01", "campaign": "A", "currency": "INR", "spend": 100, "impressions": 1000, "clicks": 20, "conversions": 2, "revenue": 400}]
        p2 = [{"date": "2026-12-08", "campaign": "A", "currency": "INR", "spend": 150, "impressions": 1500, "clicks": 40, "conversions": 4, "revenue": 800}]
        comp = compare_periods(p1, p2)
        self.assertTrue(comp["compatible"])
        self.assertEqual(comp["deltas"]["spend"], 50.0)

        bad_cur = [{"date": "2026-12-08", "campaign": "A", "currency": "USD", "spend": 10}]
        self.assertFalse(compare_periods(p1, bad_cur)["compatible"])

        camps = compare_campaigns(p1 + [{"date": "2026-12-01", "campaign": "B", "currency": "INR", "spend": 200}])
        self.assertIn("A", camps)
        self.assertIn("B", camps)

        self.assertEqual(analyze_trends(p1, metric="spend")["direction"], "insufficient_data")
        trend = analyze_trends(
            [{"date": "2026-12-01", "spend": 10}, {"date": "2026-12-02", "spend": 20}, {"date": "2026-12-03", "spend": 30}],
            metric="spend",
        )
        self.assertEqual(trend["direction"], "rising")

        self.assertEqual(analyze_budget_utilization(900, 1000)["status"], "on_track")
        self.assertEqual(analyze_budget_utilization(1100, 1000)["status"], "over_budget")
        self.assertIsNone(analyze_budget_utilization(100, 0)["utilization_pct"])

        self.assertTrue(compare_against_targets({"ctr_pct": 2.0}, {"ctr_pct": 1.5})["ctr_pct"]["met"])

    def test_anomaly_detection_and_recommendation_uncertainty(self) -> None:
        rows = [
            {"campaign": "A", "date": "2026-12-01", "cpc": 10.0},
            {"campaign": "A", "date": "2026-12-02", "cpc": 10.0},
            {"campaign": "A", "date": "2026-12-03", "cpc": 10.0},
            {"campaign": "A", "date": "2026-12-04", "cpc": 10.0},
            {"campaign": "A", "date": "2026-12-05", "cpc": 10.0},
            {"campaign": "A", "date": "2026-12-06", "cpc": 50.0},
        ]
        anoms = detect_anomalies(rows, metric="cpc", z_threshold=2.0)
        self.assertEqual(len(anoms), 1)
        self.assertEqual(anoms[0]["date"], "2026-12-06")

        csv_low = "Date,Campaign,Impressions,Clicks,Spend,Conversions,Revenue\n2026-12-01,Low,300,1,200,0,0"
        res = parse_analytics_csv(csv_low)
        recs = res["structured_recommendations"]
        self.assertTrue(len(recs) >= 1)
        self.assertTrue(recs[0]["requires_human_review"])
        self.assertEqual(recs[0]["confidence"], "insufficient_data")
        self.assertIn("Hypothesis only", recs[0]["expected_impact_hypothesis"])


if __name__ == "__main__":
    unittest.main()
