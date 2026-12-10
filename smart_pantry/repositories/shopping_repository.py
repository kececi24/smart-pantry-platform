"""Handwritten MySQL queries for shopping and purchases (FR-11--14).

Repositories do not commit or roll back; ShoppingService owns transactions.
Every list and item SELECT, UPDATE, and DELETE filters by the owner (NFR-02).
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal, ROUND_HALF_UP, ROUND_UP
import uuid

from smart_pantry.core.errors import ConflictError
from smart_pantry.core.identifiers import uuid_to_db
from smart_pantry.models.pantry import QUANTITY_QUANTUM
from smart_pantry.models.shopping import (
    RecipeNeed,
    ShoppingList,
    ShoppingListItem,
)


_DUPLICATE_KEY = 1062


def _list_from_row(row) -> ShoppingList:
    return ShoppingList(
        list_id=int(row["list_id"]),
        title=str(row["title"]),
        status=str(row["status"]),
        created_at=row["created_at"],
        updated_at=row.get("updated_at"),
        item_count=int(row.get("item_count") or 0),
        purchased_count=int(row.get("purchased_count") or 0),
        confirmed_count=int(row.get("confirmed_count") or 0),
    )


def _item_from_row(row) -> ShoppingListItem:
    lot_id = row["purchased_pantry_item_id"]
    source_id = row.get("source_recipe_id")
    return ShoppingListItem(
        list_id=int(row["list_id"]),
        ingredient_id=int(row["ingredient_id"]),
        ingredient_name=str(row["ingredient_name"]),
        unit_id=int(row["unit_id"]),
        unit_symbol=str(row["unit_symbol"]),
        base_multiplier=row["base_multiplier"],
        quantity=row["quantity"],
        is_purchased=bool(row["is_purchased"]),
        purchased_pantry_item_id=None if lot_id is None else int(lot_id),
        source_recipe_id=None if source_id is None else int(source_id),
        source_recipe_title=row.get("source_recipe_title"),
        created_at=row.get("created_at"),
        updated_at=row.get("updated_at"),
    )


# The source recipe title is shown only while the member may still see the recipe.
_ITEM_SELECT = """
    SELECT i.list_id, i.ingredient_id, g.name AS ingredient_name,
           i.unit_id, u.symbol AS unit_symbol, u.base_multiplier,
           i.quantity, i.is_purchased, i.purchased_pantry_item_id,
           i.source_recipe_id, sr.title AS source_recipe_title,
           i.created_at, i.updated_at
    FROM ShoppingListItems i
    JOIN ShoppingLists l ON l.list_id = i.list_id
    JOIN Ingredients g ON g.ingredient_id = i.ingredient_id
    JOIN Units u ON u.unit_id = i.unit_id
    LEFT JOIN Recipes sr ON sr.recipe_id = i.source_recipe_id
         AND (sr.status = 'published' OR sr.author_id = l.user_id)
