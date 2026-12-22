"""Raw-SQL repository for Recipes, RecipeIngredients and RecipeDietaryTags.

Repositories do NOT commit or roll back; services own transaction boundaries.
All queries use handwritten parameterized SQL with %s placeholders. Dynamic
ORDER BY clauses come from the recipe model's sort-order allowlist only.
"""

from __future__ import annotations

from collections import OrderedDict
from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP
from typing import Sequence
import uuid

from smart_pantry.core.errors import ConflictError, NotFoundError, ValidationError
from smart_pantry.core.identifiers import uuid_to_db
from smart_pantry.models.account import DietaryTag, coerce_uuid
from smart_pantry.models.recipe import (
    QUANTITY_QUANTUM,
    VALID_RECIPE_SORT_ORDERS,
    Recipe,
    RecipeDetail,
    RecipeDietaryTag,
    RecipeIngredient,
    RecipeMatch,
    RecipeMatchLine,
    RecipeShortage,
)


_RECIPE_COLUMNS = """
    r.recipe_id, r.author_id, r.parent_recipe_id, r.title, r.slug, r.cover_image_url,
    r.instructions, r.base_servings, r.prep_time_in_minutes, r.cook_time_in_minutes,
    r.status, r.moderated_by, r.moderation_reason, r.moderated_at,
    r.created_at, r.updated_at
"""

_SORT_SQL = {
    "title": "r.title ASC, r.recipe_id ASC",
    "prep_time": "r.prep_time_in_minutes ASC, r.title ASC, r.recipe_id ASC",
    "expiry": "r.updated_at DESC, r.recipe_id DESC",
    "recent": "r.created_at DESC, r.recipe_id DESC",
}

# One row per ingredient: usable stock, and how much of it FIFO consumes before
# reaching the first lot inside the member's expiry-alert window. A requirement
# uses soon-expiring stock exactly when it is larger than that amount, so recipe
# lines never need to be joined to individual lots.
_MATCH_STOCK_SQL = """
    SELECT lots.ingredient_id, lots.measurement_type,
           SUM(lots.lot_base) AS available_base,
           MIN(CASE WHEN lots.expires_soon THEN lots.prior_base END)
               AS base_before_expiring
    FROM (
        SELECT pi.ingredient_id, u.measurement_type,
               pi.remaining_quantity * u.base_multiplier AS lot_base,
               -- Running total minus this lot; see consumption_repository.fifo_allocations
               -- for the MySQL 8.0 single-row window frame bug this avoids.
               SUM(pi.remaining_quantity * u.base_multiplier) OVER (
                   PARTITION BY pi.ingredient_id, u.measurement_type
                   ORDER BY pi.created_at, pi.pantry_item_id
                   ROWS UNBOUNDED PRECEDING
               ) - pi.remaining_quantity * u.base_multiplier AS prior_base,
               (pi.expiration_date IS NOT NULL AND pi.expiration_date <= %s)
                   AS expires_soon
        FROM PantryItems pi
        JOIN Units u ON u.unit_id = pi.unit_id
        WHERE pi.user_id = %s
          AND pi.remaining_quantity > 0
          AND (pi.expiration_date IS NULL
               OR pi.expiration_date >= COALESCE(%s, CURDATE()))
    ) lots
    GROUP BY lots.ingredient_id, lots.measurement_type
"""

_USABLE_STOCK_SQL = """
    SELECT pi.ingredient_id, u.measurement_type,
           SUM(pi.remaining_quantity * u.base_multiplier) AS available_base
    FROM PantryItems pi
    JOIN Units u ON u.unit_id = pi.unit_id
    WHERE pi.user_id = %s
      AND pi.remaining_quantity > 0
      AND (pi.expiration_date IS NULL OR pi.expiration_date >= CURDATE())
    GROUP BY pi.ingredient_id, u.measurement_type
"""


def _has_error_code(exc: Exception, code: int) -> bool:
    return bool(getattr(exc, "args", None) and exc.args[0] == code)


def _decimal(value: object) -> Decimal:
    return Decimal(str(value)).quantize(QUANTITY_QUANTUM, rounding=ROUND_HALF_UP)


def _in_default_unit(base_quantity: object, base_multiplier: object) -> Decimal:
    """Convert a base-unit amount into the ingredient's default unit (§5 mapping)."""
    multiplier = Decimal(str(base_multiplier))
    return (Decimal(str(base_quantity)) / multiplier).quantize(
        QUANTITY_QUANTUM, rounding=ROUND_HALF_UP
    )


