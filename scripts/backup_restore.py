"""Back up, restore, and compare the Smart Pantry database (WBS-2.4, NFR-10).

    python scripts/backup_restore.py backup  --file backups/pantry.sql
    python scripts/backup_restore.py restore --file backups/pantry.sql --target smart_pantry_restore
    python scripts/backup_restore.py verify  --target smart_pantry_restore

Restore only writes to a database that does not exist yet, so it cannot overwrite data.
The account in .env needs CREATE permission for the target database.
Set MYSQL_BIN to the folder of mysql/mysqldump if they are not on PATH.
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from smart_pantry.config import Config  # noqa: E402
from smart_pantry.core.database import connect_from_config  # noqa: E402

KEY_TOTALS = {
    "pantry stock": "SELECT SUM(remaining_quantity) AS v FROM PantryItems",
    "planned shopping": "SELECT SUM(quantity) AS v FROM ShoppingListItems",
    "confirmed purchases": "SELECT COUNT(purchased_pantry_item_id) AS v FROM ShoppingListItems",
    "consumed": "SELECT SUM(quantity_deducted) AS v FROM ConsumptionItems",
}


def tool(name: str) -> str:
    folder = os.getenv("MYSQL_BIN")
    found = shutil.which(name, path=folder) if folder else shutil.which(name)
    if not found:
        sys.exit(f"{name} was not found. Set MYSQL_BIN to the MySQL bin folder.")
    return found


def connect(database: str):
    return connect_from_config(
        {
            "DB_HOST": Config.DB_HOST,
            "DB_PORT": Config.DB_PORT,
            "DB_NAME": database,
            "DB_USER": Config.DB_USER,
            "DB_PASSWORD": Config.DB_PASSWORD,
            "DB_CONNECT_TIMEOUT": Config.DB_CONNECT_TIMEOUT,
        }
    )


def run_client(name: str, args: list[str], **streams) -> None:
    """Pass credentials in a private temporary file, not on the command line."""
    escaped = Config.DB_PASSWORD.replace("\\", "\\\\").replace('"', '\\"')
    handle, path = tempfile.mkstemp(suffix=".cnf")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as file:
            file.write(
                f"[client]\nhost={Config.DB_HOST}\nport={Config.DB_PORT}\n"
                f'user={Config.DB_USER}\npassword="{escaped}"\n'
            )
        subprocess.run(
            [tool(name), f"--defaults-extra-file={path}", *args], check=True, **streams
        )
    finally:
        os.unlink(path)


def backup(file: Path) -> None:
    if file.exists():
        sys.exit(f"{file} already exists. Choose another file name.")
    file.parent.mkdir(parents=True, exist_ok=True)
    partial = file.with_name(file.name + ".part")
    try:
        with partial.open("wb") as output:
            run_client(
                "mysqldump",
                ["--single-transaction", "--no-tablespaces", "--set-gtid-purged=OFF",
                 "--hex-blob", "--default-character-set=utf8mb4", Config.DB_NAME],
                stdout=output,
            )
        partial.replace(file)
    finally:
        partial.unlink(missing_ok=True)
    print(f"Saved {file} ({file.stat().st_size:,} bytes)")


def restore(file: Path, target: str) -> None:
    if not file.is_file():
        sys.exit(f"{file} was not found.")
    connection = connect(Config.DB_NAME)
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT 1 FROM information_schema.schemata WHERE schema_name = %s", (target,)
            )
            if cursor.fetchone():
                sys.exit(f"Database {target} already exists. Choose a new name.")
            # The name was checked against a strict pattern in main().
            cursor.execute(f"CREATE DATABASE `{target}` CHARACTER SET utf8mb4")
    finally:
        connection.close()
    with file.open("rb") as source:
        run_client("mysql", ["--default-character-set=utf8mb4", target], stdin=source)
    print(f"Restored into {target}")


def snapshot(database: str) -> dict[str, object]:
    connection = connect(database)
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT table_name AS name FROM information_schema.tables
                WHERE table_schema = %s AND table_type = 'BASE TABLE'
                """,
                (database,),
            )
            result: dict[str, object] = {}
            for row in cursor.fetchall():
                cursor.execute(f"SELECT COUNT(*) AS v FROM `{row['name']}`")
                result[f"rows in {row['name'].lower()}"] = cursor.fetchone()["v"]
            for label, sql in KEY_TOTALS.items():
                cursor.execute(sql)
                result[label] = cursor.fetchone()["v"]
        return result
    finally:
        connection.close()


def verify(target: str) -> int:
    before, after = snapshot(Config.DB_NAME), snapshot(target)
    failed = False
    for label in sorted(before.keys() | after.keys()):
        same = label in before and label in after and before[label] == after[label]
        failed |= not same
        print(f"{'OK ' if same else 'DIFF'} {label}: {before.get(label)} / {after.get(label)}")
    print("Databases differ." if failed else "Databases match.")
    return int(failed)


def main() -> int:
    parser = argparse.ArgumentParser(description="Smart Pantry backup and restore")
    parser.add_argument("action", choices=["backup", "restore", "verify"])
    parser.add_argument("--file", type=Path)
    parser.add_argument("--target")
    args = parser.parse_args()
    if args.action != "verify" and args.file is None:
        parser.error("--file is required")
    if args.action != "backup":
        if not args.target or not re.fullmatch(r"[A-Za-z0-9_]{1,64}", args.target):
            parser.error("--target needs a name made of letters, digits and _")
        if args.target.lower() == Config.DB_NAME.lower():
            parser.error("--target must differ from the main database")
    if args.action == "backup":
        backup(args.file)
    elif args.action == "restore":
        restore(args.file, args.target)
    else:
        return verify(args.target)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
