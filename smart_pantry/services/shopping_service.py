"""Transactional shopping and purchase workflows (FR-11--14)."""

from __future__ import annotations

from datetime import date
from decimal import InvalidOperation
import uuid

from smart_pantry.core.database import get_db, transaction
from smart_pantry.core.errors import ConflictError, NotFoundError, ValidationError
from smart_pantry.models.pantry import MAX_QUANTITY, PantryLotCommand, parse_decimal
from smart_pantry.models.shopping import (
    PurchaseResult,
    RecipeNeed,
    ShoppingList,
    ShoppingListItem,
    convert_up,
    validate_id,
    validate_purchased_flag,
    validate_servings,
    validate_status,
    validate_title,
)
from smart_pantry.repositories.catalog_repository import IngredientRepository, UnitRepository
from smart_pantry.repositories.pantry_repository import PantryRepository
from smart_pantry.repositories.shopping_repository import ShoppingRepository as Repo


# The catalog and pantry modules own these tables, so their SQL is reused here.
_ingredients = IngredientRepository()
_units = UnitRepository()
_pantry = PantryRepository()


def _lock_list(conn, user_id: uuid.UUID, list_id: int, *, must_be_open: bool) -> ShoppingList:
    found = Repo.get_list(conn, user_id, list_id, lock=True)
    if found is None:
        raise NotFoundError("Shopping list not found.")
    if must_be_open and found.status != "open":
        raise ConflictError("This list is archived. Reopen it before changing items.")
    return found


def _lock_editable_item(
    conn, user_id: uuid.UUID, list_id: int, ingredient_id: int
) -> ShoppingListItem:
    _lock_list(conn, user_id, list_id, must_be_open=True)
    item = Repo.lock_item(conn, user_id, list_id, ingredient_id)
    if item is None:
        raise NotFoundError("Shopping item not found.")
    if item.purchased_pantry_item_id is not None:
        raise ConflictError("This purchase is already in the pantry and cannot be changed.")
    return item


def _check_unit(conn, ingredient_id: int, unit_id: int):
    """Reject a wrong unit; otherwise return its multiplier to the base unit."""
    ingredient = _ingredients.get(conn, ingredient_id)
    if ingredient is None:
        message = "Choose an existing ingredient."
        raise ValidationError(message, field_errors={"ingredient_id": message})
    unit = _units.get(conn, unit_id)
    if unit is None or unit.measurement_type != ingredient.measurement_type:
        message = f"Choose a {ingredient.measurement_type} unit for this ingredient."
        raise ValidationError(message, field_errors={"unit_id": message})
    return unit.base_multiplier


def _parse_quantity(value):
    try:
        return parse_decimal(value, field_name="quantity", label="Quantity")
    except InvalidOperation:  # huge values such as 1e99 cannot be rounded
        message = "Quantity is too large."
        raise ValidationError(message, field_errors={"quantity": message}) from None


def _add_or_merge(
    conn,
    user_id,
    list_id,
    item,
    ingredient_id,
    unit_id,
    quantity,
    base_multiplier,
    source_recipe_id=None,
) -> None:
    """Insert a row, or add to the unpurchased row and keep that row's unit.

    source_recipe_id records the recipe whose shortage produced the line. A merged
    line keeps the source it already had; a manual line gains the recipe's id.
    """
    if item is None:
        if quantity > MAX_QUANTITY:
            raise ValidationError("The quantity is too large.")
        Repo.insert_item(conn, list_id, ingredient_id, unit_id, quantity, source_recipe_id)
        return
    total = item.quantity + convert_up(quantity, base_multiplier, item.base_multiplier)
    if total > MAX_QUANTITY:
        raise ValidationError("The combined quantity is too large.")
    Repo.update_item(
        conn,
        user_id,
        list_id,
        ingredient_id,
        unit_id=item.unit_id,
        quantity=total,
        source_recipe_id=source_recipe_id,
    )


def _read_needs(conn, user_id, recipe_id, servings, today) -> tuple[str, list[RecipeNeed]]:
    recipe = Repo.get_visible_recipe(conn, user_id, recipe_id)
    if recipe is None:
        raise NotFoundError("Recipe not found.")
    if not recipe["line_count"]:
        raise ValidationError("The selected recipe has no ingredients.")
    if Repo.has_incompatible_line(conn, recipe_id):
        raise ValidationError("This recipe has a unit that does not fit its ingredient.")
    return recipe["title"], Repo.recipe_needs(conn, user_id, recipe_id, servings, today)


