"""Domain records, Decimal unit conversion, and validation for catalog and pantry.

Covers the domain layer of WBS-2.2 (unit dimensions & multipliers), WBS-4.1
(canonical ingredients & units), and WBS-4.2 (pantry-lot CRUD).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Mapping
import uuid

from smart_pantry.core.errors import ValidationError


ALLOWED_MEASUREMENT_TYPES: tuple[str, ...] = ("mass", "volume", "count")
QUANTITY_QUANTUM = Decimal("0.000001")
MAX_QUANTITY = Decimal("99999999.999999")
MAX_MULTIPLIER = Decimal("999999.999999")
DEFAULT_EXPIRY_ALERT_DAYS = 7

UNIT_SYMBOL_MAX_LEN = 12
UNIT_FULL_NAME_MAX_LEN = 60
INGREDIENT_NAME_MAX_LEN = 120
INGREDIENT_CATEGORY_MAX_LEN = 60
STORAGE_LOCATION_MAX_LEN = 60

LOT_STATUSES: tuple[str, ...] = ("available", "expiring", "expired", "depleted")


def _clean_text(value: object, *, field_name: str, label: str, max_length: int) -> str:
    if value is None:
        raise ValidationError(
            f"{label} is required.",
            field_errors={field_name: f"{label} is required."},
        )
    text = str(value).strip()
    if not text:
        raise ValidationError(
            f"{label} must not be blank.",
            field_errors={field_name: f"{label} must not be blank."},
        )
    if len(text) > max_length:
        raise ValidationError(
            f"{label} must be at most {max_length} characters.",
            field_errors={field_name: f"{label} must be at most {max_length} characters."},
        )
    return text


def parse_positive_int(value: object, *, field_name: str, label: str) -> int:
    if value is None or isinstance(value, bool):
        raise ValidationError(
            f"{label} is required.",
            field_errors={field_name: f"Choose a valid {label.lower()}."},
        )
    raw = str(value).strip()
    if not raw:
        raise ValidationError(
            f"{label} is required.",
            field_errors={field_name: f"Choose a valid {label.lower()}."},
        )
    try:
        parsed = int(raw)
    except ValueError as exc:
        raise ValidationError(
            f"{label} must be a positive integer.",
            field_errors={field_name: f"Choose a valid {label.lower()}."},
        ) from exc
    if parsed <= 0:
        raise ValidationError(
            f"{label} must be a positive integer.",
            field_errors={field_name: f"Choose a valid {label.lower()}."},
        )
    return parsed


def parse_decimal(
    value: object,
    *,
    field_name: str,
    label: str,
    allow_zero: bool = False,
    max_value: Decimal = MAX_QUANTITY,
) -> Decimal:
    """Parse a user-supplied decimal without binary float drift."""
    if value is None or isinstance(value, (bool, float)):
        raise ValidationError(
            f"{label} must be a valid decimal number.",
            field_errors={field_name: f"Enter a valid decimal number for {label.lower()}."},
        )
    if isinstance(value, Decimal):
        parsed = value
    else:
        raw = str(value).strip()
        if not raw:
            raise ValidationError(
                f"{label} is required.",
                field_errors={field_name: f"{label} is required."},
            )
        try:
            parsed = Decimal(raw)
        except InvalidOperation as exc:
            raise ValidationError(
                f"{label} must be a valid decimal number.",
                field_errors={field_name: f"Enter a valid decimal number for {label.lower()}."},
            ) from exc

    if not parsed.is_finite():
        raise ValidationError(
            f"{label} must be a finite number.",
            field_errors={field_name: f"Enter a finite number for {label.lower()}."},
        )

    if allow_zero:
        if parsed < Decimal("0"):
            raise ValidationError(
                f"{label} cannot be negative.",
                field_errors={field_name: f"{label} must be zero or greater."},
            )
    else:
        if parsed <= Decimal("0"):
            raise ValidationError(
                f"{label} must be greater than zero.",
                field_errors={field_name: f"{label} must be greater than zero."},
            )

    exponent = parsed.as_tuple().exponent
    if isinstance(exponent, int) and exponent < -6:
        raise ValidationError(
            f"{label} may have at most 6 decimal places.",
            field_errors={field_name: f"{label} may have at most 6 decimal places."},
        )

    quantized = parsed.quantize(QUANTITY_QUANTUM, rounding=ROUND_HALF_UP)
    if quantized > max_value:
        raise ValidationError(
            f"{label} exceeds the maximum supported value.",
            field_errors={field_name: f"{label} exceeds the maximum supported value."},
        )
    return quantized


def parse_optional_date(value: object, *, field_name: str = "expiration_date") -> date | None:
    """Parse an optional ISO YYYY-MM-DD date string or date object."""
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    raw = str(value).strip()
    if not raw:
        return None
    if len(raw) != 10 or raw[4] != "-" or raw[7] != "-":
        raise ValidationError(
            "Expiration date must use YYYY-MM-DD format.",
            field_errors={field_name: "Enter a valid date in YYYY-MM-DD format."},
        )
    try:
        return date.fromisoformat(raw)
    except ValueError as exc:
        raise ValidationError(
            "Expiration date is not a valid calendar date.",
            field_errors={field_name: "Enter a valid calendar date in YYYY-MM-DD format."},
        ) from exc


def format_quantity(value: Decimal) -> str:
    """Format a Decimal quantity cleanly without trailing fractional zeroes."""
    normalized = value.quantize(QUANTITY_QUANTUM, rounding=ROUND_HALF_UP)
    text = format(normalized, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text or "0"


@dataclass(frozen=True)
class Unit:
    unit_id: int
    symbol: str
    full_name: str
    measurement_type: str
    base_multiplier: Decimal

    def __post_init__(self) -> None:
        if self.measurement_type not in ALLOWED_MEASUREMENT_TYPES:
            raise ValueError(f"Unsupported measurement type: {self.measurement_type}")
        if self.base_multiplier <= Decimal("0"):
            raise ValueError("base_multiplier must be positive.")

    def to_dict(self) -> dict[str, object]:
        return {
            "unit_id": self.unit_id,
            "symbol": self.symbol,
            "full_name": self.full_name,
            "measurement_type": self.measurement_type,
            "base_multiplier": format_quantity(self.base_multiplier),
        }


@dataclass(frozen=True)
class Ingredient:
    ingredient_id: int
    name: str
    category: str
    default_unit_id: int
    created_by: uuid.UUID | None = None
    default_unit_symbol: str = ""
    default_unit_name: str = ""
    measurement_type: str = ""
    base_multiplier: Decimal | None = None

    def to_dict(self) -> dict[str, object]:
        return {
            "ingredient_id": self.ingredient_id,
            "name": self.name,
            "category": self.category,
            "default_unit_id": self.default_unit_id,
            "default_unit_symbol": self.default_unit_symbol,
            "default_unit_name": self.default_unit_name,
            "measurement_type": self.measurement_type,
            "created_by": str(self.created_by) if self.created_by else None,
        }


@dataclass(frozen=True)
class PantryLot:
    pantry_item_id: int
    user_id: uuid.UUID
    ingredient_id: int
    unit_id: int
    initial_quantity: Decimal
    remaining_quantity: Decimal
    storage_location: str
    expiration_date: date | None
    created_at: datetime | None = None
    updated_at: datetime | None = None
    ingredient_name: str = ""
    ingredient_category: str = ""
    unit_symbol: str = ""
    unit_full_name: str = ""
    measurement_type: str = ""
    base_multiplier: Decimal | None = None
    default_unit_id: int | None = None
    default_unit_symbol: str = ""
    status: str = "available"
    consumption_ref_count: int = 0
    purchase_ref_count: int = 0

    @property
    def is_referenced(self) -> bool:
        return self.consumption_ref_count > 0 or self.purchase_ref_count > 0

    @property
    def can_delete(self) -> bool:
        return self.remaining_quantity == Decimal("0") and not self.is_referenced

    def to_dict(self) -> dict[str, object]:
        return {
            "pantry_item_id": self.pantry_item_id,
            "ingredient_id": self.ingredient_id,
            "ingredient_name": self.ingredient_name,
            "ingredient_category": self.ingredient_category,
            "unit_id": self.unit_id,
            "unit_symbol": self.unit_symbol,
            "measurement_type": self.measurement_type,
            "initial_quantity": format_quantity(self.initial_quantity),
            "remaining_quantity": format_quantity(self.remaining_quantity),
            "storage_location": self.storage_location,
            "expiration_date": (
                self.expiration_date.isoformat() if self.expiration_date else None
            ),
            "status": self.status,
            "is_referenced": self.is_referenced,
            "can_delete": self.can_delete,
        }


@dataclass(frozen=True)
class UnitCommand:
    symbol: str
    full_name: str
    measurement_type: str
    base_multiplier: Decimal

    @classmethod
    def from_mapping(cls, data: Mapping[str, object]) -> "UnitCommand":
        field_errors: dict[str, str] = {}
        symbol = ""
        full_name = ""
        measurement_type = ""
        base_multiplier = Decimal("0")

        try:
            symbol = _clean_text(
                data.get("symbol"),
                field_name="symbol",
                label="Unit symbol",
                max_length=UNIT_SYMBOL_MAX_LEN,
            )
        except ValidationError as exc:
            field_errors.update(exc.field_errors)

        try:
            full_name = _clean_text(
                data.get("full_name"),
                field_name="full_name",
                label="Unit full name",
                max_length=UNIT_FULL_NAME_MAX_LEN,
            )
        except ValidationError as exc:
            field_errors.update(exc.field_errors)

        raw_type = str(data.get("measurement_type") or "").strip().lower()
        if raw_type not in ALLOWED_MEASUREMENT_TYPES:
            field_errors["measurement_type"] = (
                "Measurement type must be one of: mass, volume, count."
            )
        else:
            measurement_type = raw_type

        try:
            base_multiplier = parse_decimal(
                data.get("base_multiplier"),
                field_name="base_multiplier",
                label="Base multiplier",
                allow_zero=False,
                max_value=MAX_MULTIPLIER,
            )
        except ValidationError as exc:
            field_errors.update(exc.field_errors)

        if field_errors:
            raise ValidationError(
                "Please correct the highlighted unit fields.",
                field_errors=field_errors,
            )

        return cls(
            symbol=symbol,
            full_name=full_name,
            measurement_type=measurement_type,
            base_multiplier=base_multiplier,
        )


@dataclass(frozen=True)
class IngredientCommand:
    name: str
    category: str
    default_unit_id: int

    @classmethod
    def from_mapping(cls, data: Mapping[str, object]) -> "IngredientCommand":
        field_errors: dict[str, str] = {}
        name = ""
        category = ""
        default_unit_id = 0

        try:
            name = _clean_text(
                data.get("name"),
                field_name="name",
                label="Ingredient name",
                max_length=INGREDIENT_NAME_MAX_LEN,
            )
        except ValidationError as exc:
            field_errors.update(exc.field_errors)

        try:
            category = _clean_text(
                data.get("category"),
                field_name="category",
                label="Category",
                max_length=INGREDIENT_CATEGORY_MAX_LEN,
            )
        except ValidationError as exc:
            field_errors.update(exc.field_errors)

        try:
            default_unit_id = parse_positive_int(
                data.get("default_unit_id"),
                field_name="default_unit_id",
                label="Default unit",
            )
        except ValidationError as exc:
            field_errors.update(exc.field_errors)

        if field_errors:
            raise ValidationError(
                "Please correct the highlighted ingredient fields.",
                field_errors=field_errors,
            )

        return cls(
            name=name,
            category=category,
            default_unit_id=default_unit_id,
        )


@dataclass(frozen=True)
class PantryLotCommand:
    ingredient_id: int
    unit_id: int
    initial_quantity: Decimal
    remaining_quantity: Decimal
    storage_location: str
    expiration_date: date | None

    @classmethod
    def from_mapping(
        cls,
        data: Mapping[str, object],
        *,
        default_remaining_to_initial: bool = True,
    ) -> "PantryLotCommand":
        field_errors: dict[str, str] = {}
        ingredient_id = 0
        unit_id = 0
        initial_quantity = Decimal("0")
        remaining_quantity = Decimal("0")
        storage_location = ""
        expiration_date: date | None = None

        try:
            ingredient_id = parse_positive_int(
                data.get("ingredient_id"),
                field_name="ingredient_id",
                label="Ingredient",
            )
        except ValidationError as exc:
            field_errors.update(exc.field_errors)

        try:
            unit_id = parse_positive_int(
                data.get("unit_id"),
                field_name="unit_id",
                label="Unit",
            )
        except ValidationError as exc:
            field_errors.update(exc.field_errors)

        try:
            initial_quantity = parse_decimal(
                data.get("initial_quantity"),
                field_name="initial_quantity",
                label="Initial quantity",
                allow_zero=False,
            )
        except ValidationError as exc:
            field_errors.update(exc.field_errors)

        raw_remaining = data.get("remaining_quantity")
        remaining_blank = raw_remaining is None or (
            isinstance(raw_remaining, str) and not raw_remaining.strip()
        )
        if remaining_blank and default_remaining_to_initial:
            remaining_quantity = initial_quantity
        else:
            try:
                remaining_quantity = parse_decimal(
                    raw_remaining,
                    field_name="remaining_quantity",
                    label="Remaining quantity",
                    allow_zero=True,
                )
            except ValidationError as exc:
                field_errors.update(exc.field_errors)

        if (
            "initial_quantity" not in field_errors
            and "remaining_quantity" not in field_errors
            and remaining_quantity > initial_quantity
        ):
            field_errors["remaining_quantity"] = (
                "Remaining quantity cannot exceed the initial quantity."
            )

        try:
            storage_location = _clean_text(
                data.get("storage_location"),
                field_name="storage_location",
                label="Storage location",
                max_length=STORAGE_LOCATION_MAX_LEN,
            )
        except ValidationError as exc:
            field_errors.update(exc.field_errors)

        try:
            expiration_date = parse_optional_date(
                data.get("expiration_date"),
                field_name="expiration_date",
            )
        except ValidationError as exc:
            field_errors.update(exc.field_errors)

        if field_errors:
            raise ValidationError(
                "Please correct the highlighted pantry lot fields.",
                field_errors=field_errors,
            )

        return cls(
            ingredient_id=ingredient_id,
            unit_id=unit_id,
            initial_quantity=initial_quantity,
            remaining_quantity=remaining_quantity,
            storage_location=storage_location,
            expiration_date=expiration_date,
        )


def are_units_compatible(unit_a: Unit, unit_b: Unit) -> bool:
    """Return True when two units share the same measurement dimension."""
    return unit_a.measurement_type == unit_b.measurement_type


def to_base_quantity(quantity: Decimal, unit: Unit) -> Decimal:
    """Convert a Decimal quantity to its dimension's exact base unit."""
    if not isinstance(quantity, Decimal):
        raise TypeError("Quantity must be a Decimal.")
    return quantity * unit.base_multiplier


