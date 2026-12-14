"""Domain records for accounts, preferences, and dietary tags."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
import re
import uuid

from smart_pantry.core.errors import ValidationError
from smart_pantry.core.identifiers import uuid_from_db


VALID_ROLES = ("member", "admin")
VALID_SORT_ORDERS = ("expiry", "title", "prep_time")
DEFAULT_EXPIRY_ALERT_DAYS = 7
DEFAULT_SORT_ORDER = "expiry"
_USERNAME_RE = re.compile(r"^[A-Za-z0-9_.-]{2,40}$")


@dataclass(frozen=True)
class User:
    """Public/account view of a row in Users (never includes password_hash)."""

    user_id: uuid.UUID
    full_name: str
    normalized_email: str
    role: str
    is_active: bool
    token_version: int
    created_at: datetime | None = None
    updated_at: datetime | None = None
    username: str | None = None
    avatar_url: str | None = None
    bio: str | None = None


@dataclass(frozen=True)
class UserAuthRecord:
    """Authentication-only record including password_hash for sign-in verification."""

    user: User
    password_hash: str


@dataclass(frozen=True)
class DietaryTag:
    """Reusable dietary tag from DietaryTags."""

    tag_id: int
    name: str


@dataclass(frozen=True)
class UserPreference:
    """Member preference settings plus selected DietaryTags."""

    user_id: uuid.UUID
    expiry_alert_days: int
    preferred_sort_order: str
    dietary_tags: tuple[DietaryTag, ...] = ()
    updated_at: datetime | None = None
    default_mass_unit_id: int | None = None
    default_volume_unit_id: int | None = None


def coerce_uuid(value: uuid.UUID | bytes) -> uuid.UUID:
    """Convert a MySQL BINARY(16) value or UUID into a uuid.UUID."""
    if isinstance(value, uuid.UUID):
        return value
    return uuid_from_db(bytes(value))


def validate_username(username: str | None) -> str | None:
    if username is None:
        return None
    cleaned = username.strip()
    if not cleaned:
        return None
    if not _USERNAME_RE.fullmatch(cleaned):
        raise ValidationError(
            "Username must be 2–40 characters using letters, numbers, '.', '_' or '-'.",
            field_errors={"username": "Use 2–40 characters (letters, numbers, ., _, -)."},
        )
    return cleaned.lower()


def validate_bio(bio: str | None) -> str | None:
    if bio is None:
        return None
    cleaned = bio.strip()
    if len(cleaned) > 300:
        raise ValidationError(
            "Bio must be 300 characters or fewer.",
            field_errors={"bio": "Maximum length is 300 characters."},
        )
    return cleaned or None


def validate_avatar_url(avatar_url: str | None) -> str | None:
    if avatar_url is None:
        return None
    cleaned = avatar_url.strip()
    if not cleaned:
        return None
    if len(cleaned) > 255 or not (
        cleaned.startswith("https://")
        or cleaned.startswith("http://")
        or cleaned.startswith("/")
    ):
        raise ValidationError(
            "Avatar URL must be an http(s) URL or relative path under 255 characters.",
            field_errors={"avatar_url": "Enter a valid http(s) URL or path."},
        )
    return cleaned


def validate_full_name(full_name: str) -> str:
    cleaned = full_name.strip()
    if not cleaned:
        raise ValidationError(
            "Full name is required.",
            field_errors={"full_name": "Full name cannot be blank."},
        )
    if len(cleaned) > 60:
        raise ValidationError(
            "Full name must be 60 characters or fewer.",
            field_errors={"full_name": "Maximum length is 60 characters."},
        )
    return cleaned


def validate_email_format(normalized_email: str) -> str:
    if not normalized_email or "@" not in normalized_email or len(normalized_email) > 254:
        raise ValidationError(
            "Please enter a valid e-mail address.",
            field_errors={"email": "Invalid e-mail address."},
        )
    local, _, domain = normalized_email.partition("@")
    if not local or "." not in domain or domain.startswith(".") or domain.endswith("."):
        raise ValidationError(
            "Please enter a valid e-mail address.",
            field_errors={"email": "Invalid e-mail address."},
        )
    return normalized_email


def validate_preferences(expiry_alert_days: int, preferred_sort_order: str) -> tuple[int, str]:
    errors: dict[str, str] = {}
    if not isinstance(expiry_alert_days, int) or isinstance(expiry_alert_days, bool):
        errors["expiry_alert_days"] = "Alert window must be a whole number."
    elif expiry_alert_days < 0 or expiry_alert_days > 365:
        errors["expiry_alert_days"] = "Alert window must be between 0 and 365 days."

    if preferred_sort_order not in VALID_SORT_ORDERS:
        errors["preferred_sort_order"] = (
            f"Sort order must be one of: {', '.join(VALID_SORT_ORDERS)}."
        )

    if errors:
        raise ValidationError("Invalid preference values.", field_errors=errors)
    return expiry_alert_days, preferred_sort_order
