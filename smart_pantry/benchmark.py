"""Performance benchmarking and MySQL EXPLAIN query-plan analyzer (WBS-8.4; NFR-04, NFR-05).

Measures:
  - NFR-04: Pantry search, expiration, and Q-01 aggregation queries over 100 warmed
    requests on the 100,000-row pantry fixture (target: p95 < 500 ms).
  - NFR-05: Paginated Q-03 recipe matching over 100 warmed requests on the 200-recipe
    / 50,000-line fixture (target: p95 < 1000 ms).

Also captures MySQL EXPLAIN plans so index usage and query-tuning evidence can be
recorded directly in release documentation.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
import math
import platform
import time
from typing import Callable
import uuid

from smart_pantry.core.identifiers import uuid_from_db
from smart_pantry.repositories.pantry_repository import PantryRepository
from smart_pantry.repositories.recipe_repository import RecipeRepository
from smart_pantry.seed_generator import DEFAULT_REFERENCE_DATE


NFR04_PANTRY_TARGET_P95_MS = 500.0
NFR05_RECIPE_TARGET_P95_MS = 1000.0


@dataclass(frozen=True)
class LatencySummary:
    name: str
    request_count: int
    warmup_count: int
    target_p95_ms: float
    min_ms: float
    p50_ms: float
    p95_ms: float
    p99_ms: float
    max_ms: float
    mean_ms: float

    @property
    def passed(self) -> bool:
        return self.p95_ms < self.target_p95_ms


@dataclass(frozen=True)
class ExplainPlanRow:
    id: int | None
    select_type: str
    table: str
    access_type: str
    possible_keys: str
    key: str
    rows: int | None
    extra: str


@dataclass(frozen=True)
class ExplainReport:
    query_name: str
    rows: list[ExplainPlanRow]
    warnings: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class BenchmarkSuiteReport:
    title: str
    environment: dict[str, str]
    dataset_counts: dict[str, int]
    summaries: list[LatencySummary]
    explain_reports: list[ExplainReport]

    @property
    def all_passed(self) -> bool:
        return all(summary.passed for summary in self.summaries)

    def format_markdown(self) -> str:
        lines: list[str] = [
            f"# {self.title}",
            "",
            "## Environment",
            "",
        ]
        for key, value in self.environment.items():
            lines.append(f"- **{key}**: {value}")

        if self.dataset_counts:
            lines.extend(["", "## Dataset Row Counts", "", "| Table | Rows |", "| --- | ---: |"])
            for table, count in self.dataset_counts.items():
                lines.append(f"| {table} | {count:,} |")

        if self.summaries:
            lines.extend(
                [
                    "",
                    "## Latency Results",
                    "",
                    "| Workload | Warmup | Samples | Min (ms) | p50 (ms) | p95 (ms) | p99 (ms) | Max (ms) | Target p95 | Status |",
                    "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |",
                ]
            )
            for s in self.summaries:
                status = "PASS" if s.passed else "FAIL"
                lines.append(
                    f"| {s.name} | {s.warmup_count} | {s.request_count} | "
                    f"{s.min_ms:.2f} | {s.p50_ms:.2f} | {s.p95_ms:.2f} | {s.p99_ms:.2f} | "
                    f"{s.max_ms:.2f} | < {s.target_p95_ms:.0f} ms | {status} |"
                )

        if self.explain_reports:
            lines.extend(["", "## MySQL EXPLAIN Plans"])
            for report in self.explain_reports:
                lines.extend(
                    [
                        "",
                        f"### {report.query_name}",
                        "",
                        "| id | select_type | table | type | key | rows | Extra |",
                        "| ---: | --- | --- | --- | --- | ---: | --- |",
                    ]
                )
                for row in report.rows:
                    lines.append(
                        f"| {row.id if row.id is not None else ''} | {row.select_type} | "
                        f"{row.table} | {row.access_type} | {row.key or '—'} | "
                        f"{row.rows if row.rows is not None else ''} | {row.extra} |"
                    )
                for warning in report.warnings:
                    lines.append(f"- Warning: {warning}")

        return "\n".join(lines) + "\n"


def percentile(samples: list[float], pct: float) -> float:
    """Compute a deterministic percentile (0..100) using nearest-rank interpolation."""
    if not samples:
        raise ValueError("Cannot compute percentile of an empty sample list.")
    if pct <= 0:
        return min(samples)
    if pct >= 100:
        return max(samples)
    ordered = sorted(samples)
    rank = (pct / 100.0) * (len(ordered) - 1)
    lower = math.floor(rank)
    upper = math.ceil(rank)
    if lower == upper:
        return ordered[lower]
    weight = rank - lower
    return ordered[lower] * (1.0 - weight) + ordered[upper] * weight


def summarize_latencies(
    name: str,
    samples_ms: list[float],
    *,
    warmup_count: int,
    target_p95_ms: float,
) -> LatencySummary:
    if not samples_ms:
        raise ValueError("samples_ms must contain at least one latency measurement.")
    ordered = sorted(samples_ms)
    return LatencySummary(
        name=name,
        request_count=len(ordered),
        warmup_count=warmup_count,
        target_p95_ms=target_p95_ms,
        min_ms=ordered[0],
        p50_ms=percentile(ordered, 50.0),
        p95_ms=percentile(ordered, 95.0),
        p99_ms=percentile(ordered, 99.0),
        max_ms=ordered[-1],
        mean_ms=sum(ordered) / len(ordered),
    )


def measure_callable(
    name: str,
    fn: Callable[[int], object],
    *,
    warmup: int = 10,
    requests: int = 100,
    target_p95_ms: float,
    timer: Callable[[], float] = time.perf_counter,
) -> LatencySummary:
    """Run warm-up iterations followed by timed requests and return latency statistics."""
    for idx in range(max(0, warmup)):
        fn(idx)
    samples_ms: list[float] = []
    for idx in range(max(1, requests)):
        start = timer()
        fn(idx)
        elapsed_ms = (timer() - start) * 1000.0
        samples_ms.append(elapsed_ms)
    return summarize_latencies(
        name,
        samples_ms,
        warmup_count=max(0, warmup),
        target_p95_ms=target_p95_ms,
    )


def _recipe_match_arguments(
    user_id: uuid.UUID,
    *,
    reference_date: date,
    expiry_alert_days: int,
    page: int = 1,
    per_page: int = 20,
) -> tuple[str, tuple[object, ...]]:
    """Build parameterized Milestone 2 Q-03 CTE query for NFR-05 paginated matching benchmark."""
    alert_cutoff = reference_date.fromordinal(reference_date.toordinal() + max(0, expiry_alert_days))
    offset = (max(1, page) - 1) * max(1, min(100, per_page))
    sql = """
        WITH usable_stock AS (
            SELECT
                agg.ingredient_id,
                du.measurement_type,
                SUM(agg.usable_qty_raw * u.base_multiplier) AS usable_base_qty,
                SUM(agg.expiring_qty_raw * u.base_multiplier) AS expiring_base_qty
            FROM (
                SELECT
                    p.ingredient_id,
                    p.unit_id,
                    SUM(p.remaining_quantity) AS usable_qty_raw,
                    SUM(CASE
                        WHEN p.expiration_date IS NOT NULL
                         AND p.expiration_date >= %s
                         AND p.expiration_date <= %s
                        THEN p.remaining_quantity
                        ELSE 0 END) AS expiring_qty_raw
                FROM PantryItems p
                WHERE p.user_id = %s
                  AND p.remaining_quantity > 0
                  AND (p.expiration_date IS NULL OR p.expiration_date >= %s)
                GROUP BY p.ingredient_id, p.unit_id
            ) agg
            INNER JOIN Ingredients i ON i.ingredient_id = agg.ingredient_id
            INNER JOIN Units u ON u.unit_id = agg.unit_id
            INNER JOIN Units du ON du.unit_id = i.default_unit_id
            WHERE u.measurement_type = du.measurement_type
            GROUP BY agg.ingredient_id, du.measurement_type
        ),
        visible_recipes AS (
            SELECT r.recipe_id, r.title, r.base_servings, r.prep_time_in_minutes
            FROM Recipes r
            WHERE (r.status = 'published' OR r.author_id = %s)
              AND NOT EXISTS (
                  SELECT 1
                  FROM UserDietaryTags udt
                  WHERE udt.user_id = %s
                    AND NOT EXISTS (
                        SELECT 1
                        FROM RecipeDietaryTags rdt
                        WHERE rdt.recipe_id = r.recipe_id
                          AND rdt.tag_id = udt.tag_id
                    )
              )
        ),
        recipe_line_eval AS (
            SELECT
                ri.recipe_id,
                COUNT(*) AS total_lines,
                SUM(CASE
                    WHEN COALESCE(us.usable_base_qty, 0) >= (ri.required_quantity * ru.base_multiplier)
                    THEN 1 ELSE 0 END) AS matched_lines,
                SUM(CASE
                    WHEN COALESCE(us.expiring_base_qty, 0) > 0
                    THEN 1 ELSE 0 END) AS expiring_lines_used
            FROM RecipeIngredients ri
            INNER JOIN Units ru ON ru.unit_id = ri.unit_id
            LEFT JOIN usable_stock us
              ON us.ingredient_id = ri.ingredient_id
             AND us.measurement_type = ru.measurement_type
            GROUP BY ri.recipe_id
        )
        SELECT
            vr.recipe_id,
            vr.title,
            vr.prep_time_in_minutes,
            rle.total_lines,
            rle.matched_lines,
            (rle.total_lines - rle.matched_lines) AS missing_lines,
            rle.expiring_lines_used,
            CASE WHEN rle.total_lines > 0 AND rle.matched_lines = rle.total_lines THEN 1 ELSE 0 END AS is_full_match
        FROM recipe_line_eval rle
        INNER JOIN visible_recipes vr ON vr.recipe_id = rle.recipe_id
        ORDER BY
            is_full_match DESC,
            rle.expiring_lines_used DESC,
            missing_lines ASC,
            vr.title ASC
        LIMIT %s OFFSET %s
    """
    return {
        "user_id": user_id,
        "servings": 2,
        "expiry_alert_days": expiry_alert_days,
        "reference_date": reference_date,
        "limit": per_page,
        "offset": (page - 1) * per_page,
    }


def analyze_explain_rows(query_name: str, raw_rows: list[dict]) -> ExplainReport:
    """Parse MySQL EXPLAIN dict rows and flag full table scans on large fact tables."""
    plan_rows: list[ExplainPlanRow] = []
    warnings: list[str] = []
    large_tables = {"pantryitems", "recipeingredients", "consumptionitems", "shoppinglistitems"}

    for row in raw_rows:
        table = str(row.get("table") or "")
        access_type = str(row.get("type") or "")
        key = str(row.get("key") or "")
        extra = str(row.get("Extra") or "")
        est_rows = int(row["rows"]) if row.get("rows") is not None else None
        plan_rows.append(
            ExplainPlanRow(
                id=int(row["id"]) if row.get("id") is not None else None,
                select_type=str(row.get("select_type") or ""),
                table=table,
                access_type=access_type,
                possible_keys=str(row.get("possible_keys") or ""),
                key=key,
                rows=est_rows,
                extra=extra,
            )
        )
        if table.lower() in large_tables and access_type.upper() == "ALL":
            warnings.append(
                f"Full table scan (type=ALL) detected on {table}; consider reviewing index predicates."
            )

    return ExplainReport(query_name=query_name, rows=plan_rows, warnings=warnings)


def run_explain(connection, query_name: str, sql: str, params: tuple[object, ...]) -> ExplainReport:
    with connection.cursor() as cursor:
        cursor.execute(f"EXPLAIN {sql}", params)
        raw_rows = list(cursor.fetchall())
    return analyze_explain_rows(query_name, raw_rows)


def _select_busiest_pantry_user(connection) -> uuid.UUID:
    with connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT user_id
            FROM PantryItems
            GROUP BY user_id
            ORDER BY COUNT(*) DESC
            LIMIT 1
            """
        )
        row = cursor.fetchone()
    if not row:
        raise RuntimeError("No PantryItems rows found. Run `python manage.py seed` first.")
    return uuid_from_db(bytes(row["user_id"]))


