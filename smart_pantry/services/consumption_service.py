"""Transactional consumption and reporting workflows for FR-15--18."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, ROUND_HALF_UP
import uuid

from smart_pantry.core.database import get_db, transaction
from smart_pantry.core.errors import (
    ConflictError,
    InsufficientStockError,
    NotFoundError,
    ValidationError,
)
from smart_pantry.models.consumption import (
    QUANTITY_SCALE,
    ConsumptionEvent,
    ConsumptionHistoryPage,
    MonthlyConsumptionReport,
    PantryLotForConsumption,
    RecipeForConsumption,
    UnitInfo,
    month_bounds,
    validate_history_filters,
    validate_positive_id,
    validate_positive_quantity,
    validate_positive_servings,
)
from smart_pantry.repositories.consumption_repository import ConsumptionRepository


@dataclass(frozen=True)
class _RequirementNeed:
    ingredient_id: int
    ingredient_name: str
    measurement_type: str
    base_quantity: Decimal
    display_unit: UnitInfo


def _cooking_needs(
    recipe: RecipeForConsumption, servings: int
) -> dict[int, _RequirementNeed]:
    if not recipe.requirements:
        raise ValidationError("The selected recipe has no ingredient requirements.")

    scale = Decimal(servings) / Decimal(recipe.base_servings)
    needs: dict[int, _RequirementNeed] = {}
    for line in recipe.requirements:
        if line.unit.measurement_type != line.default_unit.measurement_type:
            raise ValidationError(
                f"Recipe unit for {line.ingredient_name} is incompatible with its ingredient."
            )
        scaled_quantity = (line.required_quantity * scale).quantize(
            QUANTITY_SCALE, rounding=ROUND_HALF_UP
        )
        base_quantity = scaled_quantity * line.unit.base_multiplier
        if base_quantity <= 0:
            raise ValidationError(
                f"Scaled quantity for {line.ingredient_name} must be positive."
            )
        needs[line.ingredient_id] = _RequirementNeed(
            ingredient_id=line.ingredient_id,
            ingredient_name=line.ingredient_name,
            measurement_type=line.unit.measurement_type,
            base_quantity=base_quantity,
            display_unit=line.default_unit,
        )
    return needs


def _direct_need(
    *, ingredient_id: int, ingredient_name: str, quantity: Decimal, unit: UnitInfo
) -> dict[int, _RequirementNeed]:
    return {
        ingredient_id: _RequirementNeed(
            ingredient_id=ingredient_id,
            ingredient_name=ingredient_name,
            measurement_type=unit.measurement_type,
            base_quantity=quantity * unit.base_multiplier,
            display_unit=unit,
        )
    }


def _restored_remaining(
    lots: list[PantryLotForConsumption],
    old_deductions,
) -> dict[int, Decimal]:
    remaining = {lot.pantry_item_id: lot.remaining_quantity for lot in lots}
    lot_by_id = {lot.pantry_item_id: lot for lot in lots}
    for deduction in old_deductions:
        lot = lot_by_id.get(deduction.pantry_item_id)
        if lot is None:
            raise ConflictError("A pantry lot recorded by this event is no longer available.")
        restored = remaining[lot.pantry_item_id] + deduction.quantity_deducted
        if restored > lot.initial_quantity:
            raise ConflictError(
                "The recorded deduction cannot be restored without exceeding the lot's initial quantity."
            )
        remaining[lot.pantry_item_id] = restored
    return remaining


def _raise_shortages(shortages: list[tuple[_RequirementNeed, Decimal]]) -> None:
    messages: list[str] = []
    fields: dict[str, str] = {}
    for need, missing_base in shortages:
        missing = (missing_base / need.display_unit.base_multiplier).quantize(
            QUANTITY_SCALE, rounding=ROUND_HALF_UP
        )
        detail = f"{missing} {need.display_unit.symbol} missing"
        messages.append(f"{need.ingredient_name}: {detail}")
        fields[f"ingredient_{need.ingredient_id}"] = detail
    raise InsufficientStockError(
        "Insufficient stock for " + "; ".join(messages) + ".",
        field_errors=fields,
    )


def _allocate_fifo_with_sql(
    connection,
    user_id: uuid.UUID,
    lots: list[PantryLotForConsumption],
    needs: dict[int, _RequirementNeed],
    *,
    current_date: date,
    old_deductions=(),
    restoring_event_id: int | None = None,
) -> tuple[dict[int, Decimal], list[tuple[int, Decimal]]]:
    """Restore old effects and apply FIFO allocations calculated by MySQL."""
    remaining = _restored_remaining(lots, old_deductions)
    lot_by_id = {lot.pantry_item_id: lot for lot in lots}
    sql_allocations = ConsumptionRepository.fifo_allocations(
        connection,
        user_id,
        tuple(lot_by_id),
        tuple(
            (need.ingredient_id, need.measurement_type, need.base_quantity)
            for need in needs.values()
        ),
        current_date=current_date,
        restoring_event_id=restoring_event_id,
    )

    allocations: list[tuple[int, Decimal]] = []
    allocated_base = {ingredient_id: Decimal("0") for ingredient_id in needs}
    for allocation in sql_allocations:
        lot = lot_by_id.get(allocation.pantry_item_id)
        if lot is None or allocation.quantity <= 0:
            raise ConflictError("FIFO allocation returned an invalid pantry lot.")
        final_quantity = remaining[lot.pantry_item_id] - allocation.quantity
        if final_quantity < 0:
            raise ConflictError("FIFO allocation exceeds the available pantry stock.")
        remaining[lot.pantry_item_id] = final_quantity
        allocated_base[lot.ingredient_id] += (
            allocation.quantity * lot.unit.base_multiplier
        )
        allocations.append((lot.pantry_item_id, allocation.quantity))

    shortages = [
        (need, need.base_quantity - allocated_base[ingredient_id])
        for ingredient_id, need in needs.items()
        if allocated_base[ingredient_id] < need.base_quantity
    ]

    if shortages:
        _raise_shortages(shortages)
    return remaining, allocations


def _persist_balances(
    connection,
    user_id: uuid.UUID,
    lots: list[PantryLotForConsumption],
    final_remaining: dict[int, Decimal],
) -> None:
    for lot in lots:
        value = final_remaining[lot.pantry_item_id].quantize(
            QUANTITY_SCALE, rounding=ROUND_HALF_UP
        )
        if value != lot.remaining_quantity:
            ConsumptionRepository.set_lot_remaining(
                connection, user_id, lot.pantry_item_id, value
            )


class ConsumptionService:
    """Use-case operations for atomic consumption and owner-scoped reports."""

    @staticmethod
    def record_cooking(
        user_id: uuid.UUID,
        recipe_id: int,
        servings: int,
        *,
        connection=None,
    ) -> ConsumptionEvent:
        checked_recipe_id = validate_positive_id(recipe_id, field_name="recipe_id")
        checked_servings = validate_positive_servings(servings)
        today = date.today()

        with transaction(connection) as conn:
            recipe = ConsumptionRepository.get_visible_recipe(
                conn, user_id, checked_recipe_id
            )
            if recipe is None:
                raise NotFoundError("Recipe not found or not visible.")
            needs = _cooking_needs(recipe, checked_servings)
            lots = ConsumptionRepository.lock_candidate_lots(
                conn, user_id, tuple(needs), current_date=today
            )
            balances, allocations = _allocate_fifo_with_sql(
                conn, user_id, lots, needs, current_date=today
            )
            _persist_balances(conn, user_id, lots, balances)
            event_id = ConsumptionRepository.insert_event(
                conn,
                user_id,
                event_type="cooking",
                recipe_id=checked_recipe_id,
                servings_cooked=checked_servings,
            )
            ConsumptionRepository.insert_deductions(conn, event_id, allocations)
            event = ConsumptionRepository.get_owned_event(conn, user_id, event_id)
            assert event is not None
        return event

    @staticmethod
    def record_direct(
        user_id: uuid.UUID,
        ingredient_id: int,
        quantity: Decimal,
        unit_id: int,
        *,
        connection=None,
    ) -> ConsumptionEvent:
        checked_ingredient_id = validate_positive_id(
            ingredient_id, field_name="ingredient_id"
        )
        checked_unit_id = validate_positive_id(unit_id, field_name="unit_id")
        checked_quantity = validate_positive_quantity(quantity)
        today = date.today()

        with transaction(connection) as conn:
            ingredient = ConsumptionRepository.get_ingredient(
                conn, checked_ingredient_id
            )
            unit = ConsumptionRepository.get_unit(conn, checked_unit_id)
            if ingredient is None:
                raise NotFoundError("Ingredient not found.")
            if unit is None:
                raise NotFoundError("Unit not found.")
            if unit.measurement_type != ingredient.default_unit.measurement_type:
                raise ValidationError(
                    "The selected unit is incompatible with this ingredient.",
                    field_errors={"unit_id": "Select a compatible unit."},
                )
            needs = _direct_need(
                ingredient_id=ingredient.ingredient_id,
                ingredient_name=ingredient.name,
                quantity=checked_quantity,
                unit=unit,
            )
            lots = ConsumptionRepository.lock_candidate_lots(
                conn, user_id, (checked_ingredient_id,), current_date=today
            )
            balances, allocations = _allocate_fifo_with_sql(
                conn, user_id, lots, needs, current_date=today
            )
            _persist_balances(conn, user_id, lots, balances)
            event_id = ConsumptionRepository.insert_event(
                conn,
                user_id,
                event_type="direct",
                recipe_id=None,
                servings_cooked=None,
            )
            ConsumptionRepository.insert_deductions(conn, event_id, allocations)
            event = ConsumptionRepository.get_owned_event(conn, user_id, event_id)
            assert event is not None
        return event

    @staticmethod
    def correct_cooking(
        event_id: int,
        user_id: uuid.UUID,
        recipe_id: int,
        servings: int,
        *,
        connection=None,
    ) -> ConsumptionEvent:
        checked_event_id = validate_positive_id(event_id, field_name="event_id")
        checked_recipe_id = validate_positive_id(recipe_id, field_name="recipe_id")
        checked_servings = validate_positive_servings(servings)
        today = date.today()

        with transaction(connection) as conn:
            event = ConsumptionRepository.lock_owned_event(
                conn, user_id, checked_event_id
            )
            if event is None:
                raise NotFoundError("Consumption event not found.")
            if event.event_type != "cooking":
                raise ConflictError("A direct-consumption event cannot become a cooking event.")
            old_deductions = ConsumptionRepository.event_deductions(
                conn, user_id, checked_event_id
            )
            recipe = ConsumptionRepository.get_visible_recipe(
                conn, user_id, checked_recipe_id
            )
            if recipe is None:
                raise NotFoundError("Recipe not found or not visible.")
            needs = _cooking_needs(recipe, checked_servings)
            old_lot_ids = tuple(item.pantry_item_id for item in old_deductions)
            lots = ConsumptionRepository.lock_candidate_lots(
                conn,
                user_id,
                tuple(needs),
                current_date=today,
                include_lot_ids=old_lot_ids,
            )
            balances, allocations = _allocate_fifo_with_sql(
                conn,
                user_id,
                lots,
                needs,
                current_date=today,
                old_deductions=old_deductions,
                restoring_event_id=checked_event_id,
            )
            _persist_balances(conn, user_id, lots, balances)
            ConsumptionRepository.update_event_header(
                conn,
                user_id,
                checked_event_id,
                recipe_id=checked_recipe_id,
                servings_cooked=checked_servings,
            )
            ConsumptionRepository.delete_deductions(
                conn, user_id, checked_event_id
            )
            ConsumptionRepository.insert_deductions(
                conn, checked_event_id, allocations
            )
            corrected = ConsumptionRepository.get_owned_event(
                conn, user_id, checked_event_id
            )
            assert corrected is not None
        return corrected

    @staticmethod
    def correct_direct(
        event_id: int,
        user_id: uuid.UUID,
        ingredient_id: int,
        quantity: Decimal,
        unit_id: int,
        *,
        connection=None,
    ) -> ConsumptionEvent:
        checked_event_id = validate_positive_id(event_id, field_name="event_id")
        checked_ingredient_id = validate_positive_id(
            ingredient_id, field_name="ingredient_id"
        )
        checked_unit_id = validate_positive_id(unit_id, field_name="unit_id")
        checked_quantity = validate_positive_quantity(quantity)
        today = date.today()

        with transaction(connection) as conn:
            event = ConsumptionRepository.lock_owned_event(
                conn, user_id, checked_event_id
            )
            if event is None:
                raise NotFoundError("Consumption event not found.")
            if event.event_type != "direct":
                raise ConflictError("A cooking event cannot become direct consumption.")
            old_deductions = ConsumptionRepository.event_deductions(
                conn, user_id, checked_event_id
            )
            ingredient = ConsumptionRepository.get_ingredient(
                conn, checked_ingredient_id
            )
            unit = ConsumptionRepository.get_unit(conn, checked_unit_id)
            if ingredient is None:
                raise NotFoundError("Ingredient not found.")
            if unit is None:
                raise NotFoundError("Unit not found.")
            if unit.measurement_type != ingredient.default_unit.measurement_type:
                raise ValidationError(
                    "The selected unit is incompatible with this ingredient.",
                    field_errors={"unit_id": "Select a compatible unit."},
                )
            needs = _direct_need(
                ingredient_id=ingredient.ingredient_id,
                ingredient_name=ingredient.name,
                quantity=checked_quantity,
                unit=unit,
            )
            lots = ConsumptionRepository.lock_candidate_lots(
                conn,
                user_id,
                (checked_ingredient_id,),
                current_date=today,
                include_lot_ids=tuple(
                    item.pantry_item_id for item in old_deductions
                ),
            )
            balances, allocations = _allocate_fifo_with_sql(
                conn,
                user_id,
                lots,
                needs,
                current_date=today,
                old_deductions=old_deductions,
                restoring_event_id=checked_event_id,
            )
            _persist_balances(conn, user_id, lots, balances)
            ConsumptionRepository.update_event_header(
                conn,
                user_id,
                checked_event_id,
                recipe_id=None,
                servings_cooked=None,
            )
            ConsumptionRepository.delete_deductions(
                conn, user_id, checked_event_id
            )
            ConsumptionRepository.insert_deductions(
                conn, checked_event_id, allocations
            )
            corrected = ConsumptionRepository.get_owned_event(
                conn, user_id, checked_event_id
            )
            assert corrected is not None
        return corrected

    @staticmethod
    def delete_event(
        event_id: int,
        user_id: uuid.UUID,
        *,
        connection=None,
    ) -> None:
        checked_event_id = validate_positive_id(event_id, field_name="event_id")
        with transaction(connection) as conn:
            event = ConsumptionRepository.lock_owned_event(
                conn, user_id, checked_event_id
            )
            if event is None:
                raise NotFoundError("Consumption event not found.")
            deductions = ConsumptionRepository.event_deductions(
                conn, user_id, checked_event_id
            )
            lots = ConsumptionRepository.lock_candidate_lots(
                conn,
                user_id,
                (),
                current_date=date.today(),
                include_lot_ids=tuple(item.pantry_item_id for item in deductions),
            )
            restored = _restored_remaining(lots, deductions)
            _persist_balances(conn, user_id, lots, restored)
            ConsumptionRepository.delete_event(conn, user_id, checked_event_id)

    @staticmethod
    def get_owned_event(
        user_id: uuid.UUID,
        event_id: int,
        *,
        connection=None,
    ) -> ConsumptionEvent:
        checked_event_id = validate_positive_id(event_id, field_name="event_id")
        conn = connection or get_db()
        event = ConsumptionRepository.get_owned_event(conn, user_id, checked_event_id)
        if event is None:
            raise NotFoundError("Consumption event not found.")
        return event

    @staticmethod
    def form_choices(user_id: uuid.UUID, *, connection=None) -> dict[str, list[dict]]:
        conn = connection or get_db()
        return ConsumptionRepository.form_choices(conn, user_id)

    @staticmethod
    def history_for_user(
        user_id: uuid.UUID,
        *,
        start_at: datetime | None = None,
        end_at: datetime | None = None,
        event_type: str | None = None,
        recipe_id: int | None = None,
        limit: int = 25,
        offset: int = 0,
        connection=None,
    ) -> ConsumptionHistoryPage:
        checked = validate_history_filters(
            start_at=start_at,
            end_at=end_at,
            event_type=event_type,
            recipe_id=recipe_id,
            limit=limit,
            offset=offset,
        )
        conn = connection or get_db()
        return ConsumptionRepository.history_for_user(
            conn,
            user_id,
            start_at=checked[0],
            end_at=checked[1],
            event_type=checked[2],
            recipe_id=checked[3],
            limit=checked[4],
            offset=checked[5],
        )

    @staticmethod
    def monthly_report(
        user_id: uuid.UUID,
        year: int,
        month: int,
        *,
        connection=None,
    ) -> MonthlyConsumptionReport:
        start_at, end_at = month_bounds(year, month)
        conn = connection or get_db()
        return MonthlyConsumptionReport(
            year=year,
            month=month,
            range_start=start_at,
            range_end=end_at,
            event_counts=ConsumptionRepository.monthly_event_counts(
                conn, user_id, start_at, end_at
            ),
            ingredient_totals=ConsumptionRepository.monthly_ingredient_totals(
                conn, user_id, start_at, end_at
            ),
            most_cooked_recipes=ConsumptionRepository.monthly_recipe_frequencies(
                conn, user_id, start_at, end_at
            ),
        )
