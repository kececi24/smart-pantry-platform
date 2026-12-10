"""Domain records and input validators for shopping and purchases (FR-11--14)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal, ROUND_UP

from smart_pantry.core.errors import ValidationError
from smart_pantry.models.pantry import QUANTITY_QUANTUM


MAX_ID = 4294967295
VALID_LIST_STATUSES = ("open", "archived")


@dataclass(frozen=True)
class ShoppingList:
    list_id: int
    title: str
    status: str
    created_at: datetime
    updated_at: datetime | None = None
    item_count: int = 0
    purchased_count: int = 0
    confirmed_count: int = 0


@dataclass(frozen=True)
class ShoppingListItem:
    list_id: int
    ingredient_id: int
    ingredient_name: str
    unit_id: int
    unit_symbol: str
    base_multiplier: Decimal
    quantity: Decimal
    is_purchased: bool
    purchased_pantry_item_id: int | None
    # Migration 003: the recipe whose shortage created or topped up this line.
    source_recipe_id: int | None = None
    source_recipe_title: str | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None

    @property
    def state(self) -> str:
        if self.purchased_pantry_item_id is not None:
            return "confirmed"
        return "purchased" if self.is_purchased else "pending"


@dataclass(frozen=True)
class RecipeNeed:
    """One recipe line. Amounts are in the ingredient's default unit."""

    ingredient_id: int
    ingredient_name: str
    unit_id: int
    unit_symbol: str
    base_multiplier: Decimal
    required: Decimal
    available: Decimal
    missing: Decimal


@dataclass(frozen=True)
class PurchaseResult:
    pantry_item_id: int
    created: bool


def _invalid(field: str, message: str) -> ValidationError:
    return ValidationError(message, field_errors={field: message})


def validate_id(value, field: str) -> int:
    try:
        parsed = int(str(value).strip())
    except (TypeError, ValueError):
        raise _invalid(field, "Choose a valid option.") from None
    if not 1 <= parsed <= MAX_ID:
        raise _invalid(field, "Choose a valid option.")
    return parsed


def _validate_text(value, field: str, label: str, limit: int) -> str:
    if not isinstance(value, str) or not value.strip():
        raise _invalid(field, f"{label} is required.")
    cleaned = value.strip()
    if len(cleaned) > limit:
        raise _invalid(field, f"{label} must be {limit} characters or fewer.")
    return cleaned


def validate_title(value) -> str:
    return _validate_text(value, "title", "List title", 120)


def validate_status(value) -> str:
    if value not in VALID_LIST_STATUSES:
        raise _invalid("status", "Status must be open or archived.")
    return value


def validate_servings(value) -> int:
    try:
        parsed = int(str(value).strip())
    except (TypeError, ValueError):
        raise _invalid("servings", "Servings must be a whole number.") from None
    if not 1 <= parsed <= 65535:
        raise _invalid("servings", "Servings must be between 1 and 65535.")
    return parsed


def validate_purchased_flag(value) -> bool:
    if value in (True, 1, "1", "true"):
        return True
    if value in (False, 0, "0", "false"):
        return False
    raise _invalid("is_purchased", "Purchase flag must be 0 or 1.")


def convert_up(quantity: Decimal, from_multiplier: Decimal, to_multiplier: Decimal) -> Decimal:
    """Convert units, rounding up so that the shopper never buys too little."""
    return (quantity * from_multiplier / to_multiplier).quantize(
        QUANTITY_QUANTUM, rounding=ROUND_UP
    )