"""


class ShoppingRepository:
    # ----- lists (FR-11) -----

    @staticmethod
    def lists_for_user(connection, user_id: uuid.UUID, status: str) -> list[ShoppingList]:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT l.list_id, l.title, l.status, l.created_at, l.updated_at,
                       COUNT(i.ingredient_id) AS item_count,
                       SUM(i.is_purchased) AS purchased_count,
                       COUNT(i.purchased_pantry_item_id) AS confirmed_count
                FROM ShoppingLists l
                LEFT JOIN ShoppingListItems i ON i.list_id = l.list_id
                WHERE l.user_id = %s AND l.status = %s
                GROUP BY l.list_id, l.title, l.status, l.created_at, l.updated_at
                ORDER BY l.created_at DESC, l.list_id DESC
                """,
                (uuid_to_db(user_id), status),
            )
            return [_list_from_row(row) for row in cursor.fetchall()]

    @staticmethod
    def get_list(
        connection, user_id: uuid.UUID, list_id: int, *, lock: bool = False
    ) -> ShoppingList | None:
        sql = """
            SELECT list_id, title, status, created_at, updated_at
            FROM ShoppingLists
            WHERE list_id = %s AND user_id = %s
        """
        if lock:
            sql += " FOR UPDATE"
        with connection.cursor() as cursor:
            cursor.execute(sql, (list_id, uuid_to_db(user_id)))
            row = cursor.fetchone()
        return None if row is None else _list_from_row(row)

    @staticmethod
    def insert_list(connection, user_id: uuid.UUID, title: str) -> int:
        with connection.cursor() as cursor:
            cursor.execute(
                "INSERT INTO ShoppingLists (user_id, title) VALUES (%s, %s)",
                (uuid_to_db(user_id), title),
            )
            return int(cursor.lastrowid)

    @staticmethod
    def update_list(
        connection, user_id: uuid.UUID, list_id: int, *, title: str, status: str
    ) -> None:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                UPDATE ShoppingLists SET title = %s, status = %s
                WHERE list_id = %s AND user_id = %s
                """,
                (title, status, list_id, uuid_to_db(user_id)),
            )

    @staticmethod
    def delete_list(connection, user_id: uuid.UUID, list_id: int) -> None:
        """Lines disappear through ON DELETE CASCADE; pantry lots stay."""
        with connection.cursor() as cursor:
            cursor.execute(
                "DELETE FROM ShoppingLists WHERE list_id = %s AND user_id = %s",
                (list_id, uuid_to_db(user_id)),
            )

    # ----- items (FR-12) -----

    @staticmethod
    def items_for_list(
        connection, user_id: uuid.UUID, list_id: int, *, lock: bool = False
    ) -> list[ShoppingListItem]:
        sql = _ITEM_SELECT + """
            WHERE i.list_id = %s AND l.user_id = %s
            ORDER BY i.ingredient_id
        """
        if lock:
            sql += " FOR UPDATE OF i"
        with connection.cursor() as cursor:
            cursor.execute(sql, (list_id, uuid_to_db(user_id)))
            return [_item_from_row(row) for row in cursor.fetchall()]

    @staticmethod
    def lock_item(
        connection, user_id: uuid.UUID, list_id: int, ingredient_id: int
    ) -> ShoppingListItem | None:
        with connection.cursor() as cursor:
            cursor.execute(
                _ITEM_SELECT
                + """
                WHERE i.list_id = %s AND i.ingredient_id = %s AND l.user_id = %s
                FOR UPDATE OF i
                """,
                (list_id, ingredient_id, uuid_to_db(user_id)),
            )
            row = cursor.fetchone()
        return None if row is None else _item_from_row(row)

    @staticmethod
    def insert_item(
        connection,
        list_id: int,
        ingredient_id: int,
        unit_id: int,
        quantity: Decimal,
        source_recipe_id: int | None = None,
    ) -> None:
        try:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    INSERT INTO ShoppingListItems
                        (list_id, ingredient_id, unit_id, quantity, source_recipe_id)
                    VALUES (%s, %s, %s, %s, %s)
                    """,
                    (list_id, ingredient_id, unit_id, quantity, source_recipe_id),
                )
        except Exception as exc:
            if getattr(exc, "args", None) and exc.args[0] == _DUPLICATE_KEY:
                raise ConflictError(
                    "This ingredient is already on the list. Edit its quantity instead."
                ) from exc
            raise

    @staticmethod
    def update_item(
        connection,
        user_id: uuid.UUID,
        list_id: int,
        ingredient_id: int,
        *,
        unit_id: int,
        quantity: Decimal,
        source_recipe_id: int | None = None,
    ) -> None:
        """Change unit and quantity; a recipe source is recorded only if none is set."""
        with connection.cursor() as cursor:
            cursor.execute(
                """
                UPDATE ShoppingListItems i
                JOIN ShoppingLists l ON l.list_id = i.list_id
                SET i.unit_id = %s, i.quantity = %s,
                    i.source_recipe_id = COALESCE(i.source_recipe_id, %s)
                WHERE i.list_id = %s AND i.ingredient_id = %s AND l.user_id = %s
                """,
                (
                    unit_id,
                    quantity,
                    source_recipe_id,
                    list_id,
                    ingredient_id,
                    uuid_to_db(user_id),
                ),
            )

    @staticmethod
    def set_purchased(
        connection,
        user_id: uuid.UUID,
        list_id: int,
        ingredient_id: int,
        is_purchased: bool,
    ) -> None:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                UPDATE ShoppingListItems i
                JOIN ShoppingLists l ON l.list_id = i.list_id
                SET i.is_purchased = %s
                WHERE i.list_id = %s AND i.ingredient_id = %s AND l.user_id = %s
                """,
                (int(is_purchased), list_id, ingredient_id, uuid_to_db(user_id)),
            )

    @staticmethod
    def delete_item(
        connection, user_id: uuid.UUID, list_id: int, ingredient_id: int
    ) -> None:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                DELETE i
                FROM ShoppingListItems i
                JOIN ShoppingLists l ON l.list_id = i.list_id
                WHERE i.list_id = %s AND i.ingredient_id = %s AND l.user_id = %s
                """,
                (list_id, ingredient_id, uuid_to_db(user_id)),
            )

    # ----- purchase confirmation (FR-14) -----

    @staticmethod
    def link_lot(
        connection,
        user_id: uuid.UUID,
        list_id: int,
        ingredient_id: int,
        pantry_item_id: int,
    ) -> None:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                UPDATE ShoppingListItems i
                JOIN ShoppingLists l ON l.list_id = i.list_id
                SET i.is_purchased = 1, i.purchased_pantry_item_id = %s
                WHERE i.list_id = %s AND i.ingredient_id = %s AND l.user_id = %s
                  AND i.purchased_pantry_item_id IS NULL
                """,
                (pantry_item_id, list_id, ingredient_id, uuid_to_db(user_id)),
            )
            if cursor.rowcount != 1:
                raise ConflictError("This purchase was already confirmed.")

    # ----- recipe shortages (FR-13, Q-04) -----

    @staticmethod
    def get_visible_recipe(connection, user_id: uuid.UUID, recipe_id: int):
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT r.recipe_id, r.title, COUNT(ri.ingredient_id) AS line_count
                FROM Recipes r
                LEFT JOIN RecipeIngredients ri ON ri.recipe_id = r.recipe_id
                WHERE r.recipe_id = %s
                  AND (r.status = 'published' OR r.author_id = %s)
                GROUP BY r.recipe_id, r.title
                """,
                (recipe_id, uuid_to_db(user_id)),
            )
            return cursor.fetchone()

    @staticmethod
    def has_incompatible_line(connection, recipe_id: int) -> bool:
        """True if a recipe line uses, for example, ml for a mass ingredient."""
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT 1
                FROM RecipeIngredients ri
                JOIN Ingredients g ON g.ingredient_id = ri.ingredient_id
                JOIN Units u ON u.unit_id = ri.unit_id
                JOIN Units d ON d.unit_id = g.default_unit_id
                WHERE ri.recipe_id = %s AND u.measurement_type <> d.measurement_type
                LIMIT 1
                """,
                (recipe_id,),
            )
            return cursor.fetchone() is not None

    @staticmethod
    def recipe_needs(
        connection,
        user_id: uuid.UUID,
        recipe_id: int,
        servings: int,
        current_date: date,
    ) -> list[RecipeNeed]:
        """Return required, available, and missing amounts for every recipe line.

        A line is first rounded to the stored scale in its own unit, matching the
        cooking service, so both modules agree on what is enough.
        """
        with connection.cursor() as cursor:
            cursor.execute(
                """
                WITH needed AS (
                    SELECT ri.ingredient_id,
                           ROUND(ri.required_quantity * %s / r.base_servings, 6)
                               * u.base_multiplier AS base_quantity
                    FROM Recipes r
                    JOIN RecipeIngredients ri ON ri.recipe_id = r.recipe_id
                    JOIN Units u ON u.unit_id = ri.unit_id
                    WHERE r.recipe_id = %s
                      AND (r.status = 'published' OR r.author_id = %s)
                ),
                stock AS (
                    SELECT p.ingredient_id,
                           SUM(p.remaining_quantity * u.base_multiplier) AS base_quantity
                    FROM PantryItems p
                    JOIN Units u ON u.unit_id = p.unit_id
                    JOIN Ingredients g ON g.ingredient_id = p.ingredient_id
                    JOIN Units d ON d.unit_id = g.default_unit_id
                    WHERE p.user_id = %s
                      AND p.remaining_quantity > 0
                      AND (p.expiration_date IS NULL OR p.expiration_date >= %s)
                      AND u.measurement_type = d.measurement_type
                    GROUP BY p.ingredient_id
                )
                SELECT n.ingredient_id, g.name AS ingredient_name,
                       d.unit_id, d.symbol AS unit_symbol, d.base_multiplier,
                       n.base_quantity AS required_base,
                       COALESCE(s.base_quantity, 0) AS available_base,
                       GREATEST(n.base_quantity - COALESCE(s.base_quantity, 0), 0)
                           AS missing_base
                FROM needed n
                JOIN Ingredients g ON g.ingredient_id = n.ingredient_id
                JOIN Units d ON d.unit_id = g.default_unit_id
                LEFT JOIN stock s ON s.ingredient_id = n.ingredient_id
                ORDER BY n.ingredient_id
                """,
                (
                    servings,
                    recipe_id,
                    uuid_to_db(user_id),
                    uuid_to_db(user_id),
                    current_date,
                ),
            )
            rows = cursor.fetchall()

        def in_default_unit(row, name):
            # Missing amounts round up so that buying the list is always enough.
            rounding = ROUND_UP if name == "missing_base" else ROUND_HALF_UP
            return (row[name] / row["base_multiplier"]).quantize(
                QUANTITY_QUANTUM, rounding=rounding
            )

        return [
            RecipeNeed(
                ingredient_id=int(row["ingredient_id"]),
                ingredient_name=str(row["ingredient_name"]),
                unit_id=int(row["unit_id"]),
                unit_symbol=str(row["unit_symbol"]),
                base_multiplier=row["base_multiplier"],
                required=in_default_unit(row, "required_base"),
                available=in_default_unit(row, "available_base"),
                missing=in_default_unit(row, "missing_base"),
            )
            for row in rows
        ]

    # ----- form choices -----

    @staticmethod
    def visible_recipes(connection, user_id: uuid.UUID):
        """Visible recipes carrying every dietary tag the member selected (NFR-07)."""
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT r.recipe_id, r.title
                FROM Recipes r
                WHERE (r.status = 'published' OR r.author_id = %s)
                  AND NOT EXISTS (
                      SELECT 1 FROM UserDietaryTags ut
                      WHERE ut.user_id = %s
                        AND NOT EXISTS (
                            SELECT 1 FROM RecipeDietaryTags rt
                            WHERE rt.recipe_id = r.recipe_id AND rt.tag_id = ut.tag_id
                        )
                  )
                ORDER BY r.title, r.recipe_id
                """,
                (uuid_to_db(user_id), uuid_to_db(user_id)),
            )
            return cursor.fetchall()
