"""Unit tests for WBS-8.4 performance benchmarking and EXPLAIN plan analysis."""

from __future__ import annotations

from datetime import date
import unittest

from smart_pantry.benchmark import (
    NFR04_PANTRY_TARGET_P95_MS,
    NFR05_RECIPE_TARGET_P95_MS,
    analyze_explain_rows,
    benchmark_pantry_queries,
    benchmark_recipe_matching_sql,
    measure_callable,
    percentile,
    summarize_latencies,
)
from smart_pantry.core.identifiers import new_uuid7
from smart_pantry.repositories.pantry_repository import PantryRepository
from smart_pantry.repositories.recipe_repository import RecipeRepository


class _ScriptedBenchmarkCursor:
    def __init__(self, conn: "_ScriptedBenchmarkConnection") -> None:
        self.conn = conn
        self._last_sql = ""

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def execute(self, sql: str, params=None):
        self._last_sql = sql.strip()
        self.conn.executed.append((self._last_sql, params))

    def fetchone(self):
        upper = self._last_sql.upper()
        if "SELECT VERSION()" in upper:
            return {"v": "8.4.0"}
        if "FROM USERPREFERENCES" in upper:
            return {"expiry_alert_days": 7}
        if "COUNT(*) AS TOTAL" in upper:
            return {"total": 25}
        if "COUNT(*) AS C" in upper:
            return {"c": 100000}
        return {"user_id": self.conn.user_id.bytes}

    def fetchall(self):
        upper = self._last_sql.upper()
        if upper.startswith("EXPLAIN "):
            return [
                {
                    "id": 1,
                    "select_type": "SIMPLE",
                    "table": "p",
                    "type": "ref",
                    "possible_keys": "idx_pantry_user_expiration",
                    "key": "idx_pantry_user_expiration",
                    "rows": 42,
                    "Extra": "Using index condition",
                }
            ]
        return []


class _ScriptedBenchmarkConnection:
    def __init__(self, user_id) -> None:
        self.user_id = user_id
        self.executed: list[tuple[str, object]] = []

    def cursor(self):
        return _ScriptedBenchmarkCursor(self)


class BenchmarkMetricsAndPlanTests(unittest.TestCase):
    def test_percentile_and_latency_summary_thresholds(self):
        samples = [float(i) for i in range(1, 101)]
        self.assertAlmostEqual(percentile(samples, 50.0), 50.5)
        self.assertAlmostEqual(percentile(samples, 95.0), 95.05)
        self.assertAlmostEqual(percentile(samples, 99.0), 99.01)

        passing = summarize_latencies(
            "Pantry search", samples, warmup_count=10, target_p95_ms=NFR04_PANTRY_TARGET_P95_MS
        )
        self.assertTrue(passing.passed)
        self.assertEqual(passing.request_count, 100)
        self.assertEqual(passing.warmup_count, 10)

        failing = summarize_latencies(
            "Slow query", [600.0] * 100, warmup_count=5, target_p95_ms=NFR04_PANTRY_TARGET_P95_MS
        )
        self.assertFalse(failing.passed)

    def test_measure_callable_runs_warmup_and_measured_iterations(self):
        calls: list[int] = []
        clock = iter([0.0, 0.010, 0.020, 0.045, 0.050, 0.060])
        summary = measure_callable(
            "Synthetic",
            lambda i: calls.append(i),
            warmup=2,
            requests=3,
            target_p95_ms=50.0,
            timer=lambda: next(clock),
        )
        self.assertEqual(len(calls), 5)
        self.assertEqual(summary.request_count, 3)
        self.assertEqual(summary.warmup_count, 2)
        self.assertAlmostEqual(summary.min_ms, 10.0)
        self.assertAlmostEqual(summary.max_ms, 25.0)
        self.assertTrue(summary.passed)

    def test_explain_analyzer_flags_full_scans_on_fact_tables(self):
        indexed = analyze_explain_rows(
            "Indexed query",
            [
                {
                    "id": 1,
                    "select_type": "SIMPLE",
                    "table": "PantryItems",
                    "type": "ref",
                    "possible_keys": "idx_pantry_user_expiration",
                    "key": "idx_pantry_user_expiration",
                    "rows": 35,
                    "Extra": "Using where",
                }
            ],
        )
        self.assertEqual(indexed.warnings, [])

        full_scan = analyze_explain_rows(
            "Unindexed query",
            [
                {
                    "id": 1,
                    "select_type": "SIMPLE",
                    "table": "PantryItems",
                    "type": "ALL",
                    "possible_keys": None,
                    "key": None,
                    "rows": 100000,
                    "Extra": "Using where",
                }
            ],
        )
        self.assertEqual(len(full_scan.warnings), 1)
        self.assertIn("Full table scan", full_scan.warnings[0])

    def test_deferred_join_and_q03_sql_shapes_are_parameterized(self):
        uid = new_uuid7()
        repo = PantryRepository()
        _count_sql, _count_params, data_sql, data_params, _ = repo.build_list_queries(
            uid, status="expiring", reference_date=date(2026, 12, 1), page=1, per_page=25
        )
        self.assertIn(") page_ids", data_sql)
        self.assertIn("p.user_id = %s", data_sql)
        self.assertIn(uid.bytes, data_params)

        _count_sql, _count_params, match_sql, match_params = (
            RecipeRepository.build_match_queries(
                user_id=uid, servings=2, expiry_alert_days=7,
                reference_date=date(2026, 12, 1), limit=20, offset=20,
            )
        )
        self.assertEqual(match_sql.count("%s"), len(match_params))
        self.assertEqual(match_params[-2:], (20, 40))
        self.assertIn(uid.bytes, match_params)

    def test_pantry_and_recipe_benchmarks_produce_markdown_reports(self):
        uid = new_uuid7()
        conn = _ScriptedBenchmarkConnection(uid)

        pantry_report = benchmark_pantry_queries(
            conn,
            user_id=uid,
            reference_date=date(2026, 12, 1),
            warmup=2,
            requests=5,
            target_p95_ms=NFR04_PANTRY_TARGET_P95_MS,
        )
        self.assertTrue(pantry_report.all_passed)
        self.assertEqual(len(pantry_report.summaries), 3)
        self.assertEqual(len(pantry_report.explain_reports), 3)
        md = pantry_report.format_markdown()
        self.assertIn("NFR-04", md)
        self.assertIn("Q-01 Usable Inventory Aggregation", md)
        self.assertIn("PASS", md)

        recipe_report = benchmark_recipe_matching_sql(
            conn,
            user_id=uid,
            reference_date=date(2026, 12, 1),
            warmup=2,
            requests=5,
            target_p95_ms=NFR05_RECIPE_TARGET_P95_MS,
        )
        self.assertTrue(recipe_report.all_passed)
        self.assertEqual(len(recipe_report.summaries), 1)
        self.assertIn("NFR-05", recipe_report.format_markdown())
        # The benchmark must time the SQL the application runs, not a copy of it.
        page_sql = RecipeRepository.build_match_queries(
            user_id=uid, servings=2, expiry_alert_days=7, limit=20, offset=0
        )[2].strip()
        executed = [sql for sql, _params in conn.executed]
        self.assertEqual(executed.count(page_sql), 7)
        self.assertIn(f"EXPLAIN {page_sql}", [" ".join(s.split(None, 1)) for s in executed])


if __name__ == "__main__":
    unittest.main()
