"""Project maintenance commands.

Examples:
    python manage.py db status
    python manage.py db upgrade
    python manage.py db downgrade
    python manage.py db verify
"""

from __future__ import annotations

import argparse
from pathlib import Path
import sys

from config import Config
from database import connect_from_config
from migration_runner import applied_versions, discover_migrations, downgrade_one, upgrade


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
    print(f"Domain tables: {len(EXPECTED_DOMAIN_TABLES - missing)}/14")
    print(f"Foreign keys: {foreign_keys}")
    print(f"Check constraints: {checks}")
    if missing:
        print("Missing tables: " + ", ".join(sorted(missing)), file=sys.stderr)
        return False
    return True


def main() -> int:
    parser = argparse.ArgumentParser(description="Smart Pantry maintenance commands")
    parser.add_argument("group", choices=["db"])
    parser.add_argument("action", choices=["status", "upgrade", "downgrade", "verify"])
    args = parser.parse_args()

    migrations = discover_migrations(MIGRATIONS)
    connection = connect_from_config(config_mapping())
    try:
        require_supported_mysql(connection)
        if args.action == "status":
            applied = applied_versions(connection)
            for migration in migrations:
                state = "applied" if migration.version in applied else "pending"
                print(f"{migration.version:03d} {migration.name}: {state}")
        elif args.action == "upgrade":
            completed = upgrade(connection, migrations)
            if not completed:
                print("Database is already up to date.")
            for migration in completed:
                print(f"Applied {migration.version:03d} {migration.name}")
        elif args.action == "downgrade":
            migration = downgrade_one(connection, migrations)
            if migration is None:
                print("No applied migration to downgrade.")
            else:
                print(f"Reverted {migration.version:03d} {migration.name}")
        elif args.action == "verify":
            return 0 if verify(connection) else 1
    finally:
        connection.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