def _collect_dataset_counts(connection) -> dict[str, int]:
    counts: dict[str, int] = {}
    with connection.cursor() as cursor:
        for table in ("Users", "Ingredients", "PantryItems", "Recipes", "RecipeIngredients"):
            cursor.execute(f"SELECT COUNT(*) AS c FROM {table}")
            counts[table] = int((cursor.fetchone() or {}).get("c", 0))
    return counts


def _collect_environment(connection) -> dict[str, str]:
    mysql_version = "unknown"
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT VERSION() AS v")
            row = cursor.fetchone()
            if row and row.get("v"):
                mysql_version = str(row["v"])
    except Exception:
        pass
    return {
        "Python": platform.python_version(),
        "Platform": platform.platform(),
        "MySQL": mysql_version,
    }


def explain_pantry_and_matching_queries(
    connection,
    *,
    user_id: uuid.UUID | None = None,
    reference_date: date = DEFAULT_REFERENCE_DATE,
) -> list[ExplainReport]:
    """Run EXPLAIN for key pantry list, Q-01 aggregation, and Q-03 matching queries."""
    target_user = user_id or _select_busiest_pantry_user(connection)
    repo = PantryRepository()
    alert_days = repo.get_user_expiry_alert_days(connection, target_user)

    reports: list[ExplainReport] = []

    _count_sql, _count_params, exp_data_sql, exp_data_params, _ = repo.build_list_queries(
        target_user,
        status="expiring",
        sort="expiry_asc",
        reference_date=reference_date,
        expiry_alert_days=alert_days,
        page=1,
        per_page=25,
    )
    reports.append(
        run_explain(connection, "Pantry Expiring Lots (Deferred Join)", exp_data_sql, exp_data_params)
    )

    _count_sql2, _count_params2, search_sql, search_params, _ = repo.build_list_queries(
        target_user,
        query="a",
        location="Fridge",
        sort="expiry_asc",
        reference_date=reference_date,
        expiry_alert_days=alert_days,
        page=1,
        per_page=25,
    )
    reports.append(
        run_explain(connection, "Pantry Search + Location Filter", search_sql, search_params)
    )

    agg_sql, agg_params = repo.build_aggregation_query(
        target_user,
        reference_date=reference_date,
        expiry_alert_days=alert_days,
    )
    reports.append(
        run_explain(connection, "Q-01 Usable Inventory Aggregation", agg_sql, agg_params)
    )

    _, _, match_sql, match_params = RecipeRepository.build_match_queries(
        **_recipe_match_arguments(
            target_user, reference_date=reference_date, expiry_alert_days=alert_days
        )
    )
    reports.append(
        run_explain(connection, "Q-03 Paginated Recipe Matching", match_sql, match_params)
    )

    return reports


