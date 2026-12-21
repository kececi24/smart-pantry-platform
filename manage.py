"""Project maintenance, deterministic seeding, and development server commands.

Examples:
    python manage.py db status
    python manage.py db upgrade
    python manage.py db downgrade
    python manage.py db verify
    python manage.py seed verify-dry-run
    python manage.py seed functional --reset
    python manage.py seed benchmark-pantry --rows 100000
    python manage.py seed benchmark-recipes --lines 50000
    python manage.py benchmark pantry --requests 100 --warmup 10
    python manage.py benchmark recipes --requests 100 --warmup 10
    python manage.py benchmark explain
    python manage.py run
"""

from __future__ import annotations

import argparse
from datetime import date
from pathlib import Path
import sys

from smart_pantry import create_app
from smart_pantry.benchmark import (
    BenchmarkSuiteReport,
    NFR04_PANTRY_TARGET_P95_MS,
    NFR05_RECIPE_TARGET_P95_MS,
    benchmark_pantry_queries,
    benchmark_recipe_matching_sql,
    explain_pantry_and_matching_queries,
)
from smart_pantry.config import Config
from smart_pantry.core.database import connect_from_config
from smart_pantry.core.migration_runner import (
    applied_versions,
    discover_migrations,
    downgrade_one,
    upgrade,
)
from smart_pantry.seed_generator import (
    DEFAULT_REFERENCE_DATE,
    DEFAULT_SEED,
    generate_functional_dataset,
    load_extended_dataset,
    load_functional_dataset,
    load_pantry_benchmark,
    load_recipe_benchmark,
    validate_dataset_integrity,
)


ROOT = Path(__file__).resolve().parent
MIGRATIONS = ROOT / "migrations"
EXPECTED_DOMAIN_TABLES = {
    "users",
    "userpreferences",
    "units",
    "ingredients",
    "pantryitems",
    "recipes",
    "dietarytags",
    "shoppinglists",
    "consumptionevents",
    "recipeingredients",
    "shoppinglistitems",
    "consumptionitems",
    "userdietarytags",
    "recipedietarytags",
    "feedposts",
    "feedpostimages",
    "feedpostlikes",
    "feedpostcomments",
    "allergens",
    "ingredientallergens",
    "ingredientdietarytags",
    "userfollows",
    "savedrecipes",
    "feedpostbookmarks",
}


def require_supported_mysql(connection) -> str:
    with connection.cursor() as cursor:
        cursor.execute("SELECT VERSION() AS mysql_version")
        version = str(cursor.fetchone()["mysql_version"])
    if "mariadb" in version.lower():
        raise RuntimeError("This project requires MySQL; MariaDB is not supported.")
    numeric = version.split("-", 1)[0].split(".")
    try:
        version_tuple = tuple(int(part) for part in numeric[:3])
    except ValueError as exc:
        raise RuntimeError(f"Could not interpret MySQL version: {version}") from exc
    if version_tuple < (8, 0, 16):
        raise RuntimeError(
            f"MySQL 8.0.16 or newer is required; connected to {version}."
        )
    return version


def config_mapping() -> dict[str, object]:
    return {
        "DB_HOST": Config.DB_HOST,
        "DB_PORT": Config.DB_PORT,
        "DB_NAME": Config.DB_NAME,
        "DB_USER": Config.DB_USER,
        "DB_PASSWORD": Config.DB_PASSWORD,
        "DB_CONNECT_TIMEOUT": Config.DB_CONNECT_TIMEOUT,
    }


