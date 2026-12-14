"""Domain records and validation for consumption and reporting (FR-15--18)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import uuid

from smart_pantry.core.errors import ValidationError


QUANTITY_SCALE = Decimal("0.000001")
MAX_QUANTITY = Decimal("99999999.999999")
VALID_EVENT_TYPES = ("cooking", "direct")
MAX_HISTORY_PAGE_SIZE = 100


@dataclass(frozen=True)
class UnitInfo:
    unit_id: int
    symbol: str
    measurement_type: str
    base_multiplier: Decimal


@dataclass(frozen=True)
class IngredientInfo:
    ingredient_id: int
    name: str
    default_unit: UnitInfo


@dataclass(frozen=True)
class RecipeRequirement:
    ingredient_id: int
    ingredient_name: str
    unit: UnitInfo
    default_unit: UnitInfo
    required_quantity: Decimal


@dataclass(frozen=True)
class RecipeForConsumption:
    recipe_id: int
    title: str
    base_servings: int
    requirements: tuple[RecipeRequirement, ...]


@dataclass(frozen=True)
class PantryLotForConsumption:
    pantry_item_id: int
    ingredient_id: int
    ingredient_name: str
    unit: UnitInfo
    initial_quantity: Decimal
    remaining_quantity: Decimal
    expiration_date: date | None
    created_at: datetime


@dataclass(frozen=True)
class ConsumptionDeduction:
    pantry_item_id: int
    ingredient_id: int
    ingredient_name: str
    unit_id: int
    unit_symbol: str
    quantity_deducted: Decimal


@dataclass(frozen=True)
class ConsumptionEvent:
    event_id: int
    user_id: uuid.UUID
    recipe_id: int | None
    recipe_title: str | None
    event_type: str
    servings_cooked: int | None
    consumed_at: datetime
    deductions: tuple[ConsumptionDeduction, ...] = ()
    corrected_at: datetime | None = None
    corrected_by: uuid.UUID | None = None


@dataclass(frozen=True)
class ConsumptionHistoryPage:
    events: tuple[ConsumptionEvent, ...]
    total: int
    limit: int
    offset: int


@dataclass(frozen=True)
class IngredientConsumptionTotal:
    ingredient_id: int
    ingredient_name: str
    unit_id: int
    unit_symbol: str
    quantity: Decimal


@dataclass(frozen=True)
class RecipeCookFrequency:
    recipe_id: int
    recipe_title: str
    cook_count: int


@dataclass(frozen=True)
class ConsumptionEventCounts:
    total: int
    cooking: int
    direct: int


@dataclass(frozen=True)
class MonthlyConsumptionReport:
    year: int
    month: int
    range_start: datetime
    range_end: datetime
    event_counts: ConsumptionEventCounts
    ingredient_totals: tuple[IngredientConsumptionTotal, ...]
    most_cooked_recipes: tuple[RecipeCookFrequency, ...]


def validate_positive_quantity(value: object, *, field_name: str = "quantity") -> Decimal:
    """Return a six-decimal positive quantity without accepting binary floats."""
    if isinstance(value, bool) or isinstance(value, float):
        raise ValidationError(
            "Invalid quantity.",
            field_errors={field_name: "Enter a positive decimal quantity."},
        )
    try:
        quantity = value if isinstance(value, Decimal) else Decimal(str(value).strip())
    except (InvalidOperation, ValueError, AttributeError):
        raise ValidationError(
            "Invalid quantity.",
            field_errors={field_name: "Enter a positive decimal quantity."},
        ) from None

    if not quantity.is_finite():
        raise ValidationError(
            "Invalid quantity.",
            field_errors={field_name: "Quantity must be a finite decimal value."},
        )
    quantity = quantity.quantize(QUANTITY_SCALE, rounding=ROUND_HALF_UP)
    if quantity <= 0:
        raise ValidationError(
            "Invalid quantity.",
            field_errors={field_name: "Quantity must be greater than zero."},
        )
    if quantity > MAX_QUANTITY:
        raise ValidationError(
            "Invalid quantity.",
            field_errors={field_name: "Quantity is too large."},
        )
    return quantity


def validate_positive_id(value: object, *, field_name: str) -> int:
    if isinstance(value, bool) or isinstance(value, (float, Decimal)):
        parsed = 0
    else:
        try:
            parsed = int(value)
        except (TypeError, ValueError):
            parsed = 0
    if parsed <= 0:
        raise ValidationError(
            "Invalid identifier.",
            field_errors={field_name: "Select a valid record."},
        )
    return parsed


def validate_positive_servings(value: object) -> int:
    servings = validate_positive_id(value, field_name="servings")
    if servings > 65535:
        raise ValidationError(
            "Invalid serving count.",
            field_errors={"servings": "Serving count must be 65,535 or fewer."},
        )
    return servings


def validate_event_type(value: str | None, *, allow_none: bool = False) -> str | None:
    if value is None and allow_none:
        return None
    if value not in VALID_EVENT_TYPES:
        raise ValidationError(
            "Invalid event type.",
            field_errors={"event_type": "Event type must be cooking or direct."},
        )
    return value


def validate_history_filters(
    *,
    start_at: datetime | None,
    end_at: datetime | None,
    event_type: str | None,
    recipe_id: int | None,
    limit: int,
    offset: int,
) -> tuple[datetime | None, datetime | None, str | None, int | None, int, int]:
    if start_at is not None and not isinstance(start_at, datetime):
        raise ValidationError("History start must be a date and time.")
    if end_at is not None and not isinstance(end_at, datetime):
        raise ValidationError("History end must be a date and time.")
    if start_at is not None and end_at is not None and start_at >= end_at:
        raise ValidationError("History end must be later than its start.")

    checked_type = validate_event_type(event_type, allow_none=True)
    checked_recipe = (
        validate_positive_id(recipe_id, field_name="recipe_id")
        if recipe_id is not None
        else None
    )
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= MAX_HISTORY_PAGE_SIZE:
        raise ValidationError(
            "Invalid page size.",
            field_errors={"limit": f"Page size must be between 1 and {MAX_HISTORY_PAGE_SIZE}."},
        )
    if isinstance(offset, bool) or not isinstance(offset, int) or offset < 0:
        raise ValidationError(
            "Invalid page offset.",
            field_errors={"offset": "Page offset must be zero or greater."},
        )
    return start_at, end_at, checked_type, checked_recipe, limit, offset


def month_bounds(year: int, month: int) -> tuple[datetime, datetime]:
    if isinstance(year, bool) or not isinstance(year, int) or not 1000 <= year <= 9998:
        raise ValidationError(
            "Invalid report year.",
            field_errors={"year": "Year must be between 1000 and 9998."},
        )
    if isinstance(month, bool) or not isinstance(month, int) or not 1 <= month <= 12:
        raise ValidationError(
            "Invalid report month.",
            field_errors={"month": "Month must be between 1 and 12."},
        )
    start = datetime(year, month, 1)
    end = datetime(year + 1, 1, 1) if month == 12 else datetime(year, month + 1, 1)
    return start, end
