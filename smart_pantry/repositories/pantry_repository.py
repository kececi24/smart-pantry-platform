"""Handwritten parameterized SQL repository for owner-scoped PantryItems (FR-05)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal, ROUND_HALF_UP
import uuid

from smart_pantry.core.errors import ConflictError, ValidationError
from smart_pantry.core.identifiers import uuid_from_db, uuid_to_db
from smart_pantry.models.pantry import (
    DEFAULT_EXPIRY_ALERT_DAYS,
    LOT_STATUSES,
    QUANTITY_QUANTUM,
    IngredientInventoryTotal,
    InventoryStatusCounts,
    PantryLot,
    PantryLotCommand,
    SplitLotCommand,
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


def _coerce_decimal(value) -> Decimal | None:
    return Decimal(str(value)) if value is not None else None


_PANTRY_SELECT_COLUMNS = """
    p.pantry_item_id,
    p.user_id,
    p.ingredient_id,
    p.unit_id,
    p.parent_pantry_item_id,
    p.source_recipe_id,
    p.lot_code,
    p.barcode,
    p.brand,
    p.initial_quantity,
    p.remaining_quantity,
    p.fill_ratio,
    p.storage_location,
    p.storage_location_type,
    p.purchase_date,
    p.expiration_date,
    p.acquisition_type,
    p.condition_state,
    p.unit_cost,
    p.currency,
    p.purchased_from,
    p.notes,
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
"""


def _row_to_pantry_lot(
    row: dict,
    *,
    reference_date: date | None = None,
    expiry_alert_days: int = DEFAULT_EXPIRY_ALERT_DAYS,
) -> PantryLot:
    remaining = Decimal(str(row["remaining_quantity"]))
    expiration = _coerce_date(row.get("expiration_date"))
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
        base_multiplier=_coerce_decimal(row.get("base_multiplier")),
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
        parent_pantry_item_id=(
            int(row["parent_pantry_item_id"])
            if row.get("parent_pantry_item_id") is not None
            else None
        ),
        source_recipe_id=(
            int(row["source_recipe_id"])
            if row.get("source_recipe_id") is not None
            else None
        ),
        lot_code=row.get("lot_code"),
        barcode=row.get("barcode"),
        brand=row.get("brand"),
        fill_ratio=_coerce_decimal(row.get("fill_ratio")),
        storage_location_type=row.get("storage_location_type"),
        purchase_date=_coerce_date(row.get("purchase_date")),
        acquisition_type=str(row.get("acquisition_type") or "purchased"),
        condition_state=str(row.get("condition_state") or "unopened"),
        unit_cost=_coerce_decimal(row.get("unit_cost")),
        currency=row.get("currency"),
        purchased_from=row.get("purchased_from"),
        notes=row.get("notes"),
    )


def _quantize_decimal(value) -> Decimal:
    if value is None:
        return Decimal("0.000000")
    return Decimal(str(value)).quantize(QUANTITY_QUANTUM, rounding=ROUND_HALF_UP)


def _row_to_ingredient_total(row: dict) -> IngredientInventoryTotal:
    return IngredientInventoryTotal(
        ingredient_id=int(row["ingredient_id"]),
        ingredient_name=str(row["ingredient_name"]),
        ingredient_category=str(row["ingredient_category"]),
        measurement_type=str(row["measurement_type"]),
        canonical_unit_id=int(row["canonical_unit_id"]),
        canonical_unit_symbol=str(row["canonical_unit_symbol"]),
        usable_quantity=_quantize_decimal(row.get("usable_quantity")),
        available_quantity=_quantize_decimal(row.get("available_quantity")),
        expiring_quantity=_quantize_decimal(row.get("expiring_quantity")),
        expired_quantity=_quantize_decimal(row.get("expired_quantity")),
        usable_lot_count=int(row.get("usable_lot_count") or 0),
        expiring_lot_count=int(row.get("expiring_lot_count") or 0),
        expired_lot_count=int(row.get("expired_lot_count") or 0),
        depleted_lot_count=int(row.get("depleted_lot_count") or 0),
        unknown_expiry_lot_count=int(row.get("unknown_expiry_lot_count") or 0),
        earliest_usable_expiry=_coerce_date(row.get("earliest_usable_expiry")),
        incompatible_lot_count=int(row.get("incompatible_lot_count") or 0),
    )


class PantryRepository:
    """Owner-scoped raw SQL repository for PantryItems."""

    @staticmethod
    def _build_filter_conditions(
        user_id: uuid.UUID,
        *,
        ingredient_id: int | None = None,
        query: str | None = None,
        location: str | None = None,
        status: str | None = None,
        reference_date: date | None = None,
        expiry_alert_days: int = DEFAULT_EXPIRY_ALERT_DAYS,
    ) -> tuple[str, list[object], date, date]:
        today = reference_date or date.today()
        alert_cutoff = today + timedelta(days=max(0, int(expiry_alert_days)))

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
                conditions.append(
                    "(i.name LIKE %s ESCAPE '\\\\' OR p.storage_location LIKE %s ESCAPE '\\\\')"
                )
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

        return "WHERE " + " AND ".join(conditions), params, today, alert_cutoff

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

    def build_list_queries(
        self,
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
    ) -> tuple[str, tuple[object, ...], str, tuple[object, ...], date]:
        """Build parameterized count and deferred-join paginated lot SQL queries."""
        where_clause, params, today, _alert_cutoff = self._build_filter_conditions(
            user_id,
            ingredient_id=ingredient_id,
            query=query,
            location=location,
            status=status,
            reference_date=reference_date,
            expiry_alert_days=expiry_alert_days,
        )
        order_by = PANTRY_SORT_CLAUSES.get(sort, PANTRY_SORT_CLAUSES["expiry_asc"])
        cleaned_status = (status or "").strip().lower()
        needs_ingredient_join = bool((query or "").strip()) or sort == "ingredient_asc"
        if needs_ingredient_join:
            join_keyword = "STRAIGHT_JOIN" if ingredient_id is None else "INNER JOIN"
            inner_ingredient_join = (
                f"{join_keyword} Ingredients i ON i.ingredient_id = p.ingredient_id"
            )
        else:
            inner_ingredient_join = ""
        inner_order_by = (
            "p.expiration_date ASC, p.created_at ASC, p.pantry_item_id ASC"
            if sort == "expiry_asc" and cleaned_status in ("expiring", "expired")
            else order_by
        )
        safe_page = max(1, int(page))
        safe_per_page = max(1, min(100, int(per_page)))
        offset = (safe_page - 1) * safe_per_page

        count_sql = f"""
            SELECT COUNT(*) AS total
            FROM PantryItems p
            {inner_ingredient_join}
            {where_clause}
        """
        # Deferred join limits correlated reference-count subqueries to <= per_page rows.
        data_sql = f"""
            SELECT {_PANTRY_SELECT_COLUMNS}
            FROM (
                SELECT p.pantry_item_id
                FROM PantryItems p
                {inner_ingredient_join}
                {where_clause}
                ORDER BY {inner_order_by}
                LIMIT %s OFFSET %s
            ) page_ids
            INNER JOIN PantryItems p ON p.pantry_item_id = page_ids.pantry_item_id
            INNER JOIN Ingredients i ON i.ingredient_id = p.ingredient_id
            INNER JOIN Units u ON u.unit_id = p.unit_id
            INNER JOIN Units du ON du.unit_id = i.default_unit_id
            ORDER BY {order_by}
        """
        base_params = tuple(params)
        return count_sql, base_params, data_sql, base_params + (safe_per_page, offset), today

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
        count_sql, count_params, data_sql, data_params, today = self.build_list_queries(
            user_id,
            ingredient_id=ingredient_id,
            query=query,
            location=location,
            status=status,
            sort=sort,
            reference_date=reference_date,
            expiry_alert_days=expiry_alert_days,
            page=page,
            per_page=per_page,
        )

        with connection.cursor() as cursor:
            cursor.execute(count_sql, count_params)
            total = int((cursor.fetchone() or {}).get("total", 0))
            cursor.execute(data_sql, data_params)
            lots = [
                _row_to_pantry_lot(
                    row,
                    reference_date=today,
                    expiry_alert_days=expiry_alert_days,
                )
                for row in cursor.fetchall()
            ]
        return lots, total

    def get_status_counts(
        self,
        connection,
        user_id: uuid.UUID,
        *,
        ingredient_id: int | None = None,
        query: str | None = None,
        location: str | None = None,
        reference_date: date | None = None,
        expiry_alert_days: int = DEFAULT_EXPIRY_ALERT_DAYS,
    ) -> InventoryStatusCounts:
        """Return owner-scoped lot counts across available, expiring, expired, and depleted."""
        where_clause, filter_params, today, alert_cutoff = self._build_filter_conditions(
            user_id,
            ingredient_id=ingredient_id,
            query=query,
            location=location,
            status=None,
            reference_date=reference_date,
            expiry_alert_days=expiry_alert_days,
        )
        sql = f"""
            SELECT
                COALESCE(SUM(CASE
                    WHEN p.remaining_quantity > 0
                     AND (p.expiration_date IS NULL OR p.expiration_date > %s)
                    THEN 1 ELSE 0 END), 0) AS available_count,
                COALESCE(SUM(CASE
                    WHEN p.remaining_quantity > 0
                     AND p.expiration_date IS NOT NULL
                     AND p.expiration_date >= %s
                     AND p.expiration_date <= %s
                    THEN 1 ELSE 0 END), 0) AS expiring_count,
                COALESCE(SUM(CASE
                    WHEN p.remaining_quantity > 0
                     AND p.expiration_date IS NOT NULL
                     AND p.expiration_date < %s
                    THEN 1 ELSE 0 END), 0) AS expired_count,
                COALESCE(SUM(CASE
                    WHEN p.remaining_quantity = 0
                    THEN 1 ELSE 0 END), 0) AS depleted_count
            FROM PantryItems p
            INNER JOIN Ingredients i ON i.ingredient_id = p.ingredient_id
            {where_clause}
        """
        params = (alert_cutoff, today, alert_cutoff, today) + tuple(filter_params)
        with connection.cursor() as cursor:
            cursor.execute(sql, params)
            row = cursor.fetchone() or {}
        return InventoryStatusCounts(
            available=int(row.get("available_count") or 0),
            expiring=int(row.get("expiring_count") or 0),
            expired=int(row.get("expired_count") or 0),
            depleted=int(row.get("depleted_count") or 0),
        )

    def build_aggregation_query(
        self,
        user_id: uuid.UUID,
        *,
        ingredient_id: int | None = None,
        query: str | None = None,
        location: str | None = None,
        status: str | None = None,
        reference_date: date | None = None,
        expiry_alert_days: int = DEFAULT_EXPIRY_ALERT_DAYS,
    ) -> tuple[str, tuple[object, ...]]:
        """Build Milestone 2 Q-01 SQL for compatible-unit usable stock aggregation."""
        where_clause, filter_params, today, alert_cutoff = self._build_filter_conditions(
            user_id,
            ingredient_id=ingredient_id,
            query=query,
            location=location,
            status=status,
            reference_date=reference_date,
            expiry_alert_days=expiry_alert_days,
        )
        needs_ingredient_join = bool((query or "").strip())
        lot_agg_ingredient_join = (
            "INNER JOIN Ingredients i ON i.ingredient_id = p.ingredient_id"
            if needs_ingredient_join
            else ""
        )
        sql = f"""
            WITH lot_agg AS (
                SELECT
                    p.ingredient_id,
                    p.unit_id,
                    SUM(CASE
                        WHEN p.remaining_quantity > 0
                         AND (p.expiration_date IS NULL OR p.expiration_date >= %s)
                        THEN p.remaining_quantity
                        ELSE 0 END) AS usable_qty_raw,
                    SUM(CASE
                        WHEN p.remaining_quantity > 0
                         AND (p.expiration_date IS NULL OR p.expiration_date > %s)
                        THEN p.remaining_quantity
                        ELSE 0 END) AS available_qty_raw,
                    SUM(CASE
                        WHEN p.remaining_quantity > 0
                         AND p.expiration_date IS NOT NULL
                         AND p.expiration_date >= %s
                         AND p.expiration_date <= %s
                        THEN p.remaining_quantity
                        ELSE 0 END) AS expiring_qty_raw,
                    SUM(CASE
                        WHEN p.remaining_quantity > 0
                         AND p.expiration_date IS NOT NULL
                         AND p.expiration_date < %s
                        THEN p.remaining_quantity
                        ELSE 0 END) AS expired_qty_raw,
                    SUM(CASE
                        WHEN p.remaining_quantity > 0
                         AND (p.expiration_date IS NULL OR p.expiration_date >= %s)
                        THEN 1 ELSE 0 END) AS usable_lots_raw,
                    SUM(CASE
                        WHEN p.remaining_quantity > 0
                         AND p.expiration_date IS NOT NULL
                         AND p.expiration_date >= %s
                         AND p.expiration_date <= %s
                        THEN 1 ELSE 0 END) AS expiring_lots_raw,
                    SUM(CASE
                        WHEN p.remaining_quantity > 0
                         AND p.expiration_date IS NOT NULL
                         AND p.expiration_date < %s
                        THEN 1 ELSE 0 END) AS expired_lots_raw,
                    SUM(CASE
                        WHEN p.remaining_quantity = 0
                        THEN 1 ELSE 0 END) AS depleted_lots_raw,
                    SUM(CASE
                        WHEN p.remaining_quantity > 0
                         AND p.expiration_date IS NULL
                        THEN 1 ELSE 0 END) AS unknown_expiry_lots_raw,
                    SUM(CASE
                        WHEN p.remaining_quantity > 0
                        THEN 1 ELSE 0 END) AS positive_lots_raw,
                    MIN(CASE
                        WHEN p.remaining_quantity > 0
                         AND p.expiration_date IS NOT NULL
                         AND p.expiration_date >= %s
                        THEN p.expiration_date
                        ELSE NULL END) AS min_usable_expiry
                FROM PantryItems p
                {lot_agg_ingredient_join}
                {where_clause}
                GROUP BY p.ingredient_id, p.unit_id
            )
            SELECT
                i.ingredient_id,
                i.name AS ingredient_name,
                i.category AS ingredient_category,
                du.unit_id AS canonical_unit_id,
                du.symbol AS canonical_unit_symbol,
                du.measurement_type,
                COALESCE(SUM(CASE
                    WHEN u.measurement_type = du.measurement_type
                    THEN (a.usable_qty_raw * u.base_multiplier) / du.base_multiplier
                    ELSE 0 END), 0) AS usable_quantity,
                COALESCE(SUM(CASE
                    WHEN u.measurement_type = du.measurement_type
                    THEN (a.available_qty_raw * u.base_multiplier) / du.base_multiplier
                    ELSE 0 END), 0) AS available_quantity,
                COALESCE(SUM(CASE
                    WHEN u.measurement_type = du.measurement_type
                    THEN (a.expiring_qty_raw * u.base_multiplier) / du.base_multiplier
                    ELSE 0 END), 0) AS expiring_quantity,
                COALESCE(SUM(CASE
                    WHEN u.measurement_type = du.measurement_type
                    THEN (a.expired_qty_raw * u.base_multiplier) / du.base_multiplier
                    ELSE 0 END), 0) AS expired_quantity,
                COALESCE(SUM(CASE
                    WHEN u.measurement_type = du.measurement_type
                    THEN a.usable_lots_raw
                    ELSE 0 END), 0) AS usable_lot_count,
                COALESCE(SUM(CASE
                    WHEN u.measurement_type = du.measurement_type
                    THEN a.expiring_lots_raw
                    ELSE 0 END), 0) AS expiring_lot_count,
                COALESCE(SUM(CASE
                    WHEN u.measurement_type = du.measurement_type
                    THEN a.expired_lots_raw
                    ELSE 0 END), 0) AS expired_lot_count,
                COALESCE(SUM(a.depleted_lots_raw), 0) AS depleted_lot_count,
                COALESCE(SUM(CASE
                    WHEN u.measurement_type = du.measurement_type
                    THEN a.unknown_expiry_lots_raw
                    ELSE 0 END), 0) AS unknown_expiry_lot_count,
                COALESCE(SUM(CASE
                    WHEN u.measurement_type <> du.measurement_type
                    THEN a.positive_lots_raw
                    ELSE 0 END), 0) AS incompatible_lot_count,
                MIN(CASE
                    WHEN u.measurement_type = du.measurement_type
                    THEN a.min_usable_expiry
                    ELSE NULL END) AS earliest_usable_expiry
            FROM lot_agg a
            INNER JOIN Ingredients i ON i.ingredient_id = a.ingredient_id
            INNER JOIN Units u ON u.unit_id = a.unit_id
            INNER JOIN Units du ON du.unit_id = i.default_unit_id
            GROUP BY
                i.ingredient_id,
                i.name,
                i.category,
                du.unit_id,
                du.symbol,
                du.measurement_type
            ORDER BY
                (earliest_usable_expiry IS NULL) ASC,
                earliest_usable_expiry ASC,
                i.name ASC,
                i.ingredient_id ASC
        """
        params = (
            today,
            alert_cutoff,
            today,
            alert_cutoff,
            today,
            today,
            today,
            alert_cutoff,
            today,
            today,
        ) + tuple(filter_params)
        return sql, params

    def aggregate_usable_inventory(
        self,
        connection,
        user_id: uuid.UUID,
        *,
        ingredient_id: int | None = None,
        query: str | None = None,
        location: str | None = None,
        status: str | None = None,
        reference_date: date | None = None,
        expiry_alert_days: int = DEFAULT_EXPIRY_ALERT_DAYS,
    ) -> list[IngredientInventoryTotal]:
        """Execute Q-01 to aggregate compatible usable stock by canonical ingredient."""
        sql, params = self.build_aggregation_query(
            user_id,
            ingredient_id=ingredient_id,
            query=query,
            location=location,
            status=status,
            reference_date=reference_date,
            expiry_alert_days=expiry_alert_days,
        )
        with connection.cursor() as cursor:
            cursor.execute(sql, params)
            return [_row_to_ingredient_total(row) for row in cursor.fetchall()]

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
                f"""
                SELECT {_PANTRY_SELECT_COLUMNS}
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

    def lock_owned(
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
                SELECT pantry_item_id
                FROM PantryItems
                WHERE pantry_item_id = %s AND user_id = %s
                FOR UPDATE
                """,
                (int(pantry_item_id), uuid_to_db(user_id)),
            )
            if not cursor.fetchone():
                return None
        return self.get_owned(
            connection,
            user_id,
            pantry_item_id,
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
                        source_recipe_id,
                        lot_code,
                        barcode,
                        brand,
                        initial_quantity,
                        remaining_quantity,
                        storage_location,
                        storage_location_type,
                        purchase_date,
                        expiration_date,
                        acquisition_type,
                        condition_state,
                        unit_cost,
                        currency,
                        purchased_from,
                        notes
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    """,
                    (
                        uuid_to_db(user_id),
                        command.ingredient_id,
                        command.unit_id,
                        command.source_recipe_id,
                        command.lot_code,
                        command.barcode,
                        command.brand,
                        command.initial_quantity,
                        command.remaining_quantity,
                        command.storage_location,
                        command.storage_location_type,
                        command.purchase_date,
                        command.expiration_date,
                        command.acquisition_type,
                        command.condition_state,
                        command.unit_cost,
                        command.currency,
                        command.purchased_from,
                        command.notes,
                    ),
                )
                lot_id = int(cursor.lastrowid)
        except Exception as exc:
            code = _mysql_error_code(exc)
            if code == 1062:
                raise ConflictError(
                    "A pantry lot with that lot code already exists.",
                    field_errors={"lot_code": "This lot code is already in use in your pantry."},
                ) from exc
            if code in {1452, 3819, 4025}:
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
                        source_recipe_id = %s,
                        lot_code = %s,
                        barcode = %s,
                        brand = %s,
                        initial_quantity = %s,
                        remaining_quantity = %s,
                        storage_location = %s,
                        storage_location_type = %s,
                        purchase_date = %s,
                        expiration_date = %s,
                        acquisition_type = %s,
                        condition_state = %s,
                        unit_cost = %s,
                        currency = %s,
                        purchased_from = %s,
                        notes = %s
                    WHERE pantry_item_id = %s AND user_id = %s
                    """,
                    (
                        command.ingredient_id,
                        command.unit_id,
                        command.source_recipe_id,
                        command.lot_code,
                        command.barcode,
                        command.brand,
                        command.initial_quantity,
                        command.remaining_quantity,
                        command.storage_location,
                        command.storage_location_type,
                        command.purchase_date,
                        command.expiration_date,
                        command.acquisition_type,
                        command.condition_state,
                        command.unit_cost,
                        command.currency,
                        command.purchased_from,
                        command.notes,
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
            code = _mysql_error_code(exc)
            if code == 1062:
                raise ConflictError(
                    "A pantry lot with that lot code already exists.",
                    field_errors={"lot_code": "This lot code is already in use in your pantry."},
                ) from exc
            if code in {1452, 3819, 4025}:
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

    def split_owned_lot(
        self,
        connection,
        user_id: uuid.UUID,
        parent_lot: PantryLot,
        command: SplitLotCommand,
        *,
        reference_date: date | None = None,
        expiry_alert_days: int = DEFAULT_EXPIRY_ALERT_DAYS,
    ) -> tuple[PantryLot, PantryLot]:
        user_bytes = uuid_to_db(user_id)
        try:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    UPDATE PantryItems
                    SET remaining_quantity = remaining_quantity - %s
                    WHERE pantry_item_id = %s
                      AND user_id = %s
                      AND remaining_quantity > %s
                    """,
                    (
                        command.quantity,
                        parent_lot.pantry_item_id,
                        user_bytes,
                        command.quantity,
                    ),
                )
                if cursor.rowcount == 0:
                    raise ValidationError(
                        "Split quantity must be less than the remaining quantity.",
                        field_errors={"quantity": "Split quantity exceeds available balance."},
                    )
                cursor.execute(
                    """
                    INSERT INTO PantryItems (
                        user_id,
                        ingredient_id,
                        unit_id,
                        parent_pantry_item_id,
                        source_recipe_id,
                        lot_code,
                        barcode,
                        brand,
                        initial_quantity,
                        remaining_quantity,
                        storage_location,
                        storage_location_type,
                        purchase_date,
                        expiration_date,
                        acquisition_type,
                        condition_state,
                        unit_cost,
                        currency,
                        purchased_from,
                        notes
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'split', %s, %s, %s, %s, %s)
                    """,
                    (
                        user_bytes,
                        parent_lot.ingredient_id,
                        parent_lot.unit_id,
                        parent_lot.pantry_item_id,
                        parent_lot.source_recipe_id,
                        command.lot_code,
                        parent_lot.barcode,
                        parent_lot.brand,
                        command.quantity,
                        command.quantity,
                        command.storage_location,
                        command.storage_location_type or parent_lot.storage_location_type,
                        parent_lot.purchase_date,
                        parent_lot.expiration_date,
                        command.condition_state,
                        parent_lot.unit_cost,
                        parent_lot.currency,
                        parent_lot.purchased_from,
                        command.notes if command.notes is not None else parent_lot.notes,
                    ),
                )
                child_id = int(cursor.lastrowid)
        except Exception as exc:
            code = _mysql_error_code(exc)
            if code == 1062:
                raise ConflictError(
                    "A pantry lot with that lot code already exists.",
                    field_errors={"lot_code": "This lot code is already in use in your pantry."},
                ) from exc
            if code in {1452, 3819, 4025}:
                raise ValidationError(
                    "Split lot violates pantry quantity or attribute constraints."
                ) from exc
            raise

        updated_parent = self.get_owned(
            connection,
            user_id,
            parent_lot.pantry_item_id,
            reference_date=reference_date,
            expiry_alert_days=expiry_alert_days,
        )
        created_child = self.get_owned(
            connection,
            user_id,
            child_id,
            reference_date=reference_date,
            expiry_alert_days=expiry_alert_days,
        )
        assert updated_parent is not None and created_child is not None
        return updated_parent, created_child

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