def _row_to_recipe(row: dict) -> Recipe:
    prep_time = row.get("prep_time_in_minutes")
    cook_time = row.get("cook_time_in_minutes")
    parent_id = row.get("parent_recipe_id")
    moderated_by_raw = row.get("moderated_by")
    return Recipe(
        recipe_id=int(row["recipe_id"]),
        author_id=coerce_uuid(bytes(row["author_id"])),
        title=str(row["title"]),
        instructions=row.get("instructions"),
        base_servings=int(row["base_servings"]),
        prep_time_in_minutes=int(prep_time) if prep_time is not None else None,
        status=str(row["status"]),
        moderation_reason=row.get("moderation_reason"),
        created_at=row.get("created_at"),
        updated_at=row.get("updated_at"),
        parent_recipe_id=int(parent_id) if parent_id is not None else None,
        slug=row.get("slug"),
        cover_image_url=row.get("cover_image_url"),
        cook_time_in_minutes=int(cook_time) if cook_time is not None else None,
        moderated_by=coerce_uuid(bytes(moderated_by_raw)) if moderated_by_raw is not None else None,
        moderated_at=row.get("moderated_at"),
    )


def _row_to_ingredient(row: dict) -> RecipeIngredient:
    note = row.get("preparation_note")
    return RecipeIngredient(
        recipe_id=int(row["recipe_id"]),
        ingredient_id=int(row["ingredient_id"]),
        unit_id=int(row["unit_id"]),
        required_quantity=_decimal(row["required_quantity"]),
        preparation_note=str(note) if note is not None else None,
    )


def _tag_union(tag_ids: Sequence[int]) -> str:
    """Derived table of requested tags; values stay parameterized."""
    return " UNION ALL ".join("SELECT %s AS tag_id" for _ in tag_ids)


def _like_pattern(title: str) -> str:
    escaped = title.strip().replace("!", "!!").replace("%", "!%").replace("_", "!_")
    return f"%{escaped}%"


def _visible_recipe_filters(
    raw_viewer: bytes | None,
    *,
    title: str | None,
    max_prep_time: int | None,
    required_tag_ids: Sequence[int],
    exclude_allergen_ids: Sequence[int],
) -> tuple[list[str], list[object]]:
    """Visibility and search predicates on ``Recipes r``, shared by Q-02 and Q-03."""
    conditions = ["(r.status = 'published' OR r.author_id = %s)"]
    params: list[object] = [raw_viewer]

    if title:
        conditions.append("r.title LIKE %s ESCAPE '!'")
        params.append(_like_pattern(title))
    if max_prep_time is not None:
        conditions.append(
            "r.prep_time_in_minutes IS NOT NULL AND r.prep_time_in_minutes <= %s"
        )
        params.append(max_prep_time)
    if required_tag_ids:
        conditions.append(
            f"""NOT EXISTS (
                SELECT 1 FROM ({_tag_union(required_tag_ids)}) rt
                WHERE NOT EXISTS (
                    SELECT 1 FROM RecipeDietaryTags rdt
                    WHERE rdt.recipe_id = r.recipe_id AND rdt.tag_id = rt.tag_id
                )
            )"""
        )
        params.extend(int(tag_id) for tag_id in required_tag_ids)
    if exclude_allergen_ids:
        placeholders = ", ".join(["%s"] * len(exclude_allergen_ids))
        conditions.append(
            f"""NOT EXISTS (
                SELECT 1 FROM RecipeIngredients ri
                JOIN IngredientAllergens ia ON ia.ingredient_id = ri.ingredient_id
                WHERE ri.recipe_id = r.recipe_id AND ia.allergen_id IN ({placeholders})
            )"""
        )
        params.extend(int(aid) for aid in exclude_allergen_ids)
    return conditions, params