def benchmark_pantry_queries(
    connection,
    *,
    user_id: uuid.UUID | None = None,
    reference_date: date = DEFAULT_REFERENCE_DATE,
    warmup: int = 10,
    requests: int = 100,
    target_p95_ms: float = NFR04_PANTRY_TARGET_P95_MS,
) -> BenchmarkSuiteReport:
    """Measure NFR-04 pantry search, expiration, and Q-01 aggregation p95 latency."""
    target_user = user_id or _select_busiest_pantry_user(connection)
    repo = PantryRepository()
    alert_days = repo.get_user_expiry_alert_days(connection, target_user)
    search_terms = ("a", "e", "o", "i", "Milk")

    expiring_summary = measure_callable(
        "Pantry expiring lots (paginated)",
        lambda _i: repo.list_for_user(
            connection,
            target_user,
            status="expiring",
            sort="expiry_asc",
            reference_date=reference_date,
            expiry_alert_days=alert_days,
            page=1,
            per_page=25,
        ),
        warmup=warmup,
        requests=requests,
        target_p95_ms=target_p95_ms,
    )
    search_summary = measure_callable(
        "Pantry search & location filter",
        lambda i: repo.list_for_user(
            connection,
            target_user,
            query=search_terms[i % len(search_terms)],
            sort="expiry_asc",
            reference_date=reference_date,
            expiry_alert_days=alert_days,
            page=1,
            per_page=25,
        ),
        warmup=warmup,
        requests=requests,
        target_p95_ms=target_p95_ms,
    )
    aggregation_summary = measure_callable(
        "Q-01 usable inventory aggregation",
        lambda _i: repo.aggregate_usable_inventory(
            connection,
            target_user,
            reference_date=reference_date,
            expiry_alert_days=alert_days,
        ),
        warmup=warmup,
        requests=requests,
        target_p95_ms=target_p95_ms,
    )

    explain_reports = explain_pantry_and_matching_queries(
        connection, user_id=target_user, reference_date=reference_date
    )[:3]

    return BenchmarkSuiteReport(
        title="Smart Pantry Inventory Performance Report (NFR-04)",
        environment=_collect_environment(connection),
        dataset_counts=_collect_dataset_counts(connection),
        summaries=[expiring_summary, search_summary, aggregation_summary],
        explain_reports=explain_reports,
    )


