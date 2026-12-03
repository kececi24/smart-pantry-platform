"""Small raw-SQL migration runner for MySQL.

MySQL commits DDL implicitly, so each migration also has a down script. If an
up script fails halfway through, run its down script directly before retrying.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import re
from typing import Iterable


MIGRATION_PATTERN = re.compile(
    r"^(?P<version>\d+)_(?P<name>[a-z0-9_]+)\.(?P<direction>up|down)\.sql$"
)


@dataclass(frozen=True)
class Migration:
    version: int
    name: str
    up_path: Path
    down_path: Path


def split_sql_statements(sql: str) -> list[str]:
    """Split ordinary MySQL DDL/DML without requiring an ORM or SQL parser."""
    statements: list[str] = []
    current: list[str] = []
    quote: str | None = None
    line_comment = False
    block_comment = False
    index = 0

    while index < len(sql):
        char = sql[index]
        following = sql[index + 1] if index + 1 < len(sql) else ""

        if line_comment:
            if char == "\n":
                line_comment = False
                current.append(char)
            index += 1
            continue

        if block_comment:
            if char == "*" and following == "/":
                block_comment = False
                index += 2
            else:
                index += 1
            continue

        if quote is not None:
            current.append(char)
            if char == "\\" and following:
                current.append(following)
                index += 2
                continue
            if char == quote:
                if following == quote and quote in {"'", '"', "`"}:
                    current.append(following)
                    index += 2
                    continue
                quote = None
            index += 1
            continue

        if char in {"'", '"', "`"}:
            quote = char
            current.append(char)
            index += 1
            continue

        if char == "#":
            line_comment = True
            index += 1
            continue

        if char == "-" and following == "-":
            after = sql[index + 2] if index + 2 < len(sql) else ""
            if not after or after.isspace():
                line_comment = True
                index += 2
                continue

        if char == "/" and following == "*":
            block_comment = True
            index += 2
            continue

        if char == ";":
            statement = "".join(current).strip()
            if statement:
                statements.append(statement)
            current = []
        else:
            current.append(char)
        index += 1

    if quote is not None or block_comment:
        raise ValueError("Unterminated quote or block comment in SQL migration")

    trailing = "".join(current).strip()
    if trailing:
        statements.append(trailing)
    return statements


def discover_migrations(directory: Path) -> list[Migration]:
    grouped: dict[int, dict[str, Path | str]] = {}
    for path in directory.glob("*.sql"):
        match = MIGRATION_PATTERN.match(path.name)
        if not match:
            continue
        version = int(match.group("version"))
        entry = grouped.setdefault(version, {"name": match.group("name")})
        if entry["name"] != match.group("name"):
            raise ValueError(f"Migration version {version} has conflicting names")
        entry[match.group("direction")] = path

    migrations: list[Migration] = []
    for version, entry in grouped.items():
        if "up" not in entry or "down" not in entry:
            raise ValueError(f"Migration {version} must have both up and down scripts")
        migrations.append(
            Migration(
                version=version,
                name=str(entry["name"]),
                up_path=Path(entry["up"]),
                down_path=Path(entry["down"]),
            )
        )
    return sorted(migrations, key=lambda migration: migration.version)


def ensure_history_table(connection) -> None:
    with connection.cursor() as cursor:
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS schema_migrations (
                version INT UNSIGNED NOT NULL,
                name VARCHAR(160) NOT NULL,
                applied_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
                PRIMARY KEY (version)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci
            """
        )
    connection.commit()


def applied_versions(connection) -> dict[int, str]:
    ensure_history_table(connection)
    with connection.cursor() as cursor:
        cursor.execute("SELECT version, name FROM schema_migrations ORDER BY version")
        return {int(row["version"]): row["name"] for row in cursor.fetchall()}


def execute_script(connection, path: Path) -> None:
    statements = split_sql_statements(path.read_text(encoding="utf-8"))
    with connection.cursor() as cursor:
        for statement in statements:
            cursor.execute(statement)


def upgrade(connection, migrations: Iterable[Migration]) -> list[Migration]:
    applied = applied_versions(connection)
    completed: list[Migration] = []
    for migration in migrations:
        if migration.version in applied:
            if applied[migration.version] != migration.name:
                raise RuntimeError(
                    f"Applied migration {migration.version} has a different name"
                )
            continue
        execute_script(connection, migration.up_path)
        with connection.cursor() as cursor:
            cursor.execute(
                "INSERT INTO schema_migrations (version, name) VALUES (%s, %s)",
                (migration.version, migration.name),
            )
        connection.commit()
        completed.append(migration)
    return completed


def downgrade_one(connection, migrations: Iterable[Migration]) -> Migration | None:
    by_version = {migration.version: migration for migration in migrations}
    applied = applied_versions(connection)
    if not applied:
        return None
    version = max(applied)
    migration = by_version.get(version)
    if migration is None:
        raise RuntimeError(f"Down script for applied migration {version} is missing")
    execute_script(connection, migration.down_path)
    with connection.cursor() as cursor:
        cursor.execute("DELETE FROM schema_migrations WHERE version = %s", (version,))
    connection.commit()
    return migration

