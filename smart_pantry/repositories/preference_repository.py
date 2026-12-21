"""Raw-SQL repository for UserPreferences and UserDietaryTags.

Repositories do NOT commit or roll back; services own transaction boundaries.
All queries use handwritten parameterized SQL with %s placeholders.
"""

from __future__ import annotations

from typing import Sequence
import uuid

from smart_pantry.core.errors import NotFoundError, ValidationError
from smart_pantry.core.identifiers import uuid_to_db
from smart_pantry.models.account import (
    DEFAULT_EXPIRY_ALERT_DAYS,
    DEFAULT_SORT_ORDER,
    DietaryTag,
    UserPreference,
    coerce_uuid,
    validate_preferences,
)


def _is_fk_error(exc: Exception) -> bool:
    return bool(getattr(exc, "args", None) and exc.args[0] == 1452)


class PreferenceRepository:
    """Handwritten parameterized SQL queries for UserPreferences and UserDietaryTags."""

    @staticmethod
    def list_all_dietary_tags(connection) -> list[DietaryTag]:
        """Return all rows from DietaryTags ordered by name ASC."""
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT tag_id, name FROM DietaryTags ORDER BY name ASC"
            )
            rows = cursor.fetchall()
        return [DietaryTag(tag_id=int(row["tag_id"]), name=str(row["name"])) for row in rows]

    @staticmethod
    def get_for_user(connection, user_id: uuid.UUID) -> UserPreference | None:
        """Return the user's UserPreferences row together with their selected DietaryTags."""
        raw_id = uuid_to_db(user_id)
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT user_id, expiry_alert_days, preferred_sort_order,
                       default_mass_unit_id, default_volume_unit_id, updated_at
                FROM UserPreferences
                WHERE user_id = %s LIMIT 1
                """,
                (raw_id,),
            )
            pref_row = cursor.fetchone()

        if pref_row is None:
            return None

        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT dt.tag_id, dt.name FROM UserDietaryTags udt INNER JOIN DietaryTags dt ON dt.tag_id = udt.tag_id WHERE udt.user_id = %s ORDER BY dt.name ASC",
                (raw_id,)
            )
            tag_rows = cursor.fetchall()

        tags = tuple(
            DietaryTag(tag_id=int(row["tag_id"]), name=str(row["name"]))
            for row in tag_rows
        )
        mass_unit = pref_row.get("default_mass_unit_id")
        vol_unit = pref_row.get("default_volume_unit_id")
        return UserPreference(
            user_id=coerce_uuid(pref_row["user_id"]),
            expiry_alert_days=int(pref_row["expiry_alert_days"]),
            preferred_sort_order=str(pref_row["preferred_sort_order"]),
            dietary_tags=tags,
            updated_at=pref_row.get("updated_at"),
            default_mass_unit_id=int(mass_unit) if mass_unit is not None else None,
            default_volume_unit_id=int(vol_unit) if vol_unit is not None else None,
        )

    @staticmethod
    def list_unit_default_options(connection) -> dict[str, list[dict]]:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT unit_id, symbol, full_name, measurement_type
                FROM Units
                WHERE measurement_type IN ('mass', 'volume') AND is_active = 1
                ORDER BY measurement_type ASC, base_multiplier ASC, unit_id ASC
                """
            )
            rows = cursor.fetchall()
        return {
            "mass": [r for r in rows if r["measurement_type"] == "mass"],
            "volume": [r for r in rows if r["measurement_type"] == "volume"],
        }

    @staticmethod
    def get_active_unit_measurement_type(connection, unit_id: int) -> str | None:
        """Return measurement_type for an active unit, or None if missing/inactive."""
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT measurement_type
                FROM Units
                WHERE unit_id = %s AND is_active = 1
                LIMIT 1
                """,
                (unit_id,),
            )
            row = cursor.fetchone()
        return str(row["measurement_type"]) if row else None

    @staticmethod
    def update_for_user(
        connection,
        user_id: uuid.UUID,
        *,
        expiry_alert_days: int,
        preferred_sort_order: str,
        default_mass_unit_id: int | None = None,
        default_volume_unit_id: int | None = None,
    ) -> UserPreference:
        """Update scalar preference fields for user_id and return the reloaded UserPreference."""
        days, sort_order = validate_preferences(expiry_alert_days, preferred_sort_order)
        raw_id = uuid_to_db(user_id)

        try:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    UPDATE UserPreferences
                    SET expiry_alert_days = %s,
                        preferred_sort_order = %s,
                        default_mass_unit_id = %s,
                        default_volume_unit_id = %s
                    WHERE user_id = %s
                    """,
                    (days, sort_order, default_mass_unit_id, default_volume_unit_id, raw_id),
                )
                affected = cursor.rowcount
        except Exception as exc:
            if _is_fk_error(exc):
                raise ValidationError(
                    "Selected default measurement unit does not exist.",
                    field_errors={"default_mass_unit_id": "Choose a valid measurement unit."},
                ) from exc
            raise

        reloaded = PreferenceRepository.get_for_user(connection, user_id)
        if affected == 0 and reloaded is None:
            raise NotFoundError("User preferences not found.")
        assert reloaded is not None
        return reloaded

    @staticmethod
    def replace_tags(
        connection,
        user_id: uuid.UUID,
        tag_ids: Sequence[int],
    ) -> tuple[DietaryTag, ...]:
        """Replace all UserDietaryTags for user_id inside the caller's transaction."""
        unique_ids = sorted({int(tag_id) for tag_id in tag_ids})
        raw_id = uuid_to_db(user_id)

        try:
            with connection.cursor() as cursor:
                cursor.execute(
                    "DELETE FROM UserDietaryTags WHERE user_id = %s",
                    (raw_id,),
                )

                if unique_ids:
                    cursor.executemany(
                        "INSERT INTO UserDietaryTags (user_id, tag_id) VALUES (%s, %s)",
                        [(raw_id, tid) for tid in unique_ids]
                    )
        except Exception as exc:
            if _is_fk_error(exc):
                raise ValidationError(
                    "One or more selected dietary tags do not exist.",
                    field_errors={"tag_ids": "Contains an unknown dietary tag."},
                ) from exc
            raise

        reloaded = PreferenceRepository.get_for_user(connection, user_id)
        if reloaded is None:
            raise NotFoundError("User preferences not found.")
        return reloaded.dietary_tags

    @staticmethod
    def reset_for_user(connection, user_id: uuid.UUID) -> UserPreference:
        """Restore default preference settings and clear all UserDietaryTags."""
        PreferenceRepository.update_for_user(
            connection,
            user_id,
            expiry_alert_days=DEFAULT_EXPIRY_ALERT_DAYS,
            preferred_sort_order=DEFAULT_SORT_ORDER,
            default_mass_unit_id=None,
            default_volume_unit_id=None,
        )
        PreferenceRepository.replace_tags(connection, user_id, ())
        reloaded = PreferenceRepository.get_for_user(connection, user_id)
        assert reloaded is not None
        return reloaded