def benchmark_recipe_matching_sql(
    connection,
    *,
    user_id: uuid.UUID | None = None,
    reference_date: date = DEFAULT_REFERENCE_DATE,
    warmup: int = 10,
    requests: int = 100,
    target_p95_ms: float = NFR05_RECIPE_TARGET_P95_MS,
) -> BenchmarkSuiteReport:
    """Measure NFR-05 paginated Q-03 recipe-matching p95 latency."""
    target_user = user_id or _select_busiest_pantry_user(connection)
    repo = PantryRepository()
    alert_days = repo.get_user_expiry_alert_days(connection, target_user)

    def _run_match(idx: int):
        return RecipeRepository.match_pantry(
            connection,
            **_recipe_match_arguments(
                target_user,
                reference_date=reference_date,
                expiry_alert_days=alert_days,
                page=(idx % 5) + 1,
            ),
        )

    match_summary = measure_callable(
        "Q-03 paginated recipe matching",
        _run_match,
        warmup=warmup,
        requests=requests,
        target_p95_ms=target_p95_ms,
    )
    _, _, match_sql, match_params = RecipeRepository.build_match_queries(
        **_recipe_match_arguments(
            target_user, reference_date=reference_date, expiry_alert_days=alert_days
        )
    )
    explain_report = run_explain(
        connection, "Q-03 Paginated Recipe Matching", match_sql, match_params
    )

    return BenchmarkSuiteReport(
        title="Smart Pantry Recipe Matching Performance Report (NFR-05)",
        environment=_collect_environment(connection),
        dataset_counts=_collect_dataset_counts(connection),
        summaries=[match_summary],
        explain_reports=[explain_report],
    )