class RecipeRepository:
    """Handwritten parameterized SQL access for recipe content and matching."""

    # ---------- Recipe header CRUD ----------

    @staticmethod
    def get_by_id(connection, recipe_id: int, *, lock: bool = False) -> Recipe | None:
        sql = f"SELECT {_RECIPE_COLUMNS} FROM Recipes r WHERE r.recipe_id = %s LIMIT 1"
        if lock:
            sql += " FOR UPDATE"
        with connection.cursor() as cursor:
            cursor.execute(sql, (recipe_id,))
            row = cursor.fetchone()
        return _row_to_recipe(row) if row else None

    @staticmethod
    def get_detail(connection, recipe_id: int) -> RecipeDetail | None:
        recipe = RecipeRepository.get_by_id(connection, recipe_id)
        if recipe is None:
            return None
        return RecipeDetail(
            recipe=recipe,
            ingredients=RecipeRepository.list_ingredients(connection, recipe_id),
            dietary_tags=tuple(
                DietaryTag(tag_id=int(row["tag_id"]), name=str(row["name"]))
                for row in RecipeRepository._tag_rows(connection, recipe_id)
            ),
        )

    @staticmethod
    def _tag_rows(connection, recipe_id: int) -> list[dict]:
        with connection.cursor() as cursor:
            cursor.execute(
                """SELECT dt.tag_id, dt.name
                   FROM RecipeDietaryTags rdt
                   JOIN DietaryTags dt ON dt.tag_id = rdt.tag_id
                   WHERE rdt.recipe_id = %s ORDER BY dt.name ASC""",
                (recipe_id,),
            )
            return cursor.fetchall()

    @staticmethod
    def list_by_author(
        connection,
        author_id: uuid.UUID,
        *,
        limit: int,
        offset: int,
    ) -> tuple[list[Recipe], int]:
        raw_id = uuid_to_db(author_id)
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT COUNT(*) AS total FROM Recipes WHERE author_id = %s",
                (raw_id,),
            )
            total = int(cursor.fetchone()["total"])
            cursor.execute(
                f"""SELECT {_RECIPE_COLUMNS} FROM Recipes r
                    WHERE r.author_id = %s
                    ORDER BY r.updated_at DESC, r.recipe_id DESC
                    LIMIT %s OFFSET %s""",
                (raw_id, limit, offset),
            )
            rows = cursor.fetchall()
        return [_row_to_recipe(row) for row in rows], total

    @staticmethod
    def create(
        connection,
        *,
        author_id: uuid.UUID,
        title: str,
        instructions: str | None,
        base_servings: int,
        prep_time_in_minutes: int | None,
        status: str = "draft",
        cook_time_in_minutes: int | None = None,
        parent_recipe_id: int | None = None,
        cover_image_url: str | None = None,
    ) -> Recipe:
        from smart_pantry.models.recipe import recipe_slug

        with connection.cursor() as cursor:
            cursor.execute(
                """INSERT INTO Recipes
                   (author_id, parent_recipe_id, title, cover_image_url,
                    instructions, base_servings, prep_time_in_minutes,
                    cook_time_in_minutes, status)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)""",
                (
                    uuid_to_db(author_id),
                    parent_recipe_id,
                    title,
                    cover_image_url,
                    instructions,
                    base_servings,
                    prep_time_in_minutes,
                    cook_time_in_minutes,
                    status,
                ),
            )
            recipe_id = int(cursor.lastrowid)
            cursor.execute(
                "UPDATE Recipes SET slug = %s WHERE recipe_id = %s",
                (recipe_slug(title, recipe_id), recipe_id),
            )
        recipe = RecipeRepository.get_by_id(connection, recipe_id)
        assert recipe is not None
        return recipe

    @staticmethod
    def update(
        connection,
        recipe_id: int,
        *,
        title: str,
        instructions: str | None,
        base_servings: int,
        prep_time_in_minutes: int | None,
        cook_time_in_minutes: int | None = None,
        cover_image_url: str | None = None,
    ) -> Recipe:
        from smart_pantry.models.recipe import recipe_slug

        with connection.cursor() as cursor:
            cursor.execute(
                """UPDATE Recipes SET title = %s, slug = %s, instructions = %s,
                       base_servings = %s, prep_time_in_minutes = %s,
                       cook_time_in_minutes = %s,
                       cover_image_url = COALESCE(%s, cover_image_url)
                   WHERE recipe_id = %s""",
                (
                    title,
                    recipe_slug(title, recipe_id),
                    instructions,
                    base_servings,
                    prep_time_in_minutes,
                    cook_time_in_minutes,
                    cover_image_url,
                    recipe_id,
                ),
            )
            affected = cursor.rowcount
        if affected == 0 and RecipeRepository.get_by_id(connection, recipe_id) is None:
            raise NotFoundError(f"Recipe {recipe_id} does not exist.")
        recipe = RecipeRepository.get_by_id(connection, recipe_id)
        assert recipe is not None
        return recipe

    @staticmethod
    def set_status(
        connection,
        recipe_id: int,
        *,
        status: str,
        moderation_reason: str | None = None,
        moderated_by: uuid.UUID | None = None,
    ) -> Recipe:
        with connection.cursor() as cursor:
            if moderated_by is not None:
                cursor.execute(
                    """UPDATE Recipes
                       SET status = %s,
                           moderation_reason = %s,
                           moderated_by = %s,
                           moderated_at = CURRENT_TIMESTAMP(6)
                       WHERE recipe_id = %s""",
                    (status, moderation_reason, uuid_to_db(moderated_by), recipe_id),
                )
            else:
                cursor.execute(
                    """UPDATE Recipes
                       SET status = %s,
                           moderation_reason = %s,
                           moderated_by = NULL,
                           moderated_at = NULL
                       WHERE recipe_id = %s""",
                    (status, moderation_reason, recipe_id),
                )
            affected = cursor.rowcount
        if affected == 0 and RecipeRepository.get_by_id(connection, recipe_id) is None:
            raise NotFoundError(f"Recipe {recipe_id} does not exist.")
        recipe = RecipeRepository.get_by_id(connection, recipe_id)
        assert recipe is not None
        return recipe

    @staticmethod
    def delete(connection, recipe_id: int) -> bool:
        with connection.cursor() as cursor:
            cursor.execute("DELETE FROM Recipes WHERE recipe_id = %s", (recipe_id,))
            return cursor.rowcount > 0

    # ---------- Ingredient lines ----------

    @staticmethod
    def list_ingredients(connection, recipe_id: int) -> tuple[RecipeIngredient, ...]:
        with connection.cursor() as cursor:
            cursor.execute(
                """SELECT recipe_id, ingredient_id, unit_id, required_quantity, preparation_note
                   FROM RecipeIngredients WHERE recipe_id = %s
                   ORDER BY ingredient_id ASC""",
                (recipe_id,),
            )
            rows = cursor.fetchall()
        return tuple(_row_to_ingredient(row) for row in rows)

    @staticmethod
    def count_lines(connection, recipe_id: int) -> int:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT COUNT(*) AS total FROM RecipeIngredients WHERE recipe_id = %s",
                (recipe_id,),
            )
            return int(cursor.fetchone()["total"])

    @staticmethod
    def add_ingredient(connection, line: RecipeIngredient) -> RecipeIngredient:
        try:
            with connection.cursor() as cursor:
                cursor.execute(
                    """INSERT INTO RecipeIngredients
                       (recipe_id, ingredient_id, unit_id, required_quantity, preparation_note)
                       VALUES (%s, %s, %s, %s, %s)""",
                    (
                        line.recipe_id,
                        line.ingredient_id,
                        line.unit_id,
                        line.required_quantity,
                        line.preparation_note,
                    ),
                )
        except Exception as exc:
            if _has_error_code(exc, 1062):
                raise ConflictError(
                    "This ingredient is already in the recipe."
                ) from exc
            if _has_error_code(exc, 1452):
                raise ValidationError(
                    "The ingredient or unit does not exist.",
                    field_errors={"ingredient_id": "Select a valid ingredient and unit."},
                ) from exc
            raise
        return line

    @staticmethod
    def update_ingredient(
        connection,
        recipe_id: int,
        ingredient_id: int,
        *,
        unit_id: int,
        required_quantity: Decimal,
        preparation_note: str | None,
    ) -> RecipeIngredient:
        """Update an existing line; the service confirms it exists first.

        MySQL reports zero affected rows when the submitted values are unchanged,
        so the row count cannot be used to detect a missing line.
        """
        try:
            with connection.cursor() as cursor:
                cursor.execute(
                    """UPDATE RecipeIngredients
                       SET unit_id = %s, required_quantity = %s, preparation_note = %s
                       WHERE recipe_id = %s AND ingredient_id = %s""",
                    (
                        unit_id,
                        required_quantity,
                        preparation_note,
                        recipe_id,
                        ingredient_id,
                    ),
                )
        except Exception as exc:
            if _has_error_code(exc, 1452):
                raise ValidationError(
                    "The selected unit does not exist.",
                    field_errors={"unit_id": "Select a valid unit."},
                ) from exc
            raise
        return RecipeIngredient(
            recipe_id=recipe_id,
            ingredient_id=ingredient_id,
            unit_id=unit_id,
            required_quantity=required_quantity,
            preparation_note=preparation_note,
        )

    @staticmethod
    def remove_ingredient(connection, recipe_id: int, ingredient_id: int) -> bool:
        with connection.cursor() as cursor:
            cursor.execute(
                "DELETE FROM RecipeIngredients WHERE recipe_id = %s AND ingredient_id = %s",
                (recipe_id, ingredient_id),
            )
            return cursor.rowcount > 0

    @staticmethod
    def ingredient_unit_is_compatible(
        connection, ingredient_id: int, unit_id: int
    ) -> bool:
        """Check that a line's unit shares the ingredient's default-unit dimension."""
        with connection.cursor() as cursor:
            cursor.execute(
                """SELECT 1 FROM Ingredients i
                   JOIN Units du ON du.unit_id = i.default_unit_id
                   JOIN Units u ON u.unit_id = %s
                   WHERE i.ingredient_id = %s AND u.measurement_type = du.measurement_type
                   LIMIT 1""",
                (unit_id, ingredient_id),
            )
            return cursor.fetchone() is not None

    # ---------- Dietary tag assignments ----------

    @staticmethod
    def list_tag_ids(connection, recipe_id: int) -> tuple[int, ...]:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT tag_id FROM RecipeDietaryTags WHERE recipe_id = %s ORDER BY tag_id ASC",
                (recipe_id,),
            )
            rows = cursor.fetchall()
        return tuple(int(row["tag_id"]) for row in rows)

    @staticmethod
    def replace_tags(
        connection, recipe_id: int, tag_ids: Sequence[int]
    ) -> tuple[int, ...]:
        """Replace all recipe tag assignments inside the caller's transaction."""
        unique_ids = sorted({int(tag_id) for tag_id in tag_ids})
        try:
            with connection.cursor() as cursor:
                cursor.execute(
                    "DELETE FROM RecipeDietaryTags WHERE recipe_id = %s",
                    (recipe_id,),
                )
                if unique_ids:
                    cursor.executemany(
                        "INSERT INTO RecipeDietaryTags (recipe_id, tag_id) VALUES (%s, %s)",
                        [(recipe_id, tag_id) for tag_id in unique_ids],
                    )
        except Exception as exc:
            if _has_error_code(exc, 1452):
                raise ValidationError(
                    "One or more selected dietary tags do not exist.",
                    field_errors={"tag_ids": "Contains an unknown dietary tag."},
                ) from exc
            raise
        return tuple(unique_ids)

    # ---------- Q-02: visible recipe search ----------

    @staticmethod
    def search(
        connection,
        viewer_id: uuid.UUID | None,
        *,
        title: str | None = None,
        max_prep_time: int | None = None,
        required_tag_ids: Sequence[int] = (),
        exclude_allergen_ids: Sequence[int] = (),
        sort_order: str = "title",
        limit: int,
        offset: int,
    ) -> tuple[list[Recipe], int]:
        if sort_order not in VALID_RECIPE_SORT_ORDERS:
            raise ValueError("Unsupported recipe sort order.")

        raw_viewer = uuid_to_db(viewer_id) if viewer_id is not None else None
        conditions, params = _visible_recipe_filters(
            raw_viewer,
            title=title,
            max_prep_time=max_prep_time,
            required_tag_ids=required_tag_ids,
            exclude_allergen_ids=exclude_allergen_ids,
        )

        where_sql = " AND ".join(conditions)
        with connection.cursor() as cursor:
            cursor.execute(
                f"SELECT COUNT(*) AS total FROM Recipes r WHERE {where_sql}",
                tuple(params),
            )
            total = int(cursor.fetchone()["total"])
            cursor.execute(
                f"""SELECT {_RECIPE_COLUMNS} FROM Recipes r
                    WHERE {where_sql}
                    ORDER BY {_SORT_SQL[sort_order]}
                    LIMIT %s OFFSET %s""",
                (*params, limit, offset),
            )
            rows = cursor.fetchall()
        return [_row_to_recipe(row) for row in rows], total

    # ---------- Saved recipes (SavedRecipes) & allergens ----------

    @staticmethod
    def save_recipe(
        connection,
        user_id: uuid.UUID,
        recipe_id: int,
        *,
        source_post_id: int | None = None,
    ) -> None:
        with connection.cursor() as cursor:
            cursor.execute(
                """INSERT INTO SavedRecipes (user_id, recipe_id, source_post_id)
                   VALUES (%s, %s, %s)
                   ON DUPLICATE KEY UPDATE
                       source_post_id = COALESCE(VALUES(source_post_id), source_post_id)""",
                (uuid_to_db(user_id), recipe_id, source_post_id),
            )

    @staticmethod
    def unsave_recipe(connection, user_id: uuid.UUID, recipe_id: int) -> None:
        with connection.cursor() as cursor:
            cursor.execute(
                "DELETE FROM SavedRecipes WHERE user_id = %s AND recipe_id = %s",
                (uuid_to_db(user_id), recipe_id),
            )

    @staticmethod
    def is_saved_by(connection, user_id: uuid.UUID, recipe_id: int) -> bool:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT 1 FROM SavedRecipes WHERE user_id = %s AND recipe_id = %s LIMIT 1",
                (uuid_to_db(user_id), recipe_id),
            )
            return cursor.fetchone() is not None

    @staticmethod
    def list_saved_by_user(connection, user_id: uuid.UUID) -> list[Recipe]:
        raw_user = uuid_to_db(user_id)
        with connection.cursor() as cursor:
            cursor.execute(
                f"""SELECT {_RECIPE_COLUMNS}
                    FROM SavedRecipes sr
                    JOIN Recipes r ON r.recipe_id = sr.recipe_id
                    WHERE sr.user_id = %s
                      AND (r.status = 'published' OR r.author_id = %s)
                    ORDER BY sr.created_at DESC, r.recipe_id DESC""",
                (raw_user, raw_user),
            )
            return [_row_to_recipe(row) for row in cursor.fetchall()]

    @staticmethod
    def list_allergens(connection) -> list[dict]:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT allergen_id, name, slug FROM Allergens ORDER BY name ASC"
            )
            return list(cursor.fetchall())

    # ---------- Q-03: pantry matching and expiry ranking ----------

    @staticmethod
    def build_match_queries(
        *,
        user_id: uuid.UUID,
        servings: int,
        expiry_alert_days: int,
        title: str | None = None,
        max_prep_time: int | None = None,
        required_tag_ids: Sequence[int] = (),
        exclude_allergen_ids: Sequence[int] = (),
        only_recipe_id: int | None = None,
        reference_date: date | None = None,
        limit: int,
        offset: int,
    ) -> tuple[str, tuple[object, ...], str, tuple[object, ...]]:
        """Return the count and page SQL for Q-03 with their parameters.

        ``reference_date`` defaults to today; benchmarks pass their fixture's date.
        """
        raw_user = uuid_to_db(user_id)
        cutoff = (reference_date or date.today()) + timedelta(days=expiry_alert_days)
        conditions, filter_params = _visible_recipe_filters(
            raw_user,
            title=title,
            max_prep_time=max_prep_time,
            required_tag_ids=required_tag_ids,
            exclude_allergen_ids=exclude_allergen_ids,
        )
        if only_recipe_id is not None:
            conditions.append("r.recipe_id = %s")
            filter_params.append(only_recipe_id)
        where_sql = " AND ".join(conditions)

        cte_parts = [
            f"""
            eligible AS (
                SELECT r.recipe_id, r.author_id, r.title, r.instructions,
                       r.base_servings, r.prep_time_in_minutes, r.status,
                       r.moderation_reason, r.created_at, r.updated_at
                FROM Recipes r
                WHERE {where_sql}
            )""",
            """
            scaled AS (
                SELECT e.recipe_id, ri.ingredient_id,
                       ri.unit_id AS required_unit_id,
                       ri.required_quantity * u.base_multiplier * %s
                           / e.base_servings AS required_base,
                       u.measurement_type
                FROM eligible e
                JOIN RecipeIngredients ri ON ri.recipe_id = e.recipe_id
                JOIN Units u ON u.unit_id = ri.unit_id
            )""",
            f"stock AS ({_MATCH_STOCK_SQL})",
            """
            line_state AS (
                SELECT s.recipe_id, s.ingredient_id, s.required_unit_id,
                       s.required_base,
                       COALESCE(st.available_base, 0) AS available_base,
                       GREATEST(s.required_base - COALESCE(st.available_base, 0), 0)
                           AS shortage_base,
                       COALESCE(s.required_base > st.base_before_expiring, 0)
                           AS uses_expiring
                FROM scaled s
                LEFT JOIN stock st ON st.ingredient_id = s.ingredient_id
                    AND st.measurement_type = s.measurement_type
            )""",
            """
            recipe_state AS (
                SELECT recipe_id,
                       SUM(shortage_base) AS total_shortage_base,
                       SUM(CASE WHEN shortage_base > 0 THEN 1 ELSE 0 END)
                           AS shortage_line_count,
                       SUM(uses_expiring) AS expiring_line_count
                FROM line_state GROUP BY recipe_id
            )""",
            # Paginate whole recipes before joining their lines back in.
            """
            ranked AS (
                SELECT rs.recipe_id, rs.shortage_line_count, rs.expiring_line_count,
                       ROW_NUMBER() OVER (
                           ORDER BY (rs.total_shortage_base = 0) DESC,
                                    rs.shortage_line_count ASC,
                                    rs.expiring_line_count DESC,
                                    e.prep_time_in_minutes ASC,
                                    e.title ASC, e.recipe_id ASC
                       ) AS match_rank
                FROM recipe_state rs
                JOIN eligible e ON e.recipe_id = rs.recipe_id
            )""",
        ]
        params = [
            *filter_params, servings, cutoff, raw_user, reference_date,
            offset, offset + limit,
        ]

        sql = f"""
            WITH {', '.join(cte_parts)}
            SELECT e.recipe_id, e.author_id, e.title, e.instructions,
                   e.base_servings, e.prep_time_in_minutes, e.status,
                   e.moderation_reason, e.created_at, e.updated_at,
                   rk.shortage_line_count, rk.expiring_line_count,
                   ls.ingredient_id, i.name AS ingredient_name,
                   du.unit_id AS default_unit_id, du.symbol AS default_symbol,
                   du.base_multiplier AS default_multiplier,
                   ls.required_base, ls.available_base, ls.shortage_base,
                   ls.uses_expiring
            FROM ranked rk
            JOIN eligible e ON e.recipe_id = rk.recipe_id
            JOIN line_state ls ON ls.recipe_id = rk.recipe_id
            JOIN Ingredients i ON i.ingredient_id = ls.ingredient_id
            JOIN Units du ON du.unit_id = i.default_unit_id
            WHERE rk.match_rank > %s AND rk.match_rank <= %s
            ORDER BY rk.match_rank ASC, ls.ingredient_id ASC
        """
        count_sql = f"""
            SELECT COUNT(*) AS total FROM Recipes r
            WHERE {where_sql}
              AND EXISTS (
                  SELECT 1 FROM RecipeIngredients ri
                  WHERE ri.recipe_id = r.recipe_id
              )
        """
        return count_sql, tuple(filter_params), sql, tuple(params)

    @staticmethod
    def match_pantry(connection, **query) -> tuple[list[RecipeMatch], int]:
        """Return one page of ranked recipes and the number of matchable recipes.

        Takes the arguments of ``build_match_queries``. ``limit`` and ``offset``
        count recipes, not ingredient lines. Recipes without ingredient lines have
        nothing to match and are left out.
        """
        count_sql, count_params, sql, params = RecipeRepository.build_match_queries(**query)
        with connection.cursor() as cursor:
            cursor.execute(count_sql, count_params)
            total = int(cursor.fetchone()["total"])
            cursor.execute(sql, params)
            rows = cursor.fetchall()

        matches: "OrderedDict[int, RecipeMatch]" = OrderedDict()
        for row in rows:
            recipe_id = int(row["recipe_id"])
            if recipe_id not in matches:
                recipe_row = {
                    key: row[key]
                    for key in (
                        "recipe_id", "author_id", "title", "instructions",
                        "base_servings", "prep_time_in_minutes", "status",
                        "moderation_reason", "created_at", "updated_at",
                    )
                }
                matches[recipe_id] = RecipeMatch(
                    recipe=_row_to_recipe(recipe_row),
                    full_match=int(row["shortage_line_count"]) == 0,
                    shortage_line_count=int(row["shortage_line_count"]),
                    expiring_line_count=int(row["expiring_line_count"]),
                    lines=(),
                )
            multiplier = row["default_multiplier"]
            line = RecipeMatchLine(
                ingredient_id=int(row["ingredient_id"]),
                ingredient_name=str(row["ingredient_name"]),
                required_quantity=_in_default_unit(row["required_base"], multiplier),
                unit_id=int(row["default_unit_id"]),
                unit_symbol=str(row["default_symbol"]),
                available_quantity=_in_default_unit(row["available_base"], multiplier),
                shortage_quantity=_in_default_unit(row["shortage_base"], multiplier),
                uses_expiring_stock=bool(row["uses_expiring"]),
            )
            current = matches[recipe_id]
            matches[recipe_id] = RecipeMatch(
                recipe=current.recipe,
                full_match=current.full_match,
                shortage_line_count=current.shortage_line_count,
                expiring_line_count=current.expiring_line_count,
                lines=current.lines + (line,),
            )
        return list(matches.values()), total

    # ---------- Q-04: missing items for selected servings ----------

    @staticmethod
    def missing_items(
        connection,
        *,
        recipe_id: int,
        servings: int,
        user_id: uuid.UUID,
        list_id: int | None = None,
    ) -> list[RecipeShortage]:
        sql = f"""
            WITH scaled AS (
                SELECT ri.ingredient_id,
                       ri.required_quantity * u.base_multiplier * %s
                           / r.base_servings AS required_base,
                       u.measurement_type
                FROM Recipes r
                JOIN RecipeIngredients ri ON ri.recipe_id = r.recipe_id
                JOIN Units u ON u.unit_id = ri.unit_id
                WHERE r.recipe_id = %s
            ),
            stock AS ({_USABLE_STOCK_SQL})
            SELECT i.ingredient_id, i.name AS ingredient_name,
                   du.unit_id AS default_unit_id, du.symbol AS default_symbol,
                   du.base_multiplier AS default_multiplier,
                   GREATEST(s.required_base - COALESCE(st.available_base, 0), 0)
                       AS shortage_base,
                   sli.quantity * su.base_multiplier AS list_base
            FROM scaled s
            JOIN Ingredients i ON i.ingredient_id = s.ingredient_id
            JOIN Units du ON du.unit_id = i.default_unit_id
            LEFT JOIN stock st ON st.ingredient_id = s.ingredient_id
                AND st.measurement_type = s.measurement_type
            LEFT JOIN ShoppingListItems sli ON sli.list_id = %s
                AND sli.ingredient_id = s.ingredient_id
            LEFT JOIN Units su ON su.unit_id = sli.unit_id
            HAVING shortage_base > 0
            ORDER BY i.name ASC, i.ingredient_id ASC
        """
        with connection.cursor() as cursor:
            cursor.execute(
                sql,
                (servings, recipe_id, uuid_to_db(user_id), list_id),
            )
            rows = cursor.fetchall()

        shortages: list[RecipeShortage] = []
        for row in rows:
            multiplier = row["default_multiplier"]
            list_base = row.get("list_base")
            shortages.append(
                RecipeShortage(
                    ingredient_id=int(row["ingredient_id"]),
                    ingredient_name=str(row["ingredient_name"]),
                    quantity=_in_default_unit(row["shortage_base"], multiplier),
                    unit_id=int(row["default_unit_id"]),
                    unit_symbol=str(row["default_symbol"]),
                    list_quantity=(
                        _in_default_unit(list_base, multiplier)
                        if list_base is not None
                        else None
                    ),
                )
            )
        return shortages

    @staticmethod
    def list_ingredient_options(connection) -> tuple[tuple[int, str], ...]:
        """Return (ingredient_id, name) pairs for recipe-line forms."""
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT ingredient_id, name FROM Ingredients ORDER BY name ASC"
            )
            rows = cursor.fetchall()
        return tuple((int(row["ingredient_id"]), str(row["name"])) for row in rows)

    @staticmethod
    def list_unit_options(connection) -> tuple[tuple[int, str, str], ...]:
        """Return (unit_id, symbol, measurement_type) triples for recipe-line forms."""
        with connection.cursor() as cursor:
            cursor.execute(
                """SELECT unit_id, symbol, measurement_type FROM Units
                   ORDER BY measurement_type ASC, symbol ASC"""
            )
            rows = cursor.fetchall()
        return tuple(
            (
                int(row["unit_id"]),
                str(row["symbol"]),
                str(row["measurement_type"]),
            )
            for row in rows
        )

    @staticmethod
    def shopping_list_is_owned(
        connection, list_id: int, user_id: uuid.UUID
    ) -> bool:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT 1 FROM ShoppingLists WHERE list_id = %s AND user_id = %s LIMIT 1",
                (list_id, uuid_to_db(user_id)),
            )
            return cursor.fetchone() is not None

    @staticmethod
    def recipe_tag_ids(connection, recipe_id: int) -> tuple[RecipeDietaryTag, ...]:
        """Return junction rows for the recipe (useful for match/report views)."""
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT recipe_id, tag_id FROM RecipeDietaryTags WHERE recipe_id = %s ORDER BY tag_id ASC",
                (recipe_id,),
            )
            rows = cursor.fetchall()
        return tuple(
            RecipeDietaryTag(recipe_id=int(row["recipe_id"]), tag_id=int(row["tag_id"]))
            for row in rows
        )
