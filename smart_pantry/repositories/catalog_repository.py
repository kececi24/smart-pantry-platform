"""Handwritten parameterized SQL repositories for Units and Ingredients (FR-04)."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
import uuid

from smart_pantry.core.errors import ConflictError, ValidationError
from smart_pantry.core.identifiers import uuid_from_db, uuid_to_db
from smart_pantry.models.pantry import (
    ALLOWED_ALLERGEN_RELATIONS,
    ALLOWED_MEASUREMENT_TYPES,
    Allergen,
    Ingredient,
    IngredientAllergen,
    IngredientCommand,
    IngredientDietaryTag,
    Unit,
    UnitCommand,
)


INGREDIENT_SORT_CLAUSES: dict[str, str] = {
    "name_asc": "i.name ASC, i.ingredient_id ASC",
    "name_desc": "i.name DESC, i.ingredient_id DESC",
    "category_asc": "i.category ASC, i.name ASC, i.ingredient_id ASC",
    "category_desc": "i.category DESC, i.name ASC, i.ingredient_id ASC",
}


def _mysql_error_code(exc: Exception) -> int | None:
    if exc.args and isinstance(exc.args[0], int):
        return exc.args[0]
    return None


def _row_to_unit(row: dict) -> Unit:
    return Unit(
        unit_id=int(row["unit_id"]),
        symbol=str(row["symbol"]),
        full_name=str(row["full_name"]),
        measurement_type=str(row["measurement_type"]),
        base_multiplier=Decimal(str(row["base_multiplier"])),
    )


def _opt_decimal(value: object) -> Decimal | None:
    return Decimal(str(value)) if value is not None else None


def _row_to_ingredient(row: dict) -> Ingredient:
    raw_creator = row.get("created_by")
    creator = uuid_from_db(bytes(raw_creator)) if raw_creator is not None else None
    raw_verifier = row.get("verified_by")
    verifier = uuid_from_db(bytes(raw_verifier)) if raw_verifier is not None else None
    raw_shelf_life = row.get("default_shelf_life_days")
    return Ingredient(
        ingredient_id=int(row["ingredient_id"]),
        name=str(row["name"]),
        category=str(row["category"]),
        default_unit_id=int(row["default_unit_id"]),
        created_by=creator,
        default_unit_symbol=str(row.get("default_unit_symbol") or ""),
        default_unit_name=str(row.get("default_unit_name") or ""),
        measurement_type=str(row.get("measurement_type") or ""),
        base_multiplier=_opt_decimal(row.get("base_multiplier")),
        description=row.get("description"),
        barcode=row.get("barcode"),
        brand=row.get("brand"),
        default_storage_type=row.get("default_storage_type"),
        default_shelf_life_days=(
            int(raw_shelf_life) if raw_shelf_life is not None else None
        ),
        is_perishable=bool(row.get("is_perishable") or 0),
        is_verified=bool(row.get("is_verified") or 0),
        verified_by=verifier,
        verified_at=row.get("verified_at"),
        status=str(row.get("status") or "active"),
        calories_kcal=_opt_decimal(row.get("calories_kcal")),
        protein_g=_opt_decimal(row.get("protein_g")),
        carbohydrate_g=_opt_decimal(row.get("carbohydrate_g")),
        fat_g=_opt_decimal(row.get("fat_g")),
        nutrition_basis_quantity=_opt_decimal(row.get("nutrition_basis_quantity")),
    )


_INGREDIENT_SELECT_COLUMNS = """
    i.ingredient_id,
    i.name,
    i.category,
    i.default_unit_id,
    i.created_by,
    i.description,
    i.barcode,
    i.brand,
    i.default_storage_type,
    i.default_shelf_life_days,
    i.is_perishable,
    i.is_verified,
    i.verified_by,
    i.verified_at,
    i.status,
    i.calories_kcal,
    i.protein_g,
    i.carbohydrate_g,
    i.fat_g,
    i.nutrition_basis_quantity,
    u.symbol AS default_unit_symbol,
    u.full_name AS default_unit_name,
    u.measurement_type,
    u.base_multiplier
