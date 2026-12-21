"""Use-case service for canonical Ingredients and Units (FR-04, WBS-4.1)."""

from __future__ import annotations

from dataclasses import dataclass, replace
import math
from typing import Callable
import uuid

from smart_pantry.core.database import get_db, transaction
from smart_pantry.core.errors import ConflictError, NotFoundError, ValidationError
from smart_pantry.models.pantry import (
    ALLOWED_MEASUREMENT_TYPES,
    Allergen,
    Ingredient,
    IngredientAllergen,
    IngredientCommand,
    IngredientDietaryTag,
    Unit,
    UnitCommand,
)
from smart_pantry.repositories.catalog_repository import (
    INGREDIENT_SORT_CLAUSES,
    IngredientReferenceCounts,
    IngredientRepository,
    UnitReferenceCounts,
    UnitRepository,
)


@dataclass(frozen=True)
class IngredientSearchPage:
    items: list[Ingredient]
    total: int
    page: int
    per_page: int
    total_pages: int
    query: str
    category: str
    measurement_type: str
    sort: str
    categories: list[str]
    exclude_allergen_id: int | None = None
    dietary_tag_id: int | None = None


@dataclass(frozen=True)
class IngredientDetail:
    ingredient: Ingredient
    compatible_units: list[Unit]
    references: IngredientReferenceCounts
    allergens: list[IngredientAllergen] = None  # type: ignore[assignment]
    dietary_tags: list[IngredientDietaryTag] = None  # type: ignore[assignment]

    def __post_init__(self) -> None:
        if self.allergens is None:
            object.__setattr__(self, "allergens", list(self.ingredient.allergens))
        if self.dietary_tags is None:
            object.__setattr__(self, "dietary_tags", list(self.ingredient.dietary_tags))


