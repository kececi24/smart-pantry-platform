"""Environment-backed application configuration."""

from __future__ import annotations

import os

from dotenv import load_dotenv


load_dotenv()


def _as_bool(value: str | None, *, default: bool = False) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


class Config:
    """Default configuration suitable for local development."""

    SECRET_KEY = os.getenv("SECRET_KEY", "dev-only-change-me")
    DEBUG = _as_bool(os.getenv("FLASK_DEBUG"), default=False)

    DB_HOST = os.getenv("DB_HOST", "127.0.0.1")
    DB_PORT = int(os.getenv("DB_PORT", "3306"))
    DB_NAME = os.getenv("DB_NAME", "smart_pantry")
    DB_USER = os.getenv("DB_USER", "smart_pantry_app")
    DB_PASSWORD = os.getenv("DB_PASSWORD", "")
    DB_CONNECT_TIMEOUT = int(os.getenv("DB_CONNECT_TIMEOUT", "5"))


class TestConfig(Config):
    TESTING = True
    SECRET_KEY = "test-secret-key"