"""


def _ingredient_conflict_from_exc(exc: Exception) -> ConflictError:
    message = str(exc)
    if "uq_ingredients_barcode" in message or "barcode" in message:
        return ConflictError(
            "An ingredient with that barcode already exists.",
            field_errors={"barcode": "An ingredient with this barcode already exists."},
        )
    return ConflictError(
        "An ingredient with that canonical name already exists.",
        field_errors={"name": "An ingredient with this name already exists."},
    )


@dataclass(frozen=True)
class UnitReferenceCounts:
    ingredients: int = 0
    pantry_items: int = 0
    recipe_ingredients: int = 0
    shopping_list_items: int = 0

    @property
    def total(self) -> int:
        return (
            self.ingredients
            + self.pantry_items
            + self.recipe_ingredients
            + self.shopping_list_items
        )


@dataclass(frozen=True)
class IngredientReferenceCounts:
    pantry_items: int = 0
    recipe_ingredients: int = 0
    shopping_list_items: int = 0

    @property
    def total(self) -> int:
        return self.pantry_items + self.recipe_ingredients + self.shopping_list_items


class UnitRepository:
    """Raw parameterized SQL access for Units."""

    def list_all(self, connection, *, measurement_type: str | None = None) -> list[Unit]:
        params: list[object] = []
        where = ""
        if measurement_type:
            if measurement_type not in ALLOWED_MEASUREMENT_TYPES:
                return []
            where = "WHERE measurement_type = %s"
            params.append(measurement_type)
        sql = f"""
            SELECT unit_id, symbol, full_name, measurement_type, base_multiplier
            FROM Units
            {where}
            ORDER BY measurement_type ASC, base_multiplier ASC, unit_id ASC
        """
        with connection.cursor() as cursor:
            cursor.execute(sql, tuple(params))
            return [_row_to_unit(row) for row in cursor.fetchall()]

    def get(self, connection, unit_id: int) -> Unit | None:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT unit_id, symbol, full_name, measurement_type, base_multiplier
                FROM Units
                WHERE unit_id = %s
                """,
                (unit_id,),
            )
            row = cursor.fetchone()
        return _row_to_unit(row) if row else None

    def count_references(self, connection, unit_id: int) -> UnitReferenceCounts:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT
                    (SELECT COUNT(*) FROM Ingredients WHERE default_unit_id = %s) AS ingredients,
                    (SELECT COUNT(*) FROM PantryItems WHERE unit_id = %s) AS pantry_items,
                    (SELECT COUNT(*) FROM RecipeIngredients WHERE unit_id = %s) AS recipe_ingredients,
                    (SELECT COUNT(*) FROM ShoppingListItems WHERE unit_id = %s) AS shopping_list_items
                """,
                (unit_id, unit_id, unit_id, unit_id),
            )
            row = cursor.fetchone() or {}
        return UnitReferenceCounts(
            ingredients=int(row.get("ingredients", 0)),
            pantry_items=int(row.get("pantry_items", 0)),
            recipe_ingredients=int(row.get("recipe_ingredients", 0)),
            shopping_list_items=int(row.get("shopping_list_items", 0)),
        )

    def create(self, connection, command: UnitCommand) -> Unit:
        is_base = 1 if command.base_multiplier == Decimal("1") else 0
        try:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    INSERT INTO Units (
                        symbol, full_name, measurement_type, base_multiplier, is_base_unit
                    )
                    VALUES (%s, %s, %s, %s, %s)
                    """,
                    (
                        command.symbol,
                        command.full_name,
                        command.measurement_type,
                        command.base_multiplier,
                        is_base,
                    ),
                )
                unit_id = int(cursor.lastrowid)
        except Exception as exc:
            if _mysql_error_code(exc) == 1062:
                if "uq_units_base_dimension" in str(exc) or "base_dimension_key" in str(exc):
                    raise ConflictError(
                        f"A base unit (multiplier 1) already exists for {command.measurement_type}.",
                        field_errors={
                            "base_multiplier": "Each measurement dimension can have only one base unit."
                        },
                    ) from exc
                raise ConflictError(
                    "A unit with that symbol or full name already exists.",
                    field_errors={"symbol": "Unit symbol and full name must be unique."},
                ) from exc
            raise
        created = self.get(connection, unit_id)
        assert created is not None
        return created

    def update(self, connection, unit_id: int, command: UnitCommand) -> Unit | None:
        is_base = 1 if command.base_multiplier == Decimal("1") else 0
        try:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    UPDATE Units
                    SET symbol = %s,
                        full_name = %s,
                        measurement_type = %s,
                        base_multiplier = %s,
                        is_base_unit = %s
                    WHERE unit_id = %s
                    """,
                    (
                        command.symbol,
                        command.full_name,
                        command.measurement_type,
                        command.base_multiplier,
                        is_base,
                        unit_id,
                    ),
                )
        except Exception as exc:
            if _mysql_error_code(exc) == 1062:
                if "uq_units_base_dimension" in str(exc) or "base_dimension_key" in str(exc):
                    raise ConflictError(
                        f"A base unit (multiplier 1) already exists for {command.measurement_type}.",
                        field_errors={
                            "base_multiplier": "Each measurement dimension can have only one base unit."
                        },
                    ) from exc
                raise ConflictError(
                    "A unit with that symbol or full name already exists.",
                    field_errors={"symbol": "Unit symbol and full name must be unique."},
                ) from exc
            raise
        return self.get(connection, unit_id)

    def delete(self, connection, unit_id: int) -> bool:
        try:
            with connection.cursor() as cursor:
                cursor.execute("DELETE FROM Units WHERE unit_id = %s", (unit_id,))
                return cursor.rowcount > 0
        except Exception as exc:
            if _mysql_error_code(exc) == 1451:
                raise ConflictError(
                    "This unit is referenced by existing ingredients or records and cannot be deleted."
                ) from exc
            raise


class IngredientRepository:
    """Raw parameterized SQL access for canonical Ingredients."""

    def search(
        self,
        connection,
        *,
        query: str | None = None,
        category: str | None = None,
        measurement_type: str | None = None,
        exclude_allergen_id: int | None = None,
        dietary_tag_id: int | None = None,
        sort: str = "name_asc",
        page: int = 1,
        per_page: int = 25,
    ) -> tuple[list[Ingredient], int]:
        order_by = INGREDIENT_SORT_CLAUSES.get(sort, INGREDIENT_SORT_CLAUSES["name_asc"])
        conditions: list[str] = []
        params: list[object] = []

        if query:
            cleaned = query.strip()
            if cleaned:
                escaped = (
                    cleaned.replace("\\", "\\\\")
                    .replace("%", "\\%")
                    .replace("_", "\\_")
                )
                conditions.append("(i.name LIKE %s ESCAPE '\\\\' OR i.category LIKE %s ESCAPE '\\\\')")
                like_term = f"%{escaped}%"
                params.extend([like_term, like_term])

        if category:
            cleaned_category = category.strip()
            if cleaned_category:
                conditions.append("i.category = %s")
                params.append(cleaned_category)

        if measurement_type:
            cleaned_type = measurement_type.strip().lower()
            if cleaned_type in ALLOWED_MEASUREMENT_TYPES:
                conditions.append("u.measurement_type = %s")
                params.append(cleaned_type)

        if exclude_allergen_id is not None:
            conditions.append(
                "NOT EXISTS (SELECT 1 FROM IngredientAllergens ia "
                "WHERE ia.ingredient_id = i.ingredient_id AND ia.allergen_id = %s)"
            )
            params.append(int(exclude_allergen_id))

        if dietary_tag_id is not None:
            conditions.append(
                "EXISTS (SELECT 1 FROM IngredientDietaryTags idt "
                "WHERE idt.ingredient_id = i.ingredient_id AND idt.tag_id = %s)"
            )
            params.append(int(dietary_tag_id))

        where_clause = f"WHERE {' AND '.join(conditions)}" if conditions else ""
        safe_page = max(1, int(page))
        safe_per_page = max(1, min(100, int(per_page)))
        offset = (safe_page - 1) * safe_per_page

        count_sql = f"""
            SELECT COUNT(*) AS total
            FROM Ingredients i
            INNER JOIN Units u ON u.unit_id = i.default_unit_id
            {where_clause}
        """
        data_sql = f"""
            SELECT {_INGREDIENT_SELECT_COLUMNS}
            FROM Ingredients i
            INNER JOIN Units u ON u.unit_id = i.default_unit_id
            {where_clause}
            ORDER BY {order_by}
            LIMIT %s OFFSET %s
        """

        with connection.cursor() as cursor:
            cursor.execute(count_sql, tuple(params))
            total = int((cursor.fetchone() or {}).get("total", 0))
            cursor.execute(data_sql, tuple(params) + (safe_per_page, offset))
            items = [_row_to_ingredient(row) for row in cursor.fetchall()]

        return items, total

    def list_categories(self, connection) -> list[str]:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT DISTINCT category
                FROM Ingredients
                ORDER BY category ASC
                """
            )
            return [str(row["category"]) for row in cursor.fetchall()]

    def list_all_summary(self, connection) -> list[Ingredient]:
        with connection.cursor() as cursor:
            cursor.execute(
                f"""
                SELECT {_INGREDIENT_SELECT_COLUMNS}
                FROM Ingredients i
                INNER JOIN Units u ON u.unit_id = i.default_unit_id
                ORDER BY i.name ASC, i.ingredient_id ASC
                """
            )
            return [_row_to_ingredient(row) for row in cursor.fetchall()]

    def get(self, connection, ingredient_id: int) -> Ingredient | None:
        with connection.cursor() as cursor:
            cursor.execute(
                f"""
                SELECT {_INGREDIENT_SELECT_COLUMNS}
                FROM Ingredients i
                INNER JOIN Units u ON u.unit_id = i.default_unit_id
                WHERE i.ingredient_id = %s
                """,
                (ingredient_id,),
            )
            row = cursor.fetchone()
        return _row_to_ingredient(row) if row else None

    def count_references(self, connection, ingredient_id: int) -> IngredientReferenceCounts:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT
                    (SELECT COUNT(*) FROM PantryItems WHERE ingredient_id = %s) AS pantry_items,
                    (SELECT COUNT(*) FROM RecipeIngredients WHERE ingredient_id = %s) AS recipe_ingredients,
                    (SELECT COUNT(*) FROM ShoppingListItems WHERE ingredient_id = %s) AS shopping_list_items
                """,
                (ingredient_id, ingredient_id, ingredient_id),
            )
            row = cursor.fetchone() or {}
        return IngredientReferenceCounts(
            pantry_items=int(row.get("pantry_items", 0)),
            recipe_ingredients=int(row.get("recipe_ingredients", 0)),
            shopping_list_items=int(row.get("shopping_list_items", 0)),
        )

    def create(
        self,
        connection,
        command: IngredientCommand,
        *,
        created_by: uuid.UUID | None = None,
        verified_by: uuid.UUID | None = None,
    ) -> Ingredient:
        creator_bytes = uuid_to_db(created_by) if created_by is not None else None
        verifier_bytes = uuid_to_db(verified_by) if verified_by is not None else None
        is_verified = 1 if verified_by is not None else 0
        try:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    INSERT INTO Ingredients (
                        name, category, default_unit_id, created_by,
                        description, barcode, brand, default_storage_type,
                        default_shelf_life_days, is_perishable,
                        is_verified, verified_by, verified_at,
                        calories_kcal, protein_g, carbohydrate_g, fat_g,
                        nutrition_basis_quantity
                    )
                    VALUES (
                        %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                        %s, %s, IF(%s = 1, CURRENT_TIMESTAMP(6), NULL),
                        %s, %s, %s, %s, %s
                    )
                    """,
                    (
                        command.name,
                        command.category,
                        command.default_unit_id,
                        creator_bytes,
                        command.description,
                        command.barcode,
                        command.brand,
                        command.default_storage_type,
                        command.default_shelf_life_days,
                        1 if command.is_perishable else 0,
                        is_verified,
                        verifier_bytes,
                        is_verified,
                        command.calories_kcal,
                        command.protein_g,
                        command.carbohydrate_g,
                        command.fat_g,
                        command.nutrition_basis_quantity,
                    ),
                )
                ingredient_id = int(cursor.lastrowid)
        except Exception as exc:
            code = _mysql_error_code(exc)
            if code == 1062:
                raise _ingredient_conflict_from_exc(exc) from exc
            if code == 1452:
                raise ValidationError(
                    "The selected default unit does not exist.",
                    field_errors={"default_unit_id": "Choose an existing default unit."},
                ) from exc
            raise
        created = self.get(connection, ingredient_id)
        assert created is not None
        return created

    def update(
        self,
        connection,
        ingredient_id: int,
        command: IngredientCommand,
        *,
        updated_by: uuid.UUID | None = None,
        is_verified: bool | None = None,
        verified_by: uuid.UUID | None = None,
    ) -> Ingredient | None:
        updater_bytes = uuid_to_db(updated_by) if updated_by is not None else None
        verifier_bytes = uuid_to_db(verified_by) if verified_by is not None else None
        verify_clause = ""
        verify_params: list[object] = []
        if is_verified is True:
            verify_clause = """,
                        is_verified = 1,
                        verified_by = COALESCE(verified_by, %s),
                        verified_at = COALESCE(verified_at, CURRENT_TIMESTAMP(6))"""
            verify_params.append(verifier_bytes)
        elif is_verified is False:
            verify_clause = """,
                        is_verified = 0,
                        verified_by = NULL,
                        verified_at = NULL"""
        try:
            with connection.cursor() as cursor:
                cursor.execute(
                    f"""
                    UPDATE Ingredients
                    SET name = %s,
                        category = %s,
                        default_unit_id = %s,
                        description = %s,
                        barcode = %s,
                        brand = %s,
                        default_storage_type = %s,
                        default_shelf_life_days = %s,
                        is_perishable = %s,
                        calories_kcal = %s,
                        protein_g = %s,
                        carbohydrate_g = %s,
                        fat_g = %s,
                        nutrition_basis_quantity = %s,
                        updated_by = COALESCE(%s, updated_by){verify_clause}
                    WHERE ingredient_id = %s
                    """,
                    (
                        command.name,
                        command.category,
                        command.default_unit_id,
                        command.description,
                        command.barcode,
                        command.brand,
                        command.default_storage_type,
                        command.default_shelf_life_days,
                        1 if command.is_perishable else 0,
                        command.calories_kcal,
                        command.protein_g,
                        command.carbohydrate_g,
                        command.fat_g,
                        command.nutrition_basis_quantity,
                        updater_bytes,
                        *verify_params,
                        ingredient_id,
                    ),
                )
        except Exception as exc:
            code = _mysql_error_code(exc)
            if code == 1062:
                raise _ingredient_conflict_from_exc(exc) from exc
            if code == 1452:
                raise ValidationError(
                    "The selected default unit does not exist.",
                    field_errors={"default_unit_id": "Choose an existing default unit."},
                ) from exc
            raise
        return self.get(connection, ingredient_id)

    def set_verified(
        self,
        connection,
        ingredient_id: int,
        *,
        verified_by: uuid.UUID,
    ) -> Ingredient | None:
        verifier_bytes = uuid_to_db(verified_by)
        with connection.cursor() as cursor:
            cursor.execute(
                """
                UPDATE Ingredients
                SET is_verified = 1,
                    verified_by = %s,
                    verified_at = CURRENT_TIMESTAMP(6),
                    updated_by = %s
                WHERE ingredient_id = %s
                """,
                (verifier_bytes, verifier_bytes, ingredient_id),
            )
        return self.get(connection, ingredient_id)

    def list_allergens(self, connection) -> list[Allergen]:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT allergen_id, name, slug
                FROM Allergens
                ORDER BY allergen_id ASC
                """
            )
            return [
                Allergen(
                    allergen_id=int(row["allergen_id"]),
                    name=str(row["name"]),
                    slug=str(row["slug"]),
                )
                for row in cursor.fetchall()
            ]

    def list_dietary_tags(self, connection) -> list[IngredientDietaryTag]:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT tag_id, name, slug
                FROM DietaryTags
                ORDER BY name ASC
                """
            )
            return [
                IngredientDietaryTag(
                    tag_id=int(row["tag_id"]),
                    name=str(row["name"]),
                    slug=str(row.get("slug") or ""),
                )
                for row in cursor.fetchall()
            ]

    def list_ingredient_allergens(
        self, connection, ingredient_id: int
    ) -> list[IngredientAllergen]:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT a.allergen_id, a.name, a.slug, ia.relation_type
                FROM IngredientAllergens ia
                INNER JOIN Allergens a ON a.allergen_id = ia.allergen_id
                WHERE ia.ingredient_id = %s
                ORDER BY a.allergen_id ASC
                """,
                (ingredient_id,),
            )
            return [
                IngredientAllergen(
                    allergen_id=int(row["allergen_id"]),
                    name=str(row["name"]),
                    slug=str(row["slug"]),
                    relation_type=str(row["relation_type"]),
                )
                for row in cursor.fetchall()
            ]

    def replace_ingredient_allergens(
        self,
        connection,
        ingredient_id: int,
        pairs: list[tuple[int, str]],
    ) -> None:
        cleaned: list[tuple[int, str]] = []
        seen: set[int] = set()
        for allergen_id, relation_type in pairs:
            aid = int(allergen_id)
            if aid in seen:
                continue
            seen.add(aid)
            rel = relation_type if relation_type in ALLOWED_ALLERGEN_RELATIONS else "contains"
            cleaned.append((aid, rel))
        with connection.cursor() as cursor:
            cursor.execute(
                "DELETE FROM IngredientAllergens WHERE ingredient_id = %s",
                (ingredient_id,),
            )
            for aid, rel in cleaned:
                cursor.execute(
                    """
                    INSERT INTO IngredientAllergens (ingredient_id, allergen_id, relation_type)
                    VALUES (%s, %s, %s)
                    """,
                    (ingredient_id, aid, rel),
                )

    def list_ingredient_dietary_tags(
        self, connection, ingredient_id: int
    ) -> list[IngredientDietaryTag]:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT dt.tag_id, dt.name, dt.slug
                FROM IngredientDietaryTags idt
                INNER JOIN DietaryTags dt ON dt.tag_id = idt.tag_id
                WHERE idt.ingredient_id = %s
                ORDER BY dt.name ASC
                """,
                (ingredient_id,),
            )
            return [
                IngredientDietaryTag(
                    tag_id=int(row["tag_id"]),
                    name=str(row["name"]),
                    slug=str(row.get("slug") or ""),
                )
                for row in cursor.fetchall()
            ]

    def replace_ingredient_dietary_tags(
        self,
        connection,
        ingredient_id: int,
        tag_ids: list[int],
    ) -> None:
        unique_ids = list(dict.fromkeys(int(t) for t in tag_ids if int(t) > 0))
        with connection.cursor() as cursor:
            cursor.execute(
                "DELETE FROM IngredientDietaryTags WHERE ingredient_id = %s",
                (ingredient_id,),
            )
            for tag_id in unique_ids:
                cursor.execute(
                    """
                    INSERT INTO IngredientDietaryTags (ingredient_id, tag_id)
                    VALUES (%s, %s)
                    """,
                    (ingredient_id, tag_id),
                )

    def delete(self, connection, ingredient_id: int) -> bool:
        try:
            with connection.cursor() as cursor:
                cursor.execute(
                    "DELETE FROM Ingredients WHERE ingredient_id = %s",
                    (ingredient_id,),
                )
                return cursor.rowcount > 0
        except Exception as exc:
            if _mysql_error_code(exc) == 1451:
                raise ConflictError(
                    "This ingredient is referenced by pantry lots, recipes, or shopping lists and cannot be deleted."
                ) from exc
            raise
