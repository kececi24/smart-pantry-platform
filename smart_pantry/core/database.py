"""MySQL connection lifecycle and transaction helpers.

SQL remains in repository modules. This module only owns connection setup and
transaction boundaries shared by the application and maintenance scripts.
"""

from __future__ import annotations

from contextlib import contextmanager
from typing import Iterator

from flask import current_app, g


def _mysql_driver():
    try:
        import MySQLdb
        import MySQLdb.cursors
    except ImportError as exc:  # pragma: no cover - depends on local setup
        raise RuntimeError(
            "mysqlclient is not installed. Run: pip install -r requirements.txt"
        ) from exc
    return MySQLdb, MySQLdb.cursors


def connect_from_config(config):
    """Open a UTF-8 MySQL connection using a Flask-style config mapping."""
    mysql, cursors = _mysql_driver()
    return mysql.connect(
        host=config["DB_HOST"],
        port=int(config["DB_PORT"]),
        user=config["DB_USER"],
        passwd=config["DB_PASSWORD"],
        db=config["DB_NAME"],
        charset="utf8mb4",
        use_unicode=True,
        connect_timeout=int(config["DB_CONNECT_TIMEOUT"]),
        cursorclass=cursors.DictCursor,
        autocommit=False,
    )


def get_db():
    """Return one lazily-created database connection per Flask request."""
    if "db" not in g:
        g.db = connect_from_config(current_app.config)
    return g.db


def close_db(_error=None) -> None:
    """Roll back unfinished work and close the request connection."""
    connection = g.pop("db", None)
    if connection is None:
        return
    try:
        connection.rollback()
    finally:
        connection.close()


@contextmanager
def transaction(connection=None) -> Iterator:
    """Commit a service operation or roll it back completely on failure."""
    connection = connection or get_db()
    try:
        yield connection
    except Exception:
        connection.rollback()
        raise
    else:
        connection.commit()


def init_app(app) -> None:
    app.teardown_appcontext(close_db)