class ShoppingService:
    # ----- lists (FR-11) -----

    @staticmethod
    def list_lists(user_id, status="open", *, connection=None) -> list[ShoppingList]:
        return Repo.lists_for_user(connection or get_db(), user_id, validate_status(status))

    @staticmethod
    def get_list(
        user_id, list_id, *, connection=None
    ) -> tuple[ShoppingList, list[ShoppingListItem]]:
        conn = connection or get_db()
        found = Repo.get_list(conn, user_id, list_id)
        if found is None:
            raise NotFoundError("Shopping list not found.")
        return found, Repo.items_for_list(conn, user_id, list_id)

    @staticmethod
    def create_list(user_id, title, *, connection=None) -> int:
        cleaned = validate_title(title)
        with transaction(connection) as conn:
            return Repo.insert_list(conn, user_id, cleaned)

    @staticmethod
    def rename_list(user_id, list_id, title, *, connection=None) -> None:
        cleaned = validate_title(title)
        with transaction(connection) as conn:
            found = _lock_list(conn, user_id, list_id, must_be_open=False)
            Repo.update_list(conn, user_id, list_id, title=cleaned, status=found.status)

    @staticmethod
    def set_status(user_id, list_id, status, *, connection=None) -> None:
        cleaned = validate_status(status)
        with transaction(connection) as conn:
            found = _lock_list(conn, user_id, list_id, must_be_open=False)
            Repo.update_list(conn, user_id, list_id, title=found.title, status=cleaned)

    @staticmethod
    def delete_list(user_id, list_id, *, connection=None) -> None:
        with transaction(connection) as conn:
            _lock_list(conn, user_id, list_id, must_be_open=False)
            Repo.delete_list(conn, user_id, list_id)

    # ----- items (FR-12) -----

    @staticmethod
    def add_item(user_id, list_id, *, ingredient_id, unit_id, quantity, connection=None) -> None:
        ingredient_id = validate_id(ingredient_id, "ingredient_id")
        unit_id = validate_id(unit_id, "unit_id")
        amount = _parse_quantity(quantity)
        with transaction(connection) as conn:
            _lock_list(conn, user_id, list_id, must_be_open=True)
            multiplier = _check_unit(conn, ingredient_id, unit_id)
            item = Repo.lock_item(conn, user_id, list_id, ingredient_id)
            if item is not None and item.is_purchased:
                raise ConflictError(
                    "This ingredient is already purchased on this list. Use a new list."
                )
            _add_or_merge(
                conn, user_id, list_id, item, ingredient_id, unit_id, amount, multiplier
            )

    @staticmethod
    def edit_item(user_id, list_id, ingredient_id, *, unit_id, quantity, connection=None) -> None:
        unit_id = validate_id(unit_id, "unit_id")
        amount = _parse_quantity(quantity)
        with transaction(connection) as conn:
            _lock_editable_item(conn, user_id, list_id, ingredient_id)
            _check_unit(conn, ingredient_id, unit_id)
            Repo.update_item(
                conn, user_id, list_id, ingredient_id, unit_id=unit_id, quantity=amount
            )

    @staticmethod
    def mark_item(user_id, list_id, ingredient_id, is_purchased, *, connection=None) -> None:
        """Flag only. Stock is created by confirm_purchase."""
        flag = validate_purchased_flag(is_purchased)
        with transaction(connection) as conn:
            _lock_editable_item(conn, user_id, list_id, ingredient_id)
            Repo.set_purchased(conn, user_id, list_id, ingredient_id, flag)

    @staticmethod
    def remove_item(user_id, list_id, ingredient_id, *, connection=None) -> None:
        with transaction(connection) as conn:
            _lock_editable_item(conn, user_id, list_id, ingredient_id)
            Repo.delete_item(conn, user_id, list_id, ingredient_id)

    # ----- recipe shortages (FR-13) -----

    @staticmethod
    def recipe_needs(
        user_id, recipe_id, servings, *, current_date: date | None = None, connection=None
    ) -> tuple[str, list[RecipeNeed]]:
        """Return the recipe title and every line's required/available/missing amounts."""
        servings = validate_servings(servings)
        conn = connection or get_db()
        return _read_needs(conn, user_id, recipe_id, servings, current_date or date.today())

    @staticmethod
    def add_recipe_shortages(
        user_id,
        *,
        recipe_id,
        servings,
        list_id=None,
        current_date: date | None = None,
        connection=None,
    ) -> tuple[int | None, list[RecipeNeed]]:
        """Add missing amounts to an open list, or to a new one if list_id is None.

        Returns (list_id, []) and creates nothing when the pantry covers the recipe.
        If any missing ingredient is already marked purchased on the target list,
        nothing is changed and the caller is told to use a new list.
        """
        recipe_id = validate_id(recipe_id, "recipe_id")
        servings = validate_servings(servings)
        today = current_date or date.today()
        if connection is None:
            # Authentication already opened a read snapshot on this connection.
            # End it so stock is read after the list lock has been obtained.
            connection = get_db()
            connection.rollback()

        with transaction(connection) as conn:
            if list_id is not None:
                _lock_list(conn, user_id, list_id, must_be_open=True)
            title, needs = _read_needs(conn, user_id, recipe_id, servings, today)
            missing = [need for need in needs if need.missing > 0]
            if not missing:
                return list_id, []

            existing: dict[int, ShoppingListItem] = {}
            if list_id is None:
                # The recipe title can be longer than a list title.
                list_id = Repo.insert_list(conn, user_id, f"For {title}"[:120].strip())
            else:
                existing = {
                    item.ingredient_id: item
                    for item in Repo.items_for_list(conn, user_id, list_id, lock=True)
                }

            conflicts = [
                need.ingredient_name
                for need in missing
                if need.ingredient_id in existing and existing[need.ingredient_id].is_purchased
            ]
            if conflicts:
                raise ConflictError(
                    "Already purchased on this list: "
                    + ", ".join(conflicts)
                    + ". Nothing was changed. Use a new list instead."
                )

            for need in missing:
                _add_or_merge(
                    conn,
                    user_id,
                    list_id,
                    existing.get(need.ingredient_id),
                    need.ingredient_id,
                    need.unit_id,
                    need.missing,
                    need.base_multiplier,
                    source_recipe_id=recipe_id,
                )
            return list_id, missing

    # ----- purchase confirmation (FR-14, NFR-08) -----

    @staticmethod
    def confirm_purchase(
        user_id,
        list_id,
        ingredient_id,
        *,
        storage_location,
        expiration_date=None,
        connection=None,
    ) -> PurchaseResult:
        """Create one pantry lot and link it, or return the lot of an earlier try."""
        with transaction(connection) as conn:
            found = _lock_list(conn, user_id, list_id, must_be_open=False)
            item = Repo.lock_item(conn, user_id, list_id, ingredient_id)
            if item is None:
                raise NotFoundError("Shopping item not found.")
            if item.purchased_pantry_item_id is not None:
                return PurchaseResult(item.purchased_pantry_item_id, created=False)
            if found.status != "open":
                raise ConflictError("This list is archived. Reopen it first.")
            _check_unit(conn, item.ingredient_id, item.unit_id)
            # The pantry module's own rules check the location and the date.
            command = PantryLotCommand.from_mapping(
                {
                    "ingredient_id": item.ingredient_id,
                    "unit_id": item.unit_id,
                    "initial_quantity": item.quantity,
                    "storage_location": storage_location,
                    "expiration_date": expiration_date,
                }
            )
            lot = _pantry.create_lot(conn, user_id, command)
            Repo.link_lot(conn, user_id, list_id, ingredient_id, lot.pantry_item_id)
            return PurchaseResult(lot.pantry_item_id, created=True)

    # ----- form choices -----

    @staticmethod
    def form_choices(user_id, *, connection=None) -> dict:
        conn = connection or get_db()
        return {
            "recipes": Repo.visible_recipes(conn, user_id),
            "ingredients": _ingredients.list_all_summary(conn),
            "units": _units.list_all(conn),
        }
