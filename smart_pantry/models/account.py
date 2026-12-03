"""Domain records for accounts, preferences, and dietary tags."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
import uuid

from smart_pantry.core.errors import ValidationError
from smart_pantry.core.identifiers import uuid_from_db


VALID_ROLES = ("member", "admin")
VALID_SORT_ORDERS = ("expiry", "title", "prep_time")
DEFAULT_EXPIRY_ALERT_DAYS = 7
DEFAULT_SORT_ORDER = "expiry"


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


def coerce_uuid(value: uuid.UUID | bytes) -> uuid.UUID:
    """Convert a MySQL BINARY(16) value or UUID into a uuid.UUID."""
    if isinstance(value, uuid.UUID):
        return value
    return uuid_from_db(bytes(value))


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
