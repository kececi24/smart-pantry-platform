"""Raw-SQL repository for Users and account-deletion workflows.

Repositories do NOT commit or roll back; services own transaction boundaries.
All queries use handwritten parameterized SQL with %s placeholders.
"""

from __future__ import annotations

import uuid

from smart_pantry.core.errors import ConflictError, NotFoundError, ValidationError
from smart_pantry.core.identifiers import uuid_to_db
from smart_pantry.core.security import AuthenticatedUser
from smart_pantry.models.account import VALID_ROLES, User, UserAuthRecord, coerce_uuid


_PUBLIC_COLUMNS = (
    "user_id, username, full_name, normalized_email, avatar_url, bio, "
    "role, is_active, token_version, created_at, updated_at"
)
_AUTH_COLUMNS = (
    "user_id, username, full_name, normalized_email, password_hash, "
    "avatar_url, bio, role, is_active, token_version, created_at, updated_at"
)


def _is_duplicate_entry_error(exc: Exception) -> bool:
    return bool(getattr(exc, "args", None) and exc.args[0] == 1062)


def _row_to_user(row: dict) -> User:
    return User(
        user_id=coerce_uuid(row["user_id"]),
        full_name=str(row["full_name"]),
        normalized_email=str(row["normalized_email"]),
        role=str(row["role"]),
        is_active=bool(row["is_active"]),
        token_version=int(row["token_version"]),
        created_at=row.get("created_at"),
        updated_at=row.get("updated_at"),
        username=row.get("username"),
        avatar_url=row.get("avatar_url"),
        bio=row.get("bio"),
    )


def _row_to_auth_record(row: dict | None) -> UserAuthRecord | None:
    if row is None:
        return None
    return UserAuthRecord(
        user=_row_to_user(row),
        password_hash=str(row["password_hash"]),
    )