def convert_quantity(
    quantity: Decimal,
    source_unit: Unit,
    target_unit: Unit,
    *,
    round_result: bool = True,
) -> Decimal:
    """Convert a Decimal quantity between compatible units via the base unit.

    Rejects incompatible measurement dimensions (e.g. mass vs volume).
    """
    if not isinstance(quantity, Decimal):
        raise TypeError("Quantity must be a Decimal.")
    if not are_units_compatible(source_unit, target_unit):
        raise ValidationError(
            f"Cannot convert from {source_unit.symbol} ({source_unit.measurement_type}) "
            f"to {target_unit.symbol} ({target_unit.measurement_type}).",
            field_errors={
                "unit_id": (
                    f"Unit '{source_unit.symbol}' ({source_unit.measurement_type}) is not "
                    f"compatible with '{target_unit.symbol}' ({target_unit.measurement_type})."
                )
            },
        )
    if source_unit.unit_id == target_unit.unit_id:
        result = quantity
    else:
        base_amount = to_base_quantity(quantity, source_unit)
        result = base_amount / target_unit.base_multiplier

    if round_result:
        return result.quantize(QUANTITY_QUANTUM, rounding=ROUND_HALF_UP)
    return result


def classify_lot_status(
    remaining_quantity: Decimal,
    expiration_date: date | None,
    *,
    reference_date: date | None = None,
    expiry_alert_days: int = DEFAULT_EXPIRY_ALERT_DAYS,
) -> str:
    """Classify a pantry lot as depleted, expired, expiring, or available.

    Unknown expiration dates contribute usable stock when remaining_quantity > 0
    and never generate an expiration alert.
    """
    if remaining_quantity <= Decimal("0"):
        return "depleted"
    if expiration_date is None:
        return "available"
    today = reference_date or date.today()
    if expiration_date < today:
        return "expired"
    alert_cutoff = today + timedelta(days=max(0, int(expiry_alert_days)))
    if expiration_date <= alert_cutoff:
        return "expiring"
    return "available"