def verify(connection) -> bool:
    version = require_supported_mysql(connection)
    with connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT LOWER(table_name) AS table_name
            FROM information_schema.tables
            WHERE table_schema = %s
            """,
            (Config.DB_NAME,),
        )
        present = {row["table_name"] for row in cursor.fetchall()}
        cursor.execute(
            """
            SELECT COUNT(*) AS count
            FROM information_schema.referential_constraints
            WHERE constraint_schema = %s
            """,
            (Config.DB_NAME,),
        )
        foreign_keys = int(cursor.fetchone()["count"])
        cursor.execute(
            """
            SELECT COUNT(*) AS count
            FROM information_schema.check_constraints
            WHERE constraint_schema = %s
            """,
            (Config.DB_NAME,),
        )
        checks = int(cursor.fetchone()["count"])

    missing = EXPECTED_DOMAIN_TABLES - present
    print(f"MySQL version: {version}")
    print(
        f"Domain tables: {len(EXPECTED_DOMAIN_TABLES - missing)}/{len(EXPECTED_DOMAIN_TABLES)}"
    )
    print(f"Foreign keys: {foreign_keys}")
    print(f"Check constraints: {checks}")
    if missing:
        print("Missing tables: " + ", ".join(sorted(missing)), file=sys.stderr)
        return False
    return True


def _run_db_command(action: str) -> int:
    migrations = discover_migrations(MIGRATIONS)
    connection = connect_from_config(config_mapping())
    try:
        require_supported_mysql(connection)
        if action == "status":
            applied = applied_versions(connection)
            for migration in migrations:
                state = "applied" if migration.version in applied else "pending"
                print(f"{migration.version:03d} {migration.name}: {state}")
        elif action == "upgrade":
            completed = upgrade(connection, migrations)
            if not completed:
                print("Database is already up to date.")
            for migration in completed:
                print(f"Applied {migration.version:03d} {migration.name}")
        elif action == "downgrade":
            migration = downgrade_one(connection, migrations)
            if migration is None:
                print("No applied migration to downgrade.")
            else:
                print(f"Reverted {migration.version:03d} {migration.name}")
        elif action == "verify":
            return 0 if verify(connection) else 1
    finally:
        connection.close()
    return 0


def _run_seed_command(args: argparse.Namespace) -> int:
    ref_date = date.fromisoformat(args.reference_date)
    if args.action == "verify-dry-run":
        dataset = generate_functional_dataset(
            seed=args.seed,
            reference_date=ref_date,
            hash_passwords=False,
        )
        issues = validate_dataset_integrity(dataset)
        for table_name, count in dataset.counts().items():
            print(f"{table_name}: {count}")
        if issues:
            for issue in issues[:20]:
                print(f"INTEGRITY ERROR: {issue}", file=sys.stderr)
            return 1
        print("Integrity verification passed (0 issues).")
        return 0

    connection = connect_from_config(config_mapping())
    try:
        require_supported_mysql(connection)
        if args.action == "functional":
            dataset = generate_functional_dataset(
                seed=args.seed,
                reference_date=ref_date,
                hash_passwords=True,
            )
            counts = load_functional_dataset(connection, dataset, reset=args.reset)
            for table_name, count in counts.items():
                print(f"Loaded {table_name}: {count}")
        elif args.action == "benchmark-pantry":
            inserted = load_pantry_benchmark(
                connection,
                seed=args.seed,
                reference_date=ref_date,
                total_rows=args.rows,
            )
            print(f"Loaded benchmark PantryItems rows: {inserted}")
        elif args.action == "benchmark-recipes":
            recipes_count, lines_count = load_recipe_benchmark(
                connection,
                seed=args.seed,
                reference_date=ref_date,
                total_lines=args.lines,
                lines_per_recipe=args.lines_per_recipe,
            )
            print(
                f"Loaded benchmark Recipes: {recipes_count}, RecipeIngredients: {lines_count}"
            )
        elif args.action == "extended":
            counts = load_extended_dataset(
                connection,
                seed=args.seed,
                reference_date=ref_date,
            )
            for table_name, count in counts.items():
                print(f"Loaded {table_name}: {count}")
    finally:
        connection.close()
    return 0


def _run_benchmark_command(args: argparse.Namespace) -> int:
    ref_date = date.fromisoformat(args.reference_date)
    connection = connect_from_config(config_mapping())
    try:
        require_supported_mysql(connection)
        if args.action == "explain":
            reports = explain_pantry_and_matching_queries(
                connection, reference_date=ref_date
            )
            suite = BenchmarkSuiteReport(
                title="Smart Pantry Query Plan Inspection (EXPLAIN)",
                environment={},
                dataset_counts={},
                summaries=[],
                explain_reports=reports,
            )
        elif args.action == "pantry":
            suite = benchmark_pantry_queries(
                connection,
                reference_date=ref_date,
                warmup=args.warmup,
                requests=args.requests,
                target_p95_ms=NFR04_PANTRY_TARGET_P95_MS,
            )
        elif args.action == "recipes":
            suite = benchmark_recipe_matching_sql(
                connection,
                reference_date=ref_date,
                warmup=args.warmup,
                requests=args.requests,
                target_p95_ms=NFR05_RECIPE_TARGET_P95_MS,
            )
        else:
            pantry_suite = benchmark_pantry_queries(
                connection,
                reference_date=ref_date,
                warmup=args.warmup,
                requests=args.requests,
                target_p95_ms=NFR04_PANTRY_TARGET_P95_MS,
            )
            recipe_suite = benchmark_recipe_matching_sql(
                connection,
                reference_date=ref_date,
                warmup=args.warmup,
                requests=args.requests,
                target_p95_ms=NFR05_RECIPE_TARGET_P95_MS,
            )
            suite = BenchmarkSuiteReport(
                title="Smart Pantry Full Performance Report (NFR-04 & NFR-05)",
                environment=pantry_suite.environment,
                dataset_counts=pantry_suite.dataset_counts,
                summaries=pantry_suite.summaries + recipe_suite.summaries,
                explain_reports=pantry_suite.explain_reports + recipe_suite.explain_reports,
            )

        markdown = suite.format_markdown()
        print(markdown)
        if args.output:
            Path(args.output).write_text(markdown, encoding="utf-8")
            print(f"Wrote benchmark report to {args.output}")
        return 0 if suite.all_passed else 1
    finally:
        connection.close()


def main() -> int:
    parser = argparse.ArgumentParser(description="Smart Pantry maintenance commands")
    subparsers = parser.add_subparsers(dest="command", required=True)

    db_parser = subparsers.add_parser("db", help="Database migration and schema commands")
    db_parser.add_argument(
        "action", choices=["status", "upgrade", "downgrade", "verify"]
    )

    seed_parser = subparsers.add_parser("seed", help="Deterministic dataset seeding")
    seed_parser.add_argument(
        "action",
        choices=[
            "functional",
            "extended",
            "benchmark-pantry",
            "benchmark-recipes",
            "verify-dry-run",
        ],
    )
    seed_parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    seed_parser.add_argument(
        "--reference-date",
        default=DEFAULT_REFERENCE_DATE.isoformat(),
        help="ISO YYYY-MM-DD reference date for deterministic expiry and reports.",
    )
    seed_parser.add_argument(
        "--reset",
        action="store_true",
        help="Clear existing seeded rows before loading functional data.",
    )
    seed_parser.add_argument("--rows", type=int, default=100_000)
    seed_parser.add_argument("--lines", type=int, default=50_000)
    seed_parser.add_argument("--lines-per-recipe", type=int, default=10)

    bench_parser = subparsers.add_parser(
        "benchmark", help="Performance benchmarking and EXPLAIN query-plan inspection"
    )
    bench_parser.add_argument(
        "action", choices=["pantry", "recipes", "all", "explain"]
    )
    bench_parser.add_argument(
        "--reference-date",
        default=DEFAULT_REFERENCE_DATE.isoformat(),
        help="ISO YYYY-MM-DD reference date matching the seeded dataset.",
    )
    bench_parser.add_argument("--warmup", type=int, default=10)
    bench_parser.add_argument("--requests", type=int, default=100)
    bench_parser.add_argument(
        "--output",
        default=None,
        help="Optional path to write the Markdown performance/EXPLAIN report.",
    )

    run_parser = subparsers.add_parser("run", help="Start the Flask development server")
    run_parser.add_argument("--host", default="127.0.0.1")
    run_parser.add_argument("--port", type=int, default=5000)
    run_parser.add_argument(
        "--debug",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="Override FLASK_DEBUG from .env",
    )

    args = parser.parse_args()
    if args.command == "db":
        return _run_db_command(args.action)
    if args.command == "seed":
        return _run_seed_command(args)
    if args.command == "benchmark":
        return _run_benchmark_command(args)

    application = create_app()
    debug = application.config["DEBUG"] if args.debug is None else args.debug
    application.run(host=args.host, port=args.port, debug=debug)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