class UserRepository:
    """Handwritten parameterized SQL queries for the Users table."""

    @staticmethod
    def create_with_preferences(
        connection,
        *,
        user_id: uuid.UUID,
        full_name: str,
        normalized_email: str,
        password_hash: str,
        role: str = "member",
    ) -> User:
        """Insert a new user into Users AND its default row into UserPreferences.

        Expected behavior:
        1. INSERT into Users (user_id, full_name, normalized_email, password_hash, role)
           using uuid_to_db(user_id).
        2. INSERT into UserPreferences (user_id) for the same user_id so DB defaults
           (expiry_alert_days=7, preferred_sort_order='expiry') are created atomically.
        3. Fetch and return the created User via UserRepository.get_by_id(connection, user_id).

        If MySQL raises duplicate entry (errno 1062), raise ConflictError.
        """
        if role not in VALID_ROLES:
            raise ValidationError("Invalid account role.")

        raw_id = uuid_to_db(user_id)
        try:
            with connection.cursor() as cursor:
                cursor.execute(
                    "INSERT INTO Users (user_id, full_name, normalized_email, password_hash, role) VALUES (%s, %s, %s, %s, %s)",
                    (raw_id, full_name, normalized_email, password_hash, role)
                )

                cursor.execute(
                    "INSERT INTO UserPreferences (user_id) VALUES (%s)",
                    (raw_id,),
                )
        except Exception as exc:
            if _is_duplicate_entry_error(exc):
                raise ConflictError("An account with this e-mail already exists.") from exc
            raise

        created = UserRepository.get_by_id(connection, user_id)
        if created is None:
            raise RuntimeError("Inserted user could not be reloaded.")
        return created

    @staticmethod
    def find_by_email(connection, normalized_email: str) -> UserAuthRecord | None:
        """Return UserAuthRecord (User + password_hash) for normalized_email, or None."""
        with connection.cursor() as cursor:
            cursor.execute(
                f"SELECT {_AUTH_COLUMNS} FROM Users WHERE normalized_email = %s LIMIT 1",
                (normalized_email,),
            )
            row = cursor.fetchone()
        return _row_to_auth_record(row)

    @staticmethod
    def get_auth_by_id(connection, user_id: uuid.UUID) -> UserAuthRecord | None:
        """Return UserAuthRecord (User + password_hash) for user_id, or None."""
        with connection.cursor() as cursor:
            cursor.execute(
                f"SELECT {_AUTH_COLUMNS} FROM Users WHERE user_id = %s LIMIT 1",
                (uuid_to_db(user_id),),
            )
            row = cursor.fetchone()
        return _row_to_auth_record(row)

    @staticmethod
    def get_by_id(connection, user_id: uuid.UUID) -> User | None:
        """Return User for user_id, or None (never select password_hash here)."""
        with connection.cursor() as cursor:
            cursor.execute(
                f"SELECT {_PUBLIC_COLUMNS} FROM Users WHERE user_id = %s LIMIT 1",
                (uuid_to_db(user_id),),
            )
            row = cursor.fetchone()

        return _row_to_user(row) if row is not None else None

    @staticmethod
    def get_active_by_id(connection, user_id: uuid.UUID) -> AuthenticatedUser | None:
        """Return AuthenticatedUser only when user exists and is_active = 1."""
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT user_id, full_name, normalized_email, role, is_active, token_version FROM Users WHERE user_id = %s AND is_active = 1 LIMIT 1",
                (uuid_to_db(user_id),)
            )
            row = cursor.fetchone()

        if row is None:
            return None
        return AuthenticatedUser(
            user_id=coerce_uuid(row["user_id"]),
            full_name=str(row["full_name"]),
            normalized_email=str(row["normalized_email"]),
            role=str(row["role"]),
            is_active=bool(row["is_active"]),
            token_version=int(row["token_version"]),
        )

    @staticmethod
    def update_profile(
        connection,
        user_id: uuid.UUID,
        *,
        full_name: str,
        normalized_email: str,
        username: str | None = None,
        avatar_url: str | None = None,
        bio: str | None = None,
    ) -> User:
        """Update profile fields for user_id, then return updated User."""
        raw_id = uuid_to_db(user_id)
        try:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    UPDATE Users
                    SET full_name = %s,
                        normalized_email = %s,
                        username = %s,
                        avatar_url = %s,
                        bio = %s
                    WHERE user_id = %s
                    """,
                    (full_name, normalized_email, username, avatar_url, bio, raw_id),
                )
                affected = cursor.rowcount
        except Exception as exc:
            if _is_duplicate_entry_error(exc):
                if "username" in str(exc).lower():
                    raise ConflictError(
                        "That username is already taken.",
                        field_errors={"username": "Choose a different username."},
                    ) from exc
                raise ConflictError("An account with this e-mail already exists.") from exc
            raise

        if affected == 0 and UserRepository.get_by_id(connection, user_id) is None:
            raise NotFoundError("Account not found.")
        updated = UserRepository.get_by_id(connection, user_id)
        assert updated is not None
        return updated

    @staticmethod
    def update_password(connection, user_id: uuid.UUID, password_hash: str) -> int:
        """Update password_hash and increment token_version to invalidate old JWTs.

        Returns the new token_version.
        """
        raw_id = uuid_to_db(user_id)
        with connection.cursor() as cursor:
            cursor.execute(
               "UPDATE Users SET password_hash = %s, token_version = token_version + 1 WHERE user_id = %s",
               (password_hash, raw_id)
            )
            if cursor.rowcount == 0:
                raise NotFoundError("Account not found.")

        updated = UserRepository.get_by_id(connection, user_id)
        assert updated is not None
        return updated.token_version

    @staticmethod
    def increment_token_version(connection, user_id: uuid.UUID) -> int:
        """Increment token_version on logout so existing JWT cookies stop working."""
        raw_id = uuid_to_db(user_id)
        with connection.cursor() as cursor:
            cursor.execute(
                "UPDATE Users SET token_version = token_version + 1 WHERE user_id = %s",
                (raw_id,)
            )
            if cursor.rowcount == 0:
                raise NotFoundError("Account not found.")

        updated = UserRepository.get_by_id(connection, user_id)
        assert updated is not None
        return updated.token_version

    @staticmethod
    def set_status(
        connection,
        user_id: uuid.UUID,
        *,
        is_active: bool | None = None,
        role: str | None = None,
    ) -> User:
        """Admin update of is_active and/or role, incrementing token_version."""
        if role is not None and role not in VALID_ROLES:
            raise ValidationError("Invalid account role.")
        if is_active is None and role is None:
            raise ValidationError("No account status or role change was specified.")

        assignments: list[str] = ["token_version = token_version + 1"]
        params: list[object] = []
        if is_active is not None:
            assignments.append("is_active = %s")
            params.append(1 if is_active else 0)
        if role is not None:
            assignments.append("role = %s")
            params.append(role)
        params.append(uuid_to_db(user_id))

        with connection.cursor() as cursor:
            cursor.execute(
                f"UPDATE Users SET {', '.join(assignments)} WHERE user_id = %s",
                tuple(params)
            )
            if cursor.rowcount == 0 and UserRepository.get_by_id(connection, user_id) is None:
                raise NotFoundError("Account not found.")

        updated = UserRepository.get_by_id(connection, user_id)
        assert updated is not None
        return updated

    @staticmethod
    def count_users(connection) -> int:
        """Return the total number of rows in Users for admin pagination."""
        with connection.cursor() as cursor:
            cursor.execute("SELECT COUNT(*) AS total FROM Users")
            row = cursor.fetchone()
        return int(row["total"]) if row is not None else 0

    @staticmethod
    def list_users(connection, *, limit: int = 50, offset: int = 0) -> list[User]:
        """Return paginated users ordered by created_at DESC, user_id DESC."""
        safe_limit = max(1, min(int(limit), 200))
        safe_offset = max(0, int(offset))
        with connection.cursor() as cursor:
            cursor.execute(
                f"SELECT {_PUBLIC_COLUMNS} FROM Users ORDER BY created_at DESC, user_id DESC LIMIT %s OFFSET %s",
                (safe_limit, safe_offset),
            )
            rows = cursor.fetchall()
        return [_row_to_user(row) for row in rows]

    @staticmethod
    def delete_account_cascade(connection, user_id: uuid.UUID) -> bool:
        """Delete a user and all owned records in FK-safe order (FR-19).

        Remember the foreign-key constraints in 001_initial_schema.up.sql:
        - ConsumptionItems -> PantryItems is ON DELETE RESTRICT (cascades from ConsumptionEvents)
        - ShoppingListItems -> PantryItems is ON DELETE RESTRICT (cascades from ShoppingLists)
        - PantryItems, Recipes, ShoppingLists, ConsumptionEvents -> Users are ON DELETE RESTRICT
        - ConsumptionEvents.recipe_id -> Recipes is ON DELETE SET NULL (preserves others' history)
        - Ingredients.created_by -> Users is ON DELETE SET NULL (preserves catalog entries)
        - UserPreferences & UserDietaryTags -> Users are ON DELETE CASCADE

        Delete order:
        1. ConsumptionEvents WHERE user_id = %s  (cascades ConsumptionItems)
        2. ShoppingLists WHERE user_id = %s      (cascades ShoppingListItems)
        3. PantryItems WHERE user_id = %s
        4. Recipes WHERE author_id = %s          (cascades RecipeIngredients/Tags, nulls others' recipe_id)
        5. Users WHERE user_id = %s              (cascades UserPreferences/UserDietaryTags, nulls Ingredients.created_by)
        """
        raw_id = uuid_to_db(user_id)
        with connection.cursor() as cursor:
            cursor.execute("DELETE FROM ConsumptionEvents WHERE user_id = %s", (raw_id,))
            cursor.execute("DELETE FROM ShoppingLists WHERE user_id = %s", (raw_id,))
            cursor.execute("DELETE FROM PantryItems WHERE user_id = %s", (raw_id,))
            cursor.execute("DELETE FROM Recipes WHERE author_id = %s", (raw_id,))
            cursor.execute("DELETE FROM Users WHERE user_id = %s", (raw_id,))
            return cursor.rowcount > 0
