"""Environment-backed application configuration."""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv


ROOT_DIR = Path(__file__).resolve().parent.parent
load_dotenv(ROOT_DIR / ".env")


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

    JWT_COOKIE_NAME = os.getenv("JWT_COOKIE_NAME", "pantry_access_token")
    JWT_EXPIRATION_SECONDS = int(os.getenv("JWT_EXPIRATION_SECONDS", "1800"))
    JWT_ALGORITHM = "HS256"

    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = _as_bool(os.getenv("COOKIE_SECURE"), default=False)

    CSRF_COOKIE_NAME = os.getenv("CSRF_COOKIE_NAME", "pantry_csrf_token")
    CSRF_MAX_AGE_SECONDS = int(os.getenv("CSRF_MAX_AGE_SECONDS", "7200"))

    # Cooking feed images (FeedPostImages): bytes on disk, metadata in MySQL.
    FEED_UPLOAD_DIR = Path(os.getenv("FEED_UPLOAD_DIR", str(ROOT_DIR / "uploads" / "feed")))
    # Four 5 MB images plus form fields; larger requests get HTTP 413.
    MAX_CONTENT_LENGTH = 21 * 1024 * 1024


class TestConfig(Config):
    TESTING = True
    SECRET_KEY = "test-secret-key-with-at-least-32-bytes"
    SESSION_COOKIE_SECURE = False
