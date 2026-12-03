"""Handwritten parameterized SQL repository for owner-scoped PantryItems (FR-05)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal
import uuid

from smart_pantry.core.errors import ValidationError
from smart_pantry.core.identifiers import uuid_from_db, uuid_to_db
from smart_pantry.models.pantry import (
    DEFAULT_EXPIRY_ALERT_DAYS,
    LOT_STATUSES,
    PantryLot,
    PantryLotCommand,
    classify_lot_status,
)


PANTRY_SORT_CLAUSES: dict[str, str] = {
    "expiry_asc": "p.expiration_date IS NULL ASC, p.expiration_date ASC, p.created_at ASC, p.pantry_item_id ASC",
    "expiry_desc": "p.expiration_date IS NULL ASC, p.expiration_date DESC, p.pantry_item_id DESC",
    "ingredient_asc": "i.name ASC, p.expiration_date IS NULL ASC, p.expiration_date ASC, p.pantry_item_id ASC",
    "location_asc": "p.storage_location ASC, i.name ASC, p.pantry_item_id ASC",
    "newest": "p.created_at DESC, p.pantry_item_id DESC",
    "remaining_desc": "p.remaining_quantity DESC, p.pantry_item_id ASC",
}


@dataclass(frozen=True)
class LotProtectionState:
    consumption_ref_count: int = 0
    total_deducted: Decimal = Decimal("0")
    purchase_ref_count: int = 0

    @property
    def is_referenced(self) -> bool:
        return self.consumption_ref_count > 0 or self.purchase_ref_count > 0


def _mysql_error_code(exc: Exception) -> int | None:
    if exc.args and isinstance(exc.args[0], int):
        return exc.args[0]
    return None


def _coerce_date(value) -> date | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value))


def _row_to_pantry_lot(
    row: dict,
    *,
    reference_date: date | None = None,
    expiry_alert_days: int = DEFAULT_EXPIRY_ALERT_DAYS,
) -> PantryLot:
    remaining = Decimal(str(row["remaining_quantity"]))
    expiration = _coerce_date(row.get("expiration_date"))
    raw_multiplier = row.get("base_multiplier")
    return PantryLot(
        pantry_item_id=int(row["pantry_item_id"]),
        user_id=uuid_from_db(bytes(row["user_id"])),
        ingredient_id=int(row["ingredient_id"]),
        unit_id=int(row["unit_id"]),
        initial_quantity=Decimal(str(row["initial_quantity"])),
        remaining_quantity=remaining,
        storage_location=str(row["storage_location"]),
        expiration_date=expiration,
        created_at=row.get("created_at"),
        updated_at=row.get("updated_at"),
        ingredient_name=str(row.get("ingredient_name") or ""),
        ingredient_category=str(row.get("ingredient_category") or ""),
        unit_symbol=str(row.get("unit_symbol") or ""),
        unit_full_name=str(row.get("unit_full_name") or ""),
        measurement_type=str(row.get("measurement_type") or ""),
        base_multiplier=(
            Decimal(str(raw_multiplier)) if raw_multiplier is not None else None
        ),
        default_unit_id=(
            int(row["default_unit_id"])
            if row.get("default_unit_id") is not None
            else None
        ),
        default_unit_symbol=str(row.get("default_unit_symbol") or ""),
        status=classify_lot_status(
            remaining,
            expiration,
            reference_date=reference_date,
            expiry_alert_days=expiry_alert_days,
        ),
        consumption_ref_count=int(row.get("consumption_ref_count", 0)),
        purchase_ref_count=int(row.get("purchase_ref_count", 0)),
    )


class PantryRepository:
    """Owner-scoped raw SQL repository for PantryItems."""

    def get_user_expiry_alert_days(self, connection, user_id: uuid.UUID) -> int:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT expiry_alert_days
                FROM UserPreferences
                WHERE user_id = %s
                """,
                (uuid_to_db(user_id),),
            )
            row = cursor.fetchone()
        if not row or row.get("expiry_alert_days") is None:
            return DEFAULT_EXPIRY_ALERT_DAYS
        return int(row["expiry_alert_days"])

    def list_locations_for_user(self, connection, user_id: uuid.UUID) -> list[str]:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT DISTINCT storage_location
                FROM PantryItems
                WHERE user_id = %s
                ORDER BY storage_location ASC
                """,
                (uuid_to_db(user_id),),
            )
            return [str(row["storage_location"]) for row in cursor.fetchall()]

    def list_for_user(
        self,
        connection,
        user_id: uuid.UUID,
        *,
        ingredient_id: int | None = None,
        query: str | None = None,
        location: str | None = None,
        status: str | None = None,
        sort: str = "expiry_asc",
        reference_date: date | None = None,
        expiry_alert_days: int = DEFAULT_EXPIRY_ALERT_DAYS,
        page: int = 1,
        per_page: int = 25,
    ) -> tuple[list[PantryLot], int]:
        today = reference_date or date.today()
        alert_cutoff = today + timedelta(days=max(0, int(expiry_alert_days)))
        order_by = PANTRY_SORT_CLAUSES.get(sort, PANTRY_SORT_CLAUSES["expiry_asc"])

        conditions: list[str] = ["p.user_id = %s"]
        params: list[object] = [uuid_to_db(user_id)]

        if ingredient_id is not None:
            conditions.append("p.ingredient_id = %s")
            params.append(int(ingredient_id))

        if query:
            cleaned = query.strip()
            if cleaned:
                escaped = (
                    cleaned.replace("\\", "\\\\")
                    .replace("%", "\\%")
                    .replace("_", "\\_")
                )
                conditions.append("(i.name LIKE %s ESCAPE '\\\\' OR p.storage_location LIKE %s ESCAPE '\\\\')")
                like_term = f"%{escaped}%"
                params.extend([like_term, like_term])

        if location:
            cleaned_loc = location.strip()
            if cleaned_loc:
                conditions.append("p.storage_location = %s")
                params.append(cleaned_loc)

        cleaned_status = (status or "").strip().lower()
        if cleaned_status in LOT_STATUSES:
            if cleaned_status == "depleted":
                conditions.append("p.remaining_quantity = 0")
            elif cleaned_status == "expired":
                conditions.append(
                    "p.remaining_quantity > 0 AND p.expiration_date IS NOT NULL AND p.expiration_date < %s"
                )
                params.append(today)
            elif cleaned_status == "expiring":
                conditions.append(
                    "p.remaining_quantity > 0 AND p.expiration_date IS NOT NULL "
                    "AND p.expiration_date >= %s AND p.expiration_date <= %s"
                )
                params.extend([today, alert_cutoff])
            elif cleaned_status == "available":
                conditions.append(
                    "p.remaining_quantity > 0 AND (p.expiration_date IS NULL OR p.expiration_date > %s)"
                )
                params.append(alert_cutoff)

        where_clause = "WHERE " + " AND ".join(conditions)
        safe_page = max(1, int(page))
        safe_per_page = max(1, min(100, int(per_page)))
        offset = (safe_page - 1) * safe_per_page

        count_sql = f"""
            SELECT COUNT(*) AS total
            FROM PantryItems p
            INNER JOIN Ingredients i ON i.ingredient_id = p.ingredient_id
            {where_clause}
        """
        data_sql = f"""
            SELECT
                p.pantry_item_id,
                p.user_id,
                p.ingredient_id,
                p.unit_id,
                p.initial_quantity,
                p.remaining_quantity,
                p.storage_location,
                p.expiration_date,
                p.created_at,
                p.updated_at,
                i.name AS ingredient_name,
                i.category AS ingredient_category,
                i.default_unit_id,
                du.symbol AS default_unit_symbol,
                u.symbol AS unit_symbol,
                u.full_name AS unit_full_name,
                u.measurement_type,
                u.base_multiplier,
                (SELECT COUNT(*) FROM ConsumptionItems ci WHERE ci.pantry_item_id = p.pantry_item_id) AS consumption_ref_count,
                (SELECT COUNT(*) FROM ShoppingListItems sli WHERE sli.purchased_pantry_item_id = p.pantry_item_id) AS purchase_ref_count
            FROM PantryItems p
            INNER JOIN Ingredients i ON i.ingredient_id = p.ingredient_id
            INNER JOIN Units u ON u.unit_id = p.unit_id
            INNER JOIN Units du ON du.unit_id = i.default_unit_id
            {where_clause}
            ORDER BY {order_by}
            LIMIT %s OFFSET %s
        """

        with connection.cursor() as cursor:
            cursor.execute(count_sql, tuple(params))
            total = int((cursor.fetchone() or {}).get("total", 0))
            cursor.execute(data_sql, tuple(params) + (safe_per_page, offset))
            lots = [
                _row_to_pantry_lot(
                    row,
                    reference_date=today,
                    expiry_alert_days=expiry_alert_days,
                )
                for row in cursor.fetchall()
            ]
        return lots, total

    def get_owned(
        self,
        connection,
        user_id: uuid.UUID,
        pantry_item_id: int,
        *,
        reference_date: date | None = None,
        expiry_alert_days: int = DEFAULT_EXPIRY_ALERT_DAYS,
    ) -> PantryLot | None:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT
                    p.pantry_item_id,
                    p.user_id,
                    p.ingredient_id,
                    p.unit_id,
                    p.initial_quantity,
                    p.remaining_quantity,
                    p.storage_location,
                    p.expiration_date,
                    p.created_at,
                    p.updated_at,
                    i.name AS ingredient_name,
                    i.category AS ingredient_category,
                    i.default_unit_id,
                    du.symbol AS default_unit_symbol,
                    u.symbol AS unit_symbol,
                    u.full_name AS unit_full_name,
                    u.measurement_type,
                    u.base_multiplier,
                    (SELECT COUNT(*) FROM ConsumptionItems ci WHERE ci.pantry_item_id = p.pantry_item_id) AS consumption_ref_count,
                    (SELECT COUNT(*) FROM ShoppingListItems sli WHERE sli.purchased_pantry_item_id = p.pantry_item_id) AS purchase_ref_count
                FROM PantryItems p
                INNER JOIN Ingredients i ON i.ingredient_id = p.ingredient_id
                INNER JOIN Units u ON u.unit_id = p.unit_id
                INNER JOIN Units du ON du.unit_id = i.default_unit_id
                WHERE p.pantry_item_id = %s AND p.user_id = %s
                """,
                (int(pantry_item_id), uuid_to_db(user_id)),
            )
            row = cursor.fetchone()
        if not row:
            return None
        return _row_to_pantry_lot(
            row,
            reference_date=reference_date,
            expiry_alert_days=expiry_alert_days,
        )

    def get_lot_protection_state(
        self,
        connection,
        user_id: uuid.UUID,
        pantry_item_id: int,
    ) -> LotProtectionState:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT
                    COUNT(ci.pantry_item_id) AS consumption_ref_count,
                    COALESCE(SUM(ci.quantity_deducted), 0) AS total_deducted,
                    (
                        SELECT COUNT(*)
                        FROM ShoppingListItems sli
                        WHERE sli.purchased_pantry_item_id = p.pantry_item_id
                    ) AS purchase_ref_count
                FROM PantryItems p
                LEFT JOIN ConsumptionItems ci ON ci.pantry_item_id = p.pantry_item_id
                WHERE p.pantry_item_id = %s AND p.user_id = %s
                GROUP BY p.pantry_item_id
                """,
                (int(pantry_item_id), uuid_to_db(user_id)),
            )
            row = cursor.fetchone()
        if not row:
            return LotProtectionState()
        return LotProtectionState(
            consumption_ref_count=int(row["consumption_ref_count"]),
            total_deducted=Decimal(str(row["total_deducted"])),
            purchase_ref_count=int(row["purchase_ref_count"]),
        )

    def create_lot(
        self,
        connection,
        user_id: uuid.UUID,
        command: PantryLotCommand,
        *,
        reference_date: date | None = None,
        expiry_alert_days: int = DEFAULT_EXPIRY_ALERT_DAYS,
    ) -> PantryLot:
        try:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    INSERT INTO PantryItems (
                        user_id,
                        ingredient_id,
                        unit_id,
                        initial_quantity,
                        remaining_quantity,
                        storage_location,
                        expiration_date
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s)
                    """,
                    (
                        uuid_to_db(user_id),
                        command.ingredient_id,
                        command.unit_id,
                        command.initial_quantity,
                        command.remaining_quantity,
                        command.storage_location,
                        command.expiration_date,
                    ),
                )
                lot_id = int(cursor.lastrowid)
        except Exception as exc:
            if _mysql_error_code(exc) in {1452, 3819, 4025}:
                raise ValidationError(
                    "Pantry lot violates ingredient, unit, or quantity constraints."
                ) from exc
            raise

        created = self.get_owned(
            connection,
            user_id,
            lot_id,
            reference_date=reference_date,
            expiry_alert_days=expiry_alert_days,
        )
        assert created is not None
        return created

    def update_owned(
        self,
        connection,
        user_id: uuid.UUID,
        pantry_item_id: int,
        command: PantryLotCommand,
        *,
        reference_date: date | None = None,
        expiry_alert_days: int = DEFAULT_EXPIRY_ALERT_DAYS,
    ) -> PantryLot | None:
        try:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    UPDATE PantryItems
                    SET ingredient_id = %s,
                        unit_id = %s,
                        initial_quantity = %s,
                        remaining_quantity = %s,
                        storage_location = %s,
                        expiration_date = %s
                    WHERE pantry_item_id = %s AND user_id = %s
                    """,
                    (
                        command.ingredient_id,
                        command.unit_id,
                        command.initial_quantity,
                        command.remaining_quantity,
                        command.storage_location,
                        command.expiration_date,
                        int(pantry_item_id),
                        uuid_to_db(user_id),
                    ),
                )
                if cursor.rowcount == 0:
                    existing = self.get_owned(
                        connection,
                        user_id,
                        pantry_item_id,
                        reference_date=reference_date,
                        expiry_alert_days=expiry_alert_days,
                    )
                    if existing is None:
                        return None
        except Exception as exc:
            if _mysql_error_code(exc) in {1452, 3819, 4025}:
                raise ValidationError(
                    "Updated pantry lot violates ingredient, unit, or quantity constraints."
                ) from exc
            raise

        return self.get_owned(
            connection,
            user_id,
            pantry_item_id,
            reference_date=reference_date,
            expiry_alert_days=expiry_alert_days,
        )

    def delete_owned(
        self,
        connection,
        user_id: uuid.UUID,
        pantry_item_id: int,
    ) -> bool:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                DELETE FROM PantryItems
                WHERE pantry_item_id = %s
                  AND user_id = %s
                  AND remaining_quantity = 0
                """,
                (int(pantry_item_id), uuid_to_db(user_id)),
            )
            return cursor.rowcount > 0