class CatalogService:
    """Service coordinating public catalog reads and admin catalog maintenance."""

    def __init__(
        self,
        *,
        unit_repo: UnitRepository | None = None,
        ingredient_repo: IngredientRepository | None = None,
        connection_provider: Callable[[], object] | None = None,
    ) -> None:
        self.unit_repo = unit_repo or UnitRepository()
        self.ingredient_repo = ingredient_repo or IngredientRepository()
        self._connection_provider = connection_provider or get_db

    def _conn(self):
        return self._connection_provider()

    # ------------------------------------------------------------------
    # Public read use cases (Guest / Member / Admin)
    # ------------------------------------------------------------------

    def list_units(self, *, measurement_type: str | None = None) -> list[Unit]:
        cleaned_type = (measurement_type or "").strip().lower() or None
        if cleaned_type and cleaned_type not in ALLOWED_MEASUREMENT_TYPES:
            raise ValidationError(
                "Unsupported measurement type filter.",
                field_errors={
                    "measurement_type": "Choose mass, volume, or count."
                },
            )
        return self.unit_repo.list_all(self._conn(), measurement_type=cleaned_type)

    def get_unit(self, unit_id: int) -> Unit:
        unit = self.unit_repo.get(self._conn(), unit_id)
        if unit is None:
            raise NotFoundError("Measurement unit not found.")
        return unit

    def get_unit_references(self, unit_id: int) -> UnitReferenceCounts:
        return self.unit_repo.count_references(self._conn(), unit_id)

    def list_allergens(self) -> list[Allergen]:
        if not hasattr(self.ingredient_repo, "list_allergens"):
            return []
        try:
            return self.ingredient_repo.list_allergens(self._conn())
        except Exception:
            return []

    def list_dietary_tags(self) -> list[IngredientDietaryTag]:
        if not hasattr(self.ingredient_repo, "list_dietary_tags"):
            return []
        try:
            return self.ingredient_repo.list_dietary_tags(self._conn())
        except Exception:
            return []

    def _hydrate_ingredient_tags(self, conn, ingredient: Ingredient) -> Ingredient:
        allergens: tuple[IngredientAllergen, ...] = ingredient.allergens
        dietary_tags: tuple[IngredientDietaryTag, ...] = ingredient.dietary_tags
        if hasattr(self.ingredient_repo, "list_ingredient_allergens"):
            allergens = tuple(
                self.ingredient_repo.list_ingredient_allergens(conn, ingredient.ingredient_id)
            )
        if hasattr(self.ingredient_repo, "list_ingredient_dietary_tags"):
            dietary_tags = tuple(
                self.ingredient_repo.list_ingredient_dietary_tags(
                    conn, ingredient.ingredient_id
                )
            )
        return replace(ingredient, allergens=allergens, dietary_tags=dietary_tags)

    def search_ingredients(
        self,
        *,
        query: str | None = None,
        category: str | None = None,
        measurement_type: str | None = None,
        exclude_allergen_id: int | None = None,
        dietary_tag_id: int | None = None,
        sort: str = "name_asc",
        page: int = 1,
        per_page: int = 25,
    ) -> IngredientSearchPage:
        cleaned_query = (query or "").strip()
        cleaned_category = (category or "").strip()
        cleaned_type = (measurement_type or "").strip().lower()
        if cleaned_type and cleaned_type not in ALLOWED_MEASUREMENT_TYPES:
            cleaned_type = ""
        safe_sort = sort if sort in INGREDIENT_SORT_CLAUSES else "name_asc"
        safe_page = max(1, int(page))
        safe_per_page = max(1, min(100, int(per_page)))

        conn = self._conn()
        search_kwargs: dict[str, object] = {
            "query": cleaned_query or None,
            "category": cleaned_category or None,
            "measurement_type": cleaned_type or None,
            "sort": safe_sort,
            "page": safe_page,
            "per_page": safe_per_page,
        }
        if exclude_allergen_id is not None:
            search_kwargs["exclude_allergen_id"] = int(exclude_allergen_id)
        if dietary_tag_id is not None:
            search_kwargs["dietary_tag_id"] = int(dietary_tag_id)
        items, total = self.ingredient_repo.search(conn, **search_kwargs)
        categories = self.ingredient_repo.list_categories(conn)
        total_pages = max(1, math.ceil(total / safe_per_page)) if total else 1

        return IngredientSearchPage(
            items=items,
            total=total,
            page=safe_page,
            per_page=safe_per_page,
            total_pages=total_pages,
            query=cleaned_query,
            category=cleaned_category,
            measurement_type=cleaned_type,
            sort=safe_sort,
            categories=categories,
            exclude_allergen_id=exclude_allergen_id,
            dietary_tag_id=dietary_tag_id,
        )

    def get_ingredient_detail(self, ingredient_id: int) -> IngredientDetail:
        conn = self._conn()
        ingredient = self.ingredient_repo.get(conn, ingredient_id)
        if ingredient is None:
            raise NotFoundError("Ingredient not found.")
        hydrated = self._hydrate_ingredient_tags(conn, ingredient)
        compatible = self.unit_repo.list_all(
            conn, measurement_type=hydrated.measurement_type or None
        )
        references = self.ingredient_repo.count_references(conn, ingredient_id)
        return IngredientDetail(
            ingredient=hydrated,
            compatible_units=compatible,
            references=references,
            allergens=list(hydrated.allergens),
            dietary_tags=list(hydrated.dietary_tags),
        )

    def list_ingredients_for_selection(self) -> list[Ingredient]:
        return self.ingredient_repo.list_all_summary(self._conn())

    # ------------------------------------------------------------------
    # Admin maintenance use cases (FR-04)
    # ------------------------------------------------------------------

    def create_unit(self, command: UnitCommand) -> Unit:
        with transaction(self._conn()) as conn:
            return self.unit_repo.create(conn, command)

    def update_unit(self, unit_id: int, command: UnitCommand) -> Unit:
        with transaction(self._conn()) as conn:
            existing = self.unit_repo.get(conn, unit_id)
            if existing is None:
                raise NotFoundError("Measurement unit not found.")
            refs = self.unit_repo.count_references(conn, unit_id)
            if refs.total > 0 and (
                command.measurement_type != existing.measurement_type
                or command.base_multiplier != existing.base_multiplier
            ):
                raise ConflictError(
                    "Referenced units cannot change their measurement dimension or base multiplier.",
                    field_errors={
                        "measurement_type": "Dimension and multiplier are locked while this unit is referenced.",
                    },
                )
            updated = self.unit_repo.update(conn, unit_id, command)
            assert updated is not None
            return updated

    def delete_unit(self, unit_id: int) -> None:
        with transaction(self._conn()) as conn:
            existing = self.unit_repo.get(conn, unit_id)
            if existing is None:
                raise NotFoundError("Measurement unit not found.")
            refs = self.unit_repo.count_references(conn, unit_id)
            if refs.total > 0:
                raise ConflictError(
                    "This unit is referenced by existing ingredients, pantry lots, recipes, or shopping lists and cannot be deleted."
                )
            self.unit_repo.delete(conn, unit_id)

    def create_ingredient(
        self,
        command: IngredientCommand,
        *,
        created_by: uuid.UUID | None = None,
        verified_by: uuid.UUID | None = None,
        allergen_relations: list[tuple[int, str]] | None = None,
        dietary_tag_ids: list[int] | None = None,
    ) -> Ingredient:
        with transaction(self._conn()) as conn:
            unit = self.unit_repo.get(conn, command.default_unit_id)
            if unit is None:
                raise ValidationError(
                    "The selected default unit does not exist.",
                    field_errors={"default_unit_id": "Choose an existing default unit."},
                )
            if isinstance(self.ingredient_repo, IngredientRepository):
                created = self.ingredient_repo.create(
                    conn,
                    command,
                    created_by=created_by,
                    verified_by=verified_by,
                )
            else:
                created = self.ingredient_repo.create(
                    conn, command, created_by=created_by
                )
            if allergen_relations is not None and hasattr(
                self.ingredient_repo, "replace_ingredient_allergens"
            ):
                self.ingredient_repo.replace_ingredient_allergens(
                    conn, created.ingredient_id, allergen_relations
                )
            if dietary_tag_ids is not None and hasattr(
                self.ingredient_repo, "replace_ingredient_dietary_tags"
            ):
                self.ingredient_repo.replace_ingredient_dietary_tags(
                    conn, created.ingredient_id, dietary_tag_ids
                )
            return self._hydrate_ingredient_tags(conn, created)

    def update_ingredient(
        self,
        ingredient_id: int,
        command: IngredientCommand,
        *,
        updated_by: uuid.UUID | None = None,
        is_verified: bool | None = None,
        verified_by: uuid.UUID | None = None,
        allergen_relations: list[tuple[int, str]] | None = None,
        dietary_tag_ids: list[int] | None = None,
    ) -> Ingredient:
        with transaction(self._conn()) as conn:
            existing = self.ingredient_repo.get(conn, ingredient_id)
            if existing is None:
                raise NotFoundError("Ingredient not found.")
            new_unit = self.unit_repo.get(conn, command.default_unit_id)
            if new_unit is None:
                raise ValidationError(
                    "The selected default unit does not exist.",
                    field_errors={"default_unit_id": "Choose an existing default unit."},
                )
            refs = self.ingredient_repo.count_references(conn, ingredient_id)
            if refs.total > 0 and new_unit.measurement_type != existing.measurement_type:
                raise ConflictError(
                    "Cannot change the default unit dimension while this ingredient is referenced by existing records.",
                    field_errors={
                        "default_unit_id": (
                            f"Choose a {existing.measurement_type} unit because this ingredient is already referenced."
                        )
                    },
                )
            if isinstance(self.ingredient_repo, IngredientRepository):
                updated = self.ingredient_repo.update(
                    conn,
                    ingredient_id,
                    command,
                    updated_by=updated_by,
                    is_verified=is_verified,
                    verified_by=verified_by,
                )
            else:
                updated = self.ingredient_repo.update(conn, ingredient_id, command)
            assert updated is not None
            if allergen_relations is not None and hasattr(
                self.ingredient_repo, "replace_ingredient_allergens"
            ):
                self.ingredient_repo.replace_ingredient_allergens(
                    conn, ingredient_id, allergen_relations
                )
            if dietary_tag_ids is not None and hasattr(
                self.ingredient_repo, "replace_ingredient_dietary_tags"
            ):
                self.ingredient_repo.replace_ingredient_dietary_tags(
                    conn, ingredient_id, dietary_tag_ids
                )
            return self._hydrate_ingredient_tags(conn, updated)

    def verify_ingredient(
        self,
        ingredient_id: int,
        *,
        verified_by: uuid.UUID,
    ) -> Ingredient:
        with transaction(self._conn()) as conn:
            existing = self.ingredient_repo.get(conn, ingredient_id)
            if existing is None:
                raise NotFoundError("Ingredient not found.")
            if hasattr(self.ingredient_repo, "set_verified"):
                verified = self.ingredient_repo.set_verified(
                    conn, ingredient_id, verified_by=verified_by
                )
            else:
                verified = replace(existing, is_verified=True, verified_by=verified_by)
            assert verified is not None
            return self._hydrate_ingredient_tags(conn, verified)

    def delete_ingredient(self, ingredient_id: int) -> None:
        with transaction(self._conn()) as conn:
            existing = self.ingredient_repo.get(conn, ingredient_id)
            if existing is None:
                raise NotFoundError("Ingredient not found.")
            refs = self.ingredient_repo.count_references(conn, ingredient_id)
            if refs.total > 0:
                raise ConflictError(
                    "This ingredient is referenced by pantry lots, recipes, or shopping lists and cannot be deleted."
                )
            self.ingredient_repo.delete(conn, ingredient_id)
