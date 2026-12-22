"""Handwritten MySQL queries for consumption and reporting (FR-15--18)."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, ROUND_HALF_UP
import uuid

from smart_pantry.core.identifiers import uuid_to_db
from smart_pantry.models.account import coerce_uuid
from smart_pantry.models.consumption import (
    ConsumptionDeduction,
    ConsumptionEvent,
    ConsumptionEventCounts,
    ConsumptionHistoryPage,
    IngredientConsumptionTotal,
    IngredientInfo,
    PantryLotForConsumption,
    RecipeCookFrequency,
    RecipeForConsumption,
    RecipeRequirement,
    QUANTITY_SCALE,
    UnitInfo,
)


def _decimal(value) -> Decimal:
    return value if isinstance(value, Decimal) else Decimal(str(value))


def _unit_from_row(row, prefix: str = "") -> UnitInfo:
    return UnitInfo(
        unit_id=int(row[f"{prefix}unit_id"]),
        symbol=str(row[f"{prefix}unit_symbol"]),
        measurement_type=str(row[f"{prefix}measurement_type"]),
        base_multiplier=_decimal(row[f"{prefix}base_multiplier"]),
    )


def _deduction_from_row(row) -> ConsumptionDeduction:
    return ConsumptionDeduction(
        pantry_item_id=int(row["pantry_item_id"]),
        ingredient_id=int(row["ingredient_id"]),
        ingredient_name=str(row["ingredient_name"]),
        unit_id=int(row["unit_id"]),
        unit_symbol=str(row["unit_symbol"]),
        quantity_deducted=_decimal(row["quantity_deducted"]),
    )


def _event_from_row(row, deductions=()) -> ConsumptionEvent:
    corrected_by_raw = row.get("corrected_by")
    return ConsumptionEvent(
        event_id=int(row["event_id"]),
        user_id=coerce_uuid(row["user_id"]),
        recipe_id=int(row["recipe_id"]) if row["recipe_id"] is not None else None,
        recipe_title=str(row["recipe_title"]) if row.get("recipe_title") is not None else None,
        event_type=str(row["event_type"]),
        servings_cooked=(
            int(row["servings_cooked"])
            if row["servings_cooked"] is not None
            else None
        ),
        consumed_at=row["consumed_at"],
        deductions=tuple(deductions),
        corrected_at=row.get("corrected_at"),
        corrected_by=coerce_uuid(corrected_by_raw) if corrected_by_raw is not None else None,
    )


@dataclass(frozen=True)
class _FifoAllocation:
    pantry_item_id: int
    quantity: Decimal


class ConsumptionRepository:
    """Parameterized SQL only; transaction boundaries belong to the service."""

    @staticmethod
    def get_unit(connection, unit_id: int) -> UnitInfo | None:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT unit_id, symbol AS unit_symbol, measurement_type, base_multiplier
                FROM Units
                WHERE unit_id = %s
                LIMIT 1
                """,
                (unit_id,),
            )
            row = cursor.fetchone()
        return _unit_from_row(row) if row is not None else None

    @staticmethod
    def get_ingredient(connection, ingredient_id: int) -> IngredientInfo | None:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT i.ingredient_id, i.name,
                       u.unit_id AS default_unit_id,
                       u.symbol AS default_unit_symbol,
                       u.measurement_type AS default_measurement_type,
                       u.base_multiplier AS default_base_multiplier
                FROM Ingredients i
                JOIN Units u ON u.unit_id = i.default_unit_id
                WHERE i.ingredient_id = %s
                LIMIT 1
                """,
                (ingredient_id,),
            )
            row = cursor.fetchone()
        if row is None:
            return None
        return IngredientInfo(
            ingredient_id=int(row["ingredient_id"]),
            name=str(row["name"]),
            default_unit=_unit_from_row(row, "default_"),
        )

    @staticmethod
    def get_visible_recipe(
        connection, user_id: uuid.UUID, recipe_id: int
    ) -> RecipeForConsumption | None:
        raw_user_id = uuid_to_db(user_id)
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT recipe_id, title, base_servings
                FROM Recipes
                WHERE recipe_id = %s
                  AND (status = 'published' OR author_id = %s)
                LIMIT 1
                """,
                (recipe_id, raw_user_id),
            )
            recipe = cursor.fetchone()
            if recipe is None:
                return None

            cursor.execute(
                """
                SELECT ri.ingredient_id, i.name AS ingredient_name,
                       ri.required_quantity,
                       u.unit_id, u.symbol AS unit_symbol,
                       u.measurement_type, u.base_multiplier,
                       du.unit_id AS default_unit_id,
                       du.symbol AS default_unit_symbol,
                       du.measurement_type AS default_measurement_type,
                       du.base_multiplier AS default_base_multiplier
                FROM RecipeIngredients ri
                JOIN Ingredients i ON i.ingredient_id = ri.ingredient_id
                JOIN Units u ON u.unit_id = ri.unit_id
                JOIN Units du ON du.unit_id = i.default_unit_id
                WHERE ri.recipe_id = %s
                ORDER BY ri.ingredient_id
                """,
                (recipe_id,),
            )
            rows = cursor.fetchall()

        requirements = tuple(
            RecipeRequirement(
                ingredient_id=int(row["ingredient_id"]),
                ingredient_name=str(row["ingredient_name"]),
                unit=_unit_from_row(row),
                default_unit=_unit_from_row(row, "default_"),
                required_quantity=_decimal(row["required_quantity"]),
            )
            for row in rows
        )
        return RecipeForConsumption(
            recipe_id=int(recipe["recipe_id"]),
            title=str(recipe["title"]),
            base_servings=int(recipe["base_servings"]),
            requirements=requirements,
        )

    @staticmethod
    def lock_candidate_lots(
        connection,
        user_id: uuid.UUID,
        ingredient_ids: list[int] | tuple[int, ...],
        *,
        current_date: date,
        include_lot_ids: list[int] | tuple[int, ...] = (),
    ) -> list[PantryLotForConsumption]:
        """Lock usable candidate lots and any old lots needed for restoration."""
        ingredient_ids = tuple(sorted(set(ingredient_ids)))
        include_lot_ids = tuple(sorted(set(include_lot_ids)))
        if not ingredient_ids and not include_lot_ids:
            return []

        predicates: list[str] = []
        params: list[object] = [uuid_to_db(user_id)]
        if ingredient_ids:
            placeholders = ", ".join(["%s"] * len(ingredient_ids))
            predicates.append(
                f"(p.ingredient_id IN ({placeholders}) "
                "AND p.remaining_quantity > 0 "
                "AND (p.expiration_date IS NULL OR p.expiration_date >= %s))"
            )
            params.extend(ingredient_ids)
            params.append(current_date)
        if include_lot_ids:
            placeholders = ", ".join(["%s"] * len(include_lot_ids))
            predicates.append(f"p.pantry_item_id IN ({placeholders})")
            params.extend(include_lot_ids)

        with connection.cursor() as cursor:
            cursor.execute(
                f"""
                SELECT p.pantry_item_id, p.ingredient_id,
                       i.name AS ingredient_name,
                       p.initial_quantity, p.remaining_quantity,
                       p.expiration_date, p.created_at,
                       u.unit_id, u.symbol AS unit_symbol,
                       u.measurement_type, u.base_multiplier
                FROM PantryItems p
                JOIN Ingredients i ON i.ingredient_id = p.ingredient_id
                JOIN Units u ON u.unit_id = p.unit_id
                WHERE p.user_id = %s
                  AND ({' OR '.join(predicates)})
                ORDER BY p.ingredient_id, p.created_at, p.pantry_item_id
                FOR UPDATE
                """,
                tuple(params),
            )
            rows = cursor.fetchall()

        return [
            PantryLotForConsumption(
                pantry_item_id=int(row["pantry_item_id"]),
                ingredient_id=int(row["ingredient_id"]),
                ingredient_name=str(row["ingredient_name"]),
                unit=_unit_from_row(row),
                initial_quantity=_decimal(row["initial_quantity"]),
                remaining_quantity=_decimal(row["remaining_quantity"]),
                expiration_date=row["expiration_date"],
                created_at=row["created_at"],
            )
            for row in rows
        ]

    @staticmethod
    def fifo_allocations(
        connection,
        user_id: uuid.UUID,
        locked_lot_ids: list[int] | tuple[int, ...],
        requirements: list[tuple[int, str, Decimal]]
        | tuple[tuple[int, str, Decimal], ...],
        *,
        current_date: date,
        restoring_event_id: int | None = None,
    ) -> list[_FifoAllocation]:
        """Allocate requirements from already-locked lots using MySQL windows."""
        locked_lot_ids = tuple(sorted(set(locked_lot_ids)))
        requirements = tuple(requirements)
        if not locked_lot_ids or not requirements:
            return []

        requirement_rows = " UNION ALL ".join(
            [
                "SELECT %s AS ingredient_id, "
                "CAST(%s AS CHAR(16)) AS measurement_type, "
                "CAST(%s AS DECIMAL(30,12)) AS required_base_quantity"
            ]
            + [
                "SELECT %s, CAST(%s AS CHAR(16)), CAST(%s AS DECIMAL(30,12))"
                for _ in requirements[1:]
            ]
        )
        lot_placeholders = ", ".join(["%s"] * len(locked_lot_ids))
        params: list[object] = []
        for ingredient_id, measurement_type, required_base_quantity in requirements:
            params.extend(
                (ingredient_id, measurement_type, required_base_quantity)
            )
        params.extend(
            (
                restoring_event_id,
                uuid_to_db(user_id),
                *locked_lot_ids,
                current_date,
            )
        )

        with connection.cursor() as cursor:
            cursor.execute(
                f"""
                WITH requirements AS (
                    {requirement_rows}
                ),
                eligible_lots AS (
                    SELECT p.pantry_item_id, p.ingredient_id,
                           p.created_at, u.base_multiplier,
                           r.required_base_quantity,
                           p.remaining_quantity
                               + COALESCE(old_ci.quantity_deducted, 0)
                                   AS restored_quantity,
                           (p.remaining_quantity
                               + COALESCE(old_ci.quantity_deducted, 0))
                               * u.base_multiplier AS available_base
                    FROM PantryItems p
                    JOIN Units u ON u.unit_id = p.unit_id
                    JOIN requirements r
                      ON r.ingredient_id = p.ingredient_id
                     AND r.measurement_type = u.measurement_type
                    LEFT JOIN ConsumptionItems old_ci
                      ON old_ci.pantry_item_id = p.pantry_item_id
                     AND old_ci.event_id = %s
                    WHERE p.user_id = %s
                      AND p.pantry_item_id IN ({lot_placeholders})
                      AND (p.expiration_date IS NULL OR p.expiration_date >= %s)
                      AND p.remaining_quantity
                              + COALESCE(old_ci.quantity_deducted, 0) > 0
                    -- A locking read sees the balances committed by a transaction we
                    -- waited for in lock_candidate_lots; a plain read would use this
                    -- transaction's older snapshot and over-allocate. The rows are
                    -- already locked FOR UPDATE by us, so this adds no contention.
                    FOR SHARE OF p
                ),
                ranked_lots AS (
                    SELECT eligible_lots.*,
                           -- Running total minus this lot. MySQL 8.0.44 returns the
                           -- current row for a frame ending one row earlier when the
                           -- partition has a single row, instead of NULL.
                           SUM(available_base) OVER (
                               PARTITION BY ingredient_id
                               ORDER BY created_at, pantry_item_id
                               ROWS UNBOUNDED PRECEDING
                           ) - available_base AS prior_base
                    FROM eligible_lots
                ),
                allocated_lots AS (
                    SELECT ranked_lots.*,
                           LEAST(
                               available_base,
                               GREATEST(required_base_quantity - prior_base, 0)
                           ) AS allocated_base
                    FROM ranked_lots
                )
                -- Round each deduction up to the column's 6 places, capped at the
                -- lot's balance. Rounding to nearest can drop below the need
                -- (1 pc from a dozen lot: 0.083333 dozen = 0.999996 pc) and make
                -- the service report a shortage that does not exist.
                SELECT pantry_item_id,
                       LEAST(
                           CEILING(allocated_base / base_multiplier * 1000000)
                               * 0.000001,
                           restored_quantity
                       ) AS quantity
                FROM allocated_lots
                WHERE allocated_base > 0
                ORDER BY ingredient_id, created_at, pantry_item_id
                """,
                tuple(params),
            )
            rows = cursor.fetchall()

        return [
            _FifoAllocation(
                pantry_item_id=int(row["pantry_item_id"]),
                quantity=_decimal(row["quantity"]),
            )
            for row in rows
        ]

    @staticmethod
    def set_lot_remaining(
        connection,
        user_id: uuid.UUID,
        pantry_item_id: int,
        remaining_quantity: Decimal,
    ) -> None:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                UPDATE PantryItems
                SET remaining_quantity = %s
                WHERE pantry_item_id = %s AND user_id = %s
                """,
                (remaining_quantity, pantry_item_id, uuid_to_db(user_id)),
            )

    @staticmethod
    def insert_event(
        connection,
        user_id: uuid.UUID,
        *,
        event_type: str,
        recipe_id: int | None,
        servings_cooked: int | None,
    ) -> int:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO ConsumptionEvents
                    (user_id, recipe_id, event_type, servings_cooked)
                VALUES (%s, %s, %s, %s)
                """,
                (uuid_to_db(user_id), recipe_id, event_type, servings_cooked),
            )
            return int(cursor.lastrowid)

    @staticmethod
    def insert_deductions(
        connection,
        event_id: int,
        deductions: list[tuple[int, Decimal]],
    ) -> None:
        if not deductions:
            return
        with connection.cursor() as cursor:
            cursor.executemany(
                """
                INSERT INTO ConsumptionItems
                    (event_id, pantry_item_id, quantity_deducted)
                VALUES (%s, %s, %s)
                """,
                [(event_id, lot_id, quantity) for lot_id, quantity in deductions],
            )

    @staticmethod
    def lock_owned_event(
        connection, user_id: uuid.UUID, event_id: int
    ) -> ConsumptionEvent | None:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT event_id, user_id, recipe_id, event_type,
                       servings_cooked, consumed_at, corrected_at, corrected_by,
                       NULL AS recipe_title
                FROM ConsumptionEvents
                WHERE event_id = %s AND user_id = %s
                FOR UPDATE
                """,
                (event_id, uuid_to_db(user_id)),
            )
            row = cursor.fetchone()
        return _event_from_row(row) if row is not None else None

    @staticmethod
    def event_deductions(
        connection, user_id: uuid.UUID, event_id: int
    ) -> tuple[ConsumptionDeduction, ...]:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT ci.pantry_item_id, p.ingredient_id,
                       i.name AS ingredient_name,
                       p.unit_id, u.symbol AS unit_symbol,
                       ci.quantity_deducted
                FROM ConsumptionItems ci
                JOIN ConsumptionEvents e ON e.event_id = ci.event_id
                JOIN PantryItems p
                  ON p.pantry_item_id = ci.pantry_item_id
                 AND p.user_id = e.user_id
                JOIN Ingredients i ON i.ingredient_id = p.ingredient_id
                JOIN Units u ON u.unit_id = p.unit_id
                WHERE ci.event_id = %s AND e.user_id = %s
                ORDER BY p.ingredient_id, p.created_at, p.pantry_item_id
                """,
                (event_id, uuid_to_db(user_id)),
            )
            rows = cursor.fetchall()
        return tuple(_deduction_from_row(row) for row in rows)

    @staticmethod
    def update_event_header(
        connection,
        user_id: uuid.UUID,
        event_id: int,
        *,
        recipe_id: int | None,
        servings_cooked: int | None,
    ) -> None:
        raw_user_id = uuid_to_db(user_id)
        with connection.cursor() as cursor:
            cursor.execute(
                """
                UPDATE ConsumptionEvents
                SET recipe_id = %s,
                    servings_cooked = %s,
                    corrected_at = CURRENT_TIMESTAMP(6),
                    corrected_by = %s
                WHERE event_id = %s AND user_id = %s
                """,
                (recipe_id, servings_cooked, raw_user_id, event_id, raw_user_id),
            )

    @staticmethod
    def delete_deductions(
        connection, user_id: uuid.UUID, event_id: int
    ) -> None:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                DELETE ci
                FROM ConsumptionItems ci
                JOIN ConsumptionEvents e ON e.event_id = ci.event_id
                WHERE ci.event_id = %s AND e.user_id = %s
                """,
                (event_id, uuid_to_db(user_id)),
            )

    @staticmethod
    def delete_event(connection, user_id: uuid.UUID, event_id: int) -> None:
        with connection.cursor() as cursor:
            cursor.execute(
                "DELETE FROM ConsumptionEvents WHERE event_id = %s AND user_id = %s",
                (event_id, uuid_to_db(user_id)),
            )

    @staticmethod
    def get_owned_event(
        connection, user_id: uuid.UUID, event_id: int
    ) -> ConsumptionEvent | None:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT e.event_id, e.user_id, e.recipe_id, r.title AS recipe_title,
                       e.event_type, e.servings_cooked, e.consumed_at,
                       e.corrected_at, e.corrected_by
                FROM ConsumptionEvents e
                LEFT JOIN Recipes r ON r.recipe_id = e.recipe_id
                WHERE e.event_id = %s AND e.user_id = %s
                LIMIT 1
                """,
                (event_id, uuid_to_db(user_id)),
            )
            row = cursor.fetchone()
        if row is None:
            return None
        return _event_from_row(
            row,
            ConsumptionRepository.event_deductions(connection, user_id, event_id),
        )

    @staticmethod
    def form_choices(connection, user_id: uuid.UUID) -> dict[str, list[dict]]:
        """Visible recipes, ingredients, and units for consumption web forms."""
        raw_user_id = uuid_to_db(user_id)
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT recipe_id, title, base_servings
                FROM Recipes
                WHERE status = 'published' OR author_id = %s
                ORDER BY title ASC, recipe_id ASC
                LIMIT 500
                """,
                (raw_user_id,),
            )
            recipes = cursor.fetchall()
            cursor.execute(
                """
                SELECT i.ingredient_id, i.name, u.measurement_type
                FROM Ingredients i
                JOIN Units u ON u.unit_id = i.default_unit_id
                ORDER BY i.name ASC, i.ingredient_id ASC
                """
            )
            ingredients = cursor.fetchall()
            cursor.execute(
                """
                SELECT unit_id, symbol, full_name, measurement_type
                FROM Units
                ORDER BY measurement_type ASC, base_multiplier ASC, unit_id ASC
                """
            )
            units = cursor.fetchall()
        return {
            "recipes": list(recipes),
            "ingredients": list(ingredients),
            "units": list(units),
        }

    @staticmethod
    def history_for_user(
        connection,
        user_id: uuid.UUID,
        *,
        start_at: datetime | None,
        end_at: datetime | None,
        event_type: str | None,
        recipe_id: int | None,
        limit: int,
        offset: int,
    ) -> ConsumptionHistoryPage:
        conditions = ["e.user_id = %s"]
        params: list[object] = [uuid_to_db(user_id)]
        if start_at is not None:
            conditions.append("e.consumed_at >= %s")
            params.append(start_at)
        if end_at is not None:
            conditions.append("e.consumed_at < %s")
            params.append(end_at)
        if event_type is not None:
            conditions.append("e.event_type = %s")
            params.append(event_type)
        if recipe_id is not None:
            conditions.append("e.recipe_id = %s")
            params.append(recipe_id)
        where_sql = " AND ".join(conditions)

        with connection.cursor() as cursor:
            cursor.execute(
                f"SELECT COUNT(*) AS total FROM ConsumptionEvents e WHERE {where_sql}",
                tuple(params),
            )
            total = int(cursor.fetchone()["total"])
            cursor.execute(
                f"""
                SELECT e.event_id, e.user_id, e.recipe_id, r.title AS recipe_title,
                       e.event_type, e.servings_cooked, e.consumed_at,
                       e.corrected_at, e.corrected_by
                FROM ConsumptionEvents e
                LEFT JOIN Recipes r ON r.recipe_id = e.recipe_id
                WHERE {where_sql}
                ORDER BY e.consumed_at DESC, e.event_id DESC
                LIMIT %s OFFSET %s
                """,
                tuple(params + [limit, offset]),
            )
            event_rows = cursor.fetchall()

        if not event_rows:
            return ConsumptionHistoryPage((), total, limit, offset)

        event_ids = [int(row["event_id"]) for row in event_rows]
        placeholders = ", ".join(["%s"] * len(event_ids))
        with connection.cursor() as cursor:
            cursor.execute(
                f"""
                SELECT ci.event_id, ci.pantry_item_id, p.ingredient_id,
                       i.name AS ingredient_name, p.unit_id,
                       u.symbol AS unit_symbol, ci.quantity_deducted
                FROM ConsumptionItems ci
                JOIN ConsumptionEvents e ON e.event_id = ci.event_id
                JOIN PantryItems p
                  ON p.pantry_item_id = ci.pantry_item_id
                 AND p.user_id = e.user_id
                JOIN Ingredients i ON i.ingredient_id = p.ingredient_id
                JOIN Units u ON u.unit_id = p.unit_id
                WHERE ci.event_id IN ({placeholders}) AND e.user_id = %s
                ORDER BY ci.event_id, p.ingredient_id, p.created_at, p.pantry_item_id
                """,
                tuple(event_ids + [uuid_to_db(user_id)]),
            )
            detail_rows = cursor.fetchall()

        details_by_event: dict[int, list[ConsumptionDeduction]] = defaultdict(list)
        for row in detail_rows:
            details_by_event[int(row["event_id"])].append(_deduction_from_row(row))
        events = tuple(
            _event_from_row(row, details_by_event[int(row["event_id"])])
            for row in event_rows
        )
        return ConsumptionHistoryPage(events, total, limit, offset)

    @staticmethod
    def monthly_event_counts(
        connection, user_id: uuid.UUID, start_at: datetime, end_at: datetime
    ) -> ConsumptionEventCounts:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT COUNT(*) AS total,
                       COALESCE(SUM(event_type = 'cooking'), 0) AS cooking,
                       COALESCE(SUM(event_type = 'direct'), 0) AS direct
                FROM ConsumptionEvents
                WHERE user_id = %s AND consumed_at >= %s AND consumed_at < %s
                """,
                (uuid_to_db(user_id), start_at, end_at),
            )
            row = cursor.fetchone()
        return ConsumptionEventCounts(
            total=int(row["total"]),
            cooking=int(row["cooking"]),
            direct=int(row["direct"]),
        )

    @staticmethod
    def monthly_ingredient_totals(
        connection, user_id: uuid.UUID, start_at: datetime, end_at: datetime
    ) -> tuple[IngredientConsumptionTotal, ...]:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT i.ingredient_id, i.name AS ingredient_name,
                       du.unit_id, du.symbol AS unit_symbol,
                       SUM(ci.quantity_deducted * lu.base_multiplier)
                           / du.base_multiplier AS quantity
                FROM ConsumptionEvents e
                JOIN ConsumptionItems ci ON ci.event_id = e.event_id
                JOIN PantryItems p
                  ON p.pantry_item_id = ci.pantry_item_id
                 AND p.user_id = e.user_id
                JOIN Ingredients i ON i.ingredient_id = p.ingredient_id
                JOIN Units lu ON lu.unit_id = p.unit_id
                JOIN Units du ON du.unit_id = i.default_unit_id
                WHERE e.user_id = %s
                  AND e.consumed_at >= %s AND e.consumed_at < %s
                GROUP BY i.ingredient_id, i.name, du.unit_id, du.symbol, du.base_multiplier
                ORDER BY i.name, i.ingredient_id
                """,
                (uuid_to_db(user_id), start_at, end_at),
            )
            rows = cursor.fetchall()
        return tuple(
            IngredientConsumptionTotal(
                ingredient_id=int(row["ingredient_id"]),
                ingredient_name=str(row["ingredient_name"]),
                unit_id=int(row["unit_id"]),
                unit_symbol=str(row["unit_symbol"]),
                quantity=_decimal(row["quantity"]).quantize(
                    QUANTITY_SCALE, rounding=ROUND_HALF_UP
                ),
            )
            for row in rows
        )

    @staticmethod
    def monthly_recipe_frequencies(
        connection, user_id: uuid.UUID, start_at: datetime, end_at: datetime
    ) -> tuple[RecipeCookFrequency, ...]:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT r.recipe_id, r.title AS recipe_title, COUNT(*) AS cook_count
                FROM ConsumptionEvents e
                JOIN Recipes r ON r.recipe_id = e.recipe_id
                WHERE e.user_id = %s
                  AND e.event_type = 'cooking'
                  AND e.consumed_at >= %s AND e.consumed_at < %s
                GROUP BY r.recipe_id, r.title
                ORDER BY cook_count DESC, r.title, r.recipe_id
                """,
                (uuid_to_db(user_id), start_at, end_at),
            )
            rows = cursor.fetchall()
        return tuple(
            RecipeCookFrequency(
                recipe_id=int(row["recipe_id"]),
                recipe_title=str(row["recipe_title"]),
                cook_count=int(row["cook_count"]),
            )
            for row in rows
        )
