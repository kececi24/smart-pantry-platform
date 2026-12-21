"""Application service for accounts, authentication, preferences, and admin controls.

Services own database transaction boundaries (using database.transaction) and
enforce business, validation, ownership, and role rules across repositories.
"""

from __future__ import annotations

from pathlib import Path
from typing import Sequence
import uuid

from smart_pantry.core.database import get_db, transaction
from smart_pantry.core.errors import (
    AuthenticationError,
    AuthorizationError,
    ConflictError,
    NotFoundError,
    ValidationError,
)
from smart_pantry.core.identifiers import new_uuid7
from smart_pantry.core.images import feed_upload_dir, remove_images
from smart_pantry.core.security import hash_password, normalize_email, verify_password
from smart_pantry.models.account import (
    DietaryTag,
    User,
    UserAuthRecord,
    UserPreference,
    validate_avatar_url,
    validate_bio,
    validate_email_format,
    validate_full_name,
    validate_preferences,
    validate_username,
)
from smart_pantry.repositories.feed_repository import FeedRepository
from smart_pantry.repositories.preference_repository import PreferenceRepository
from smart_pantry.repositories.user_repository import UserRepository


MIN_PASSWORD_LENGTH = 8
MAX_PASSWORD_LENGTH = 128


def validate_password_strength(password: str, *, field_name: str = "password") -> str:
    """Validate password length and nonblank requirements without altering characters."""
    if not password or not password.strip():
        raise ValidationError(
            "Password is required.",
            field_errors={field_name: "Password cannot be blank."},
        )
    if len(password) < MIN_PASSWORD_LENGTH:
        raise ValidationError(
            f"Password must be at least {MIN_PASSWORD_LENGTH} characters.",
            field_errors={
                field_name: f"Use at least {MIN_PASSWORD_LENGTH} characters."
            },
        )
    if len(password) > MAX_PASSWORD_LENGTH:
        raise ValidationError(
            f"Password must be {MAX_PASSWORD_LENGTH} characters or fewer.",
            field_errors={
                field_name: f"Maximum length is {MAX_PASSWORD_LENGTH} characters."
            },
        )
    return password


def _require_admin(connection, acting_admin_id: uuid.UUID) -> None:
    admin = UserRepository.get_active_by_id(connection, acting_admin_id)
    if admin is None:
        raise AuthenticationError("An active administrator account is required.")
    if admin.role != "admin":
        raise AuthorizationError("Administrator permission is required.")


def _verify_current_password(
    connection,
    user_id: uuid.UUID,
    plain_password: str,
    *,
    field_name: str,
) -> UserAuthRecord:
    record = UserRepository.get_auth_by_id(connection, user_id)
    if record is None:
        raise NotFoundError("Account not found.")
    if not plain_password or not verify_password(record.password_hash, plain_password):
        raise ValidationError(
            "Current password verification failed.",
            field_errors={field_name: "The entered password is incorrect."},
        )
    return record


class AccountService:
    """Use-case operations for FR-01, FR-02, FR-03, and FR-19."""

    @staticmethod
    def register(
        full_name: str,
        email: str,
        password: str,
        *,
        connection=None,
    ) -> User:
        """Create a member account and its default UserPreferences atomically (FR-01)."""
        cleaned_name = validate_full_name(full_name)
        normalized = validate_email_format(normalize_email(email))
        valid_password = validate_password_strength(password, field_name="password")

        user_id = new_uuid7()
        password_hash = hash_password(valid_password)

        try:
            with transaction(connection) as conn:
                return UserRepository.create_with_preferences(
                    conn,
                    user_id=user_id,
                    full_name=cleaned_name,
                    normalized_email=normalized,
                    password_hash=password_hash,
                    role="member",
                )
        except ConflictError as exc:
            raise ConflictError(
                "An account with this e-mail already exists.",
                field_errors={"email": "An account with this e-mail already exists."},
            ) from exc

    @staticmethod
    def authenticate(
        email: str,
        password: str,
        *,
        connection=None,
    ) -> User:
        """Verify credentials and active status without leaking account existence (FR-02)."""
        normalized = normalize_email(email)
        if not normalized or not password:
            raise AuthenticationError("Invalid e-mail or password.")

        conn = connection or get_db()
        record = UserRepository.find_by_email(conn, normalized)
        if record is None or not verify_password(record.password_hash, password):
            raise AuthenticationError("Invalid e-mail or password.")
        if not record.user.is_active:
            raise AuthenticationError("This account is disabled.")
        return record.user

    @staticmethod
    def logout(user_id: uuid.UUID, *, connection=None) -> int:
        """Increment token_version so previously issued JWT cookies become invalid (FR-02)."""
        with transaction(connection) as conn:
            return UserRepository.increment_token_version(conn, user_id)

    @staticmethod
    def get_account_overview(
        user_id: uuid.UUID,
        *,
        connection=None,
    ) -> tuple[User, UserPreference, list[DietaryTag]]:
        """Load the authenticated user's profile, preferences, and available tags."""
        conn = connection or get_db()
        user = UserRepository.get_by_id(conn, user_id)
        preferences = PreferenceRepository.get_for_user(conn, user_id)
        if user is None or preferences is None:
            raise NotFoundError("Account not found.")
        tags = PreferenceRepository.list_all_dietary_tags(conn)
        return user, preferences, tags

    @staticmethod
    def update_profile(
        user_id: uuid.UUID,
        *,
        full_name: str,
        email: str,
        username: str | None = None,
        avatar_url: str | None = None,
        bio: str | None = None,
        connection=None,
    ) -> User:
        """Update owned account profile details (FR-02 & Extended ER)."""
        cleaned_name = validate_full_name(full_name)
        normalized = validate_email_format(normalize_email(email))
        cleaned_username = validate_username(username)
        cleaned_avatar = validate_avatar_url(avatar_url)
        cleaned_bio = validate_bio(bio)

        try:
            with transaction(connection) as conn:
                return UserRepository.update_profile(
                    conn,
                    user_id,
                    full_name=cleaned_name,
                    normalized_email=normalized,
                    username=cleaned_username,
                    avatar_url=cleaned_avatar,
                    bio=cleaned_bio,
                )
        except ConflictError as exc:
            if exc.field_errors:
                raise
            raise ConflictError(
                "An account with this e-mail already exists.",
                field_errors={"email": "An account with this e-mail already exists."},
            ) from exc

    @staticmethod
    def change_password(
        user_id: uuid.UUID,
        *,
        current_password: str,
        new_password: str,
        connection=None,
    ) -> int:
        """Verify current password, store new Argon2id hash, and bump token_version (FR-02)."""
        valid_new = validate_password_strength(new_password, field_name="new_password")
        new_hash = hash_password(valid_new)

        with transaction(connection) as conn:
            _verify_current_password(
                conn,
                user_id,
                current_password,
                field_name="current_password",
            )
            return UserRepository.update_password(conn, user_id, new_hash)

    @staticmethod
    def get_unit_default_options(*, connection=None) -> dict[str, list[dict]]:
        conn = connection or get_db()
        return PreferenceRepository.list_unit_default_options(conn)

    @staticmethod
    def update_preferences(
        user_id: uuid.UUID,
        *,
        expiry_alert_days: int,
        preferred_sort_order: str,
        tag_ids: Sequence[int],
        default_mass_unit_id: int | None = None,
        default_volume_unit_id: int | None = None,
        connection=None,
    ) -> UserPreference:
        """Update scalar preference settings, default units, and dietary tags atomically (FR-03)."""
        days, sort_order = validate_preferences(expiry_alert_days, preferred_sort_order)
        for field_name, unit_id, label in (
            ("default_mass_unit_id", default_mass_unit_id, "mass"),
            ("default_volume_unit_id", default_volume_unit_id, "volume"),
        ):
            if unit_id is not None and (
                not isinstance(unit_id, int) or isinstance(unit_id, bool) or unit_id <= 0
            ):
                raise ValidationError(
                    f"Default {label} unit must be a valid {label} measurement unit.",
                    field_errors={field_name: f"Choose a valid {label} unit."},
                )

        with transaction(connection) as conn:
            if default_mass_unit_id is not None:
                mass_type = PreferenceRepository.get_active_unit_measurement_type(
                    conn, default_mass_unit_id
                )
                if mass_type != "mass":
                    raise ValidationError(
                        "Default mass unit must be an active mass measurement unit.",
                        field_errors={"default_mass_unit_id": "Choose a valid mass unit."},
                    )
            if default_volume_unit_id is not None:
                volume_type = PreferenceRepository.get_active_unit_measurement_type(
                    conn, default_volume_unit_id
                )
                if volume_type != "volume":
                    raise ValidationError(
                        "Default volume unit must be an active volume measurement unit.",
                        field_errors={
                            "default_volume_unit_id": "Choose a valid volume unit."
                        },
                    )
            PreferenceRepository.update_for_user(
                conn,
                user_id,
                expiry_alert_days=days,
                preferred_sort_order=sort_order,
                default_mass_unit_id=default_mass_unit_id,
                default_volume_unit_id=default_volume_unit_id,
            )
            PreferenceRepository.replace_tags(conn, user_id, tag_ids)
            reloaded = PreferenceRepository.get_for_user(conn, user_id)
            if reloaded is None:
                raise NotFoundError("User preferences not found.")
            return reloaded

    @staticmethod
    def reset_preferences(user_id: uuid.UUID, *, connection=None) -> UserPreference:
        """Restore default preference settings and clear dietary tags (FR-03, FR-19)."""
        with transaction(connection) as conn:
            return PreferenceRepository.reset_for_user(conn, user_id)

    @staticmethod
    def delete_account(
        user_id: uuid.UUID,
        *,
        password: str,
        confirmed: bool = True,
        upload_dir: Path | None = None,
        connection=None,
    ) -> bool:
        """Verify password and remove owned account and dependent records atomically (FR-19).

        Feed rows go with the user through ON DELETE CASCADE; the photo files on
        disk are removed only after the deletion has been committed.
        """
        if not confirmed:
            raise ValidationError(
                "Please confirm that you want to permanently delete your account.",
                field_errors={"confirm_delete": "Confirmation is required."},
            )

        with transaction(connection) as conn:
            _verify_current_password(conn, user_id, password, field_name="password")
            image_keys = FeedRepository.lock_storage_keys_for_author(conn, user_id)
            deleted = UserRepository.delete_account_cascade(conn, user_id)
        remove_images(feed_upload_dir(upload_dir), image_keys)
        return deleted

    @staticmethod
    def admin_list_users(
        acting_admin_id: uuid.UUID,
        *,
        limit: int = 50,
        offset: int = 0,
        connection=None,
    ) -> list[User]:
        """List registered accounts for an active administrator (FR-02, NFR-02)."""
        conn = connection or get_db()
        _require_admin(conn, acting_admin_id)
        return UserRepository.list_users(conn, limit=limit, offset=offset)

    @staticmethod
    def admin_list_users_with_total(
        acting_admin_id: uuid.UUID,
        *,
        limit: int = 25,
        offset: int = 0,
        connection=None,
    ) -> tuple[list[User], int]:
        """Return paginated users and total user count for an active administrator."""
        conn = connection or get_db()
        _require_admin(conn, acting_admin_id)
        return (
            UserRepository.list_users(conn, limit=limit, offset=offset),
            UserRepository.count_users(conn),
        )

    @staticmethod
    def admin_update_account(
        acting_admin_id: uuid.UUID,
        target_user_id: uuid.UUID,
        *,
        is_active: bool | None = None,
        role: str | None = None,
        connection=None,
    ) -> User:
        """Allow an active admin to enable/disable or change the role of another account (FR-02)."""
        if acting_admin_id == target_user_id and (is_active is False or role == "member"):
            raise ConflictError(
                "You cannot disable or demote your own administrator account."
            )

        with transaction(connection) as conn:
            _require_admin(conn, acting_admin_id)
            return UserRepository.set_status(
                conn,
                target_user_id,
                is_active=is_active,
                role=role,
            )
