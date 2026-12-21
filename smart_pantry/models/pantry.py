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
ALLOWED_STORAGE_LOCATION_TYPES: tuple[str, ...] = ("pantry", "fridge", "freezer", "counter")
ALLOWED_ACQUISITION_TYPES: tuple[str, ...] = ("purchased", "leftover", "gift", "homemade", "split")
ALLOWED_CONDITION_STATES: tuple[str, ...] = ("unopened", "opened", "frozen", "cooked")
ALLOWED_ALLERGEN_RELATIONS: tuple[str, ...] = ("contains", "may_contain")
QUANTITY_QUANTUM = Decimal("0.000001")
MAX_QUANTITY = Decimal("99999999.999999")
MAX_DECIMAL_10_2 = Decimal("99999999.99")
MAX_MULTIPLIER = Decimal("999999.999999")
DEFAULT_EXPIRY_ALERT_DAYS = 7

UNIT_SYMBOL_MAX_LEN = 12
UNIT_FULL_NAME_MAX_LEN = 60
INGREDIENT_NAME_MAX_LEN = 120
INGREDIENT_CATEGORY_MAX_LEN = 60
STORAGE_LOCATION_MAX_LEN = 60
BRAND_MAX_LEN = 120
CODE_MAX_LEN = 64
NOTES_MAX_LEN = 2000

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


def _clean_optional_text(
    value: object,
    *,
    field_name: str,
    label: str,
    max_length: int,
) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    if len(text) > max_length:
        raise ValidationError(
            f"{label} must be at most {max_length} characters.",
            field_errors={field_name: f"{label} must be at most {max_length} characters."},
        )
    return text


def _parse_optional_positive_int(
    value: object,
    *,
    field_name: str,
    label: str,
    max_value: int | None = None,
) -> int | None:
    if value is None or isinstance(value, bool):
        if isinstance(value, bool):
            raise ValidationError(
                f"{label} must be a positive integer.",
                field_errors={field_name: f"Enter a positive whole number for {label.lower()}."},
            )
        return None
    raw = str(value).strip()
    if not raw:
        return None
    parsed = parse_positive_int(raw, field_name=field_name, label=label)
    if max_value is not None and parsed > max_value:
        raise ValidationError(
            f"{label} must be at most {max_value}.",
            field_errors={field_name: f"{label} must be at most {max_value}."},
        )
    return parsed


def _parse_optional_nonneg_decimal(
    value: object,
    *,
    field_name: str,
    label: str,
    max_value: Decimal = MAX_DECIMAL_10_2,
) -> Decimal | None:
    if value is None:
        return None
    if isinstance(value, str) and not value.strip():
        return None
    return parse_decimal(
        value,
        field_name=field_name,
        label=label,
        allow_zero=True,
        max_value=max_value,
    )


def _parse_optional_enum(
    value: object,
    *,
    field_name: str,
    label: str,
    allowed: tuple[str, ...],
    default: str | None = None,
) -> str | None:
    if value is None:
        return default
    raw = str(value).strip().lower()
    if not raw:
        return default
    if raw not in allowed:
        raise ValidationError(
            f"Unsupported {label.lower()}.",
            field_errors={field_name: f"Choose a valid {label.lower()}."},
        )
    return raw


def _parse_bool_flag(value: object) -> bool:
    if isinstance(value, bool):
        return value
    if value is None:
        return False
    return str(value).strip().lower() in {"1", "true", "yes", "on"}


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
class Allergen:
    allergen_id: int
    name: str
    slug: str

    def to_dict(self) -> dict[str, object]:
        return {
            "allergen_id": self.allergen_id,
            "name": self.name,
            "slug": self.slug,
        }


@dataclass(frozen=True)
class IngredientAllergen:
    allergen_id: int
    name: str
    slug: str
    relation_type: str = "contains"

    def to_dict(self) -> dict[str, object]:
        return {
            "allergen_id": self.allergen_id,
            "name": self.name,
            "slug": self.slug,
            "relation_type": self.relation_type,
        }


@dataclass(frozen=True)
class IngredientDietaryTag:
    tag_id: int
    name: str
    slug: str = ""

    def to_dict(self) -> dict[str, object]:
        return {
            "tag_id": self.tag_id,
            "name": self.name,
            "slug": self.slug,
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
    description: str | None = None
    barcode: str | None = None
    brand: str | None = None
    default_storage_type: str | None = None
    default_shelf_life_days: int | None = None
    is_perishable: bool = False
    is_verified: bool = False
    verified_by: uuid.UUID | None = None
    verified_at: datetime | None = None
    status: str = "active"
    calories_kcal: Decimal | None = None
    protein_g: Decimal | None = None
    carbohydrate_g: Decimal | None = None
    fat_g: Decimal | None = None
    nutrition_basis_quantity: Decimal | None = None
    allergens: tuple[IngredientAllergen, ...] = ()
    dietary_tags: tuple[IngredientDietaryTag, ...] = ()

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
            "description": self.description,
            "barcode": self.barcode,
            "brand": self.brand,
            "default_storage_type": self.default_storage_type,
            "default_shelf_life_days": self.default_shelf_life_days,
            "is_perishable": self.is_perishable,
            "is_verified": self.is_verified,
            "verified_by": str(self.verified_by) if self.verified_by else None,
            "verified_at": self.verified_at.isoformat() if self.verified_at else None,
            "status": self.status,
            "calories_kcal": format_quantity(self.calories_kcal) if self.calories_kcal is not None else None,
            "protein_g": format_quantity(self.protein_g) if self.protein_g is not None else None,
            "carbohydrate_g": (
                format_quantity(self.carbohydrate_g) if self.carbohydrate_g is not None else None
            ),
            "fat_g": format_quantity(self.fat_g) if self.fat_g is not None else None,
            "nutrition_basis_quantity": (
                format_quantity(self.nutrition_basis_quantity)
                if self.nutrition_basis_quantity is not None
                else None
            ),
            "allergens": [item.to_dict() for item in self.allergens],
            "dietary_tags": [item.to_dict() for item in self.dietary_tags],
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
    parent_pantry_item_id: int | None = None
    source_recipe_id: int | None = None
    lot_code: str | None = None
    barcode: str | None = None
    brand: str | None = None
    fill_ratio: Decimal | None = None
    storage_location_type: str | None = None
    purchase_date: date | None = None
    acquisition_type: str = "purchased"
    condition_state: str = "unopened"
    unit_cost: Decimal | None = None
    currency: str | None = None
    purchased_from: str | None = None
    notes: str | None = None

    @property
    def is_referenced(self) -> bool:
        return self.consumption_ref_count > 0 or self.purchase_ref_count > 0

    @property
    def can_delete(self) -> bool:
        return self.remaining_quantity == Decimal("0") and not self.is_referenced

    @property
    def effective_fill_ratio(self) -> Decimal:
        if self.fill_ratio is not None:
            return self.fill_ratio
        if self.initial_quantity > Decimal("0"):
            return (self.remaining_quantity / self.initial_quantity).quantize(
                QUANTITY_QUANTUM, rounding=ROUND_HALF_UP
            )
        return Decimal("0")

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
            "fill_ratio": format_quantity(self.effective_fill_ratio),
            "storage_location": self.storage_location,
            "storage_location_type": self.storage_location_type,
            "expiration_date": (
                self.expiration_date.isoformat() if self.expiration_date else None
            ),
            "purchase_date": (
                self.purchase_date.isoformat() if self.purchase_date else None
            ),
            "parent_pantry_item_id": self.parent_pantry_item_id,
            "source_recipe_id": self.source_recipe_id,
            "lot_code": self.lot_code,
            "barcode": self.barcode,
            "brand": self.brand,
            "acquisition_type": self.acquisition_type,
            "condition_state": self.condition_state,
            "unit_cost": format_quantity(self.unit_cost) if self.unit_cost is not None else None,
            "currency": self.currency,
            "purchased_from": self.purchased_from,
            "notes": self.notes,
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
    description: str | None = None
    barcode: str | None = None
    brand: str | None = None
    default_storage_type: str | None = None
    default_shelf_life_days: int | None = None
    is_perishable: bool = False
    calories_kcal: Decimal | None = None
    protein_g: Decimal | None = None
    carbohydrate_g: Decimal | None = None
    fat_g: Decimal | None = None
    nutrition_basis_quantity: Decimal | None = None

    @classmethod
    def from_mapping(cls, data: Mapping[str, object]) -> "IngredientCommand":
        field_errors: dict[str, str] = {}
        name = ""
        category = ""
        default_unit_id = 0
        description: str | None = None
        barcode: str | None = None
        brand: str | None = None
        default_storage_type: str | None = None
        default_shelf_life_days: int | None = None
        is_perishable = _parse_bool_flag(data.get("is_perishable"))
        calories_kcal: Decimal | None = None
        protein_g: Decimal | None = None
        carbohydrate_g: Decimal | None = None
        fat_g: Decimal | None = None
        nutrition_basis_quantity: Decimal | None = None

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

        for attr, field_name, label, max_len in (
            ("description", "description", "Description", NOTES_MAX_LEN),
            ("barcode", "barcode", "Barcode", CODE_MAX_LEN),
            ("brand", "brand", "Brand", BRAND_MAX_LEN),
        ):
            try:
                val = _clean_optional_text(
                    data.get(field_name),
                    field_name=field_name,
                    label=label,
                    max_length=max_len,
                )
                if attr == "description":
                    description = val
                elif attr == "barcode":
                    barcode = val
                else:
                    brand = val
            except ValidationError as exc:
                field_errors.update(exc.field_errors)

        try:
            default_storage_type = _parse_optional_enum(
                data.get("default_storage_type"),
                field_name="default_storage_type",
                label="Default storage type",
                allowed=ALLOWED_STORAGE_LOCATION_TYPES,
            )
        except ValidationError as exc:
            field_errors.update(exc.field_errors)

        try:
            default_shelf_life_days = _parse_optional_positive_int(
                data.get("default_shelf_life_days"),
                field_name="default_shelf_life_days",
                label="Shelf life (days)",
                max_value=65_535,
            )
        except ValidationError as exc:
            field_errors.update(exc.field_errors)

        nutrition_values: dict[str, Decimal | None] = {}
        for field_name, label in (
            ("calories_kcal", "Calories (kcal)"),
            ("protein_g", "Protein (g)"),
            ("carbohydrate_g", "Carbohydrates (g)"),
            ("fat_g", "Fat (g)"),
            ("nutrition_basis_quantity", "Nutrition basis quantity"),
        ):
            try:
                nutrition_values[field_name] = _parse_optional_nonneg_decimal(
                    data.get(field_name),
                    field_name=field_name,
                    label=label,
                )
            except ValidationError as exc:
                field_errors.update(exc.field_errors)
        calories_kcal = nutrition_values.get("calories_kcal")
        protein_g = nutrition_values.get("protein_g")
        carbohydrate_g = nutrition_values.get("carbohydrate_g")
        fat_g = nutrition_values.get("fat_g")
        nutrition_basis_quantity = nutrition_values.get("nutrition_basis_quantity")

        if field_errors:
            raise ValidationError(
                "Please correct the highlighted ingredient fields.",
                field_errors=field_errors,
            )

        return cls(
            name=name,
            category=category,
            default_unit_id=default_unit_id,
            description=description,
            barcode=barcode,
            brand=brand,
            default_storage_type=default_storage_type,
            default_shelf_life_days=default_shelf_life_days,
            is_perishable=is_perishable,
            calories_kcal=calories_kcal,
            protein_g=protein_g,
            carbohydrate_g=carbohydrate_g,
            fat_g=fat_g,
            nutrition_basis_quantity=nutrition_basis_quantity,
        )


@dataclass(frozen=True)
class PantryLotCommand:
    ingredient_id: int
    unit_id: int
    initial_quantity: Decimal
    remaining_quantity: Decimal
    storage_location: str
    expiration_date: date | None
    lot_code: str | None = None
    barcode: str | None = None
    brand: str | None = None
    storage_location_type: str | None = None
    purchase_date: date | None = None
    acquisition_type: str = "purchased"
    condition_state: str = "unopened"
    unit_cost: Decimal | None = None
    currency: str | None = None
    purchased_from: str | None = None
    notes: str | None = None
    source_recipe_id: int | None = None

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
        lot_code: str | None = None
        barcode: str | None = None
        brand: str | None = None
        storage_location_type: str | None = None
        purchase_date: date | None = None
        acquisition_type = "purchased"
        condition_state = "unopened"
        unit_cost: Decimal | None = None
        currency: str | None = None
        purchased_from: str | None = None
        notes: str | None = None
        source_recipe_id: int | None = None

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

        try:
            lot_code = _clean_optional_text(
                data.get("lot_code"),
                field_name="lot_code",
                label="Lot code",
                max_length=CODE_MAX_LEN,
            )
        except ValidationError as exc:
            field_errors.update(exc.field_errors)

        try:
            barcode = _clean_optional_text(
                data.get("barcode"),
                field_name="barcode",
                label="Barcode",
                max_length=CODE_MAX_LEN,
            )
        except ValidationError as exc:
            field_errors.update(exc.field_errors)

        try:
            brand = _clean_optional_text(
                data.get("brand"),
                field_name="brand",
                label="Brand",
                max_length=BRAND_MAX_LEN,
            )
        except ValidationError as exc:
            field_errors.update(exc.field_errors)

        try:
            storage_location_type = _parse_optional_enum(
                data.get("storage_location_type"),
                field_name="storage_location_type",
                label="Storage zone",
                allowed=ALLOWED_STORAGE_LOCATION_TYPES,
            )
        except ValidationError as exc:
            field_errors.update(exc.field_errors)

        try:
            purchase_date = parse_optional_date(
                data.get("purchase_date"),
                field_name="purchase_date",
            )
        except ValidationError as exc:
            field_errors.update(exc.field_errors)

        try:
            acquisition_type = (
                _parse_optional_enum(
                    data.get("acquisition_type"),
                    field_name="acquisition_type",
                    label="Acquisition type",
                    allowed=ALLOWED_ACQUISITION_TYPES,
                    default="purchased",
                )
                or "purchased"
            )
        except ValidationError as exc:
            field_errors.update(exc.field_errors)

        try:
            condition_state = (
                _parse_optional_enum(
                    data.get("condition_state"),
                    field_name="condition_state",
                    label="Condition state",
                    allowed=ALLOWED_CONDITION_STATES,
                    default="unopened",
                )
                or "unopened"
            )
        except ValidationError as exc:
            field_errors.update(exc.field_errors)

        try:
            unit_cost = _parse_optional_nonneg_decimal(
                data.get("unit_cost"),
                field_name="unit_cost",
                label="Unit cost",
            )
        except ValidationError as exc:
            field_errors.update(exc.field_errors)

        raw_currency = _clean_optional_text(
            data.get("currency"),
            field_name="currency",
            label="Currency",
            max_length=3,
        )
        if raw_currency is not None:
            currency = raw_currency.upper()
            if len(currency) != 3 or not currency.isalpha():
                field_errors["currency"] = "Use a 3-letter currency code such as USD or TRY."

        try:
            purchased_from = _clean_optional_text(
                data.get("purchased_from"),
                field_name="purchased_from",
                label="Purchased from",
                max_length=BRAND_MAX_LEN,
            )
        except ValidationError as exc:
            field_errors.update(exc.field_errors)

        try:
            notes = _clean_optional_text(
                data.get("notes"),
                field_name="notes",
                label="Notes",
                max_length=NOTES_MAX_LEN,
            )
        except ValidationError as exc:
            field_errors.update(exc.field_errors)

        try:
            source_recipe_id = _parse_optional_positive_int(
                data.get("source_recipe_id"),
                field_name="source_recipe_id",
                label="Source recipe",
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
            lot_code=lot_code,
            barcode=barcode,
            brand=brand,
            storage_location_type=storage_location_type,
            purchase_date=purchase_date,
            acquisition_type=acquisition_type,
            condition_state=condition_state,
            unit_cost=unit_cost,
            currency=currency,
            purchased_from=purchased_from,
            notes=notes,
            source_recipe_id=source_recipe_id,
        )


@dataclass(frozen=True)
class SplitLotCommand:
    quantity: Decimal
    storage_location: str
    storage_location_type: str | None = None
    condition_state: str = "opened"
    lot_code: str | None = None
    notes: str | None = None

    @classmethod
    def from_mapping(cls, data: Mapping[str, object]) -> "SplitLotCommand":
        field_errors: dict[str, str] = {}
        quantity = Decimal("0")
        storage_location = ""
        storage_location_type: str | None = None
        condition_state = "opened"
        lot_code: str | None = None
        notes: str | None = None

        try:
            quantity = parse_decimal(
                data.get("quantity"),
                field_name="quantity",
                label="Split quantity",
                allow_zero=False,
            )
        except ValidationError as exc:
            field_errors.update(exc.field_errors)

        try:
            storage_location = _clean_text(
                data.get("storage_location"),
                field_name="storage_location",
                label="Destination storage location",
                max_length=STORAGE_LOCATION_MAX_LEN,
            )
        except ValidationError as exc:
            field_errors.update(exc.field_errors)

        try:
            storage_location_type = _parse_optional_enum(
                data.get("storage_location_type"),
                field_name="storage_location_type",
                label="Storage zone",
                allowed=ALLOWED_STORAGE_LOCATION_TYPES,
            )
        except ValidationError as exc:
            field_errors.update(exc.field_errors)

        try:
            condition_state = (
                _parse_optional_enum(
                    data.get("condition_state"),
                    field_name="condition_state",
                    label="Condition state",
                    allowed=ALLOWED_CONDITION_STATES,
                    default="opened",
                )
                or "opened"
            )
        except ValidationError as exc:
            field_errors.update(exc.field_errors)

        try:
            lot_code = _clean_optional_text(
                data.get("lot_code"),
                field_name="lot_code",
                label="Lot code",
                max_length=CODE_MAX_LEN,
            )
        except ValidationError as exc:
            field_errors.update(exc.field_errors)

        try:
            notes = _clean_optional_text(
                data.get("notes"),
                field_name="notes",
                label="Notes",
                max_length=NOTES_MAX_LEN,
            )
        except ValidationError as exc:
            field_errors.update(exc.field_errors)

        if field_errors:
            raise ValidationError(
                "Please correct the highlighted split-lot fields.",
                field_errors=field_errors,
            )

        return cls(
            quantity=quantity,
            storage_location=storage_location,
            storage_location_type=storage_location_type,
            condition_state=condition_state,
            lot_code=lot_code,
            notes=notes,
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


@dataclass(frozen=True)
class InventoryStatusCounts:
    """Count of owned pantry lots in each inventory status bucket (FR-06)."""

    available: int = 0
    expiring: int = 0
    expired: int = 0
    depleted: int = 0

    @property
    def usable(self) -> int:
        return self.available + self.expiring

    @property
    def total(self) -> int:
        return self.available + self.expiring + self.expired + self.depleted

    def to_dict(self) -> dict[str, int]:
        return {
            "available": self.available,
            "expiring": self.expiring,
            "expired": self.expired,
            "depleted": self.depleted,
            "usable": self.usable,
            "total": self.total,
        }


@dataclass(frozen=True)
class IngredientInventoryTotal:
    """Aggregated inventory totals for one canonical ingredient (FR-06, Q-01)."""

    ingredient_id: int
    ingredient_name: str
    ingredient_category: str
    measurement_type: str
    canonical_unit_id: int
    canonical_unit_symbol: str
    usable_quantity: Decimal
    available_quantity: Decimal
    expiring_quantity: Decimal
    expired_quantity: Decimal
    usable_lot_count: int
    expiring_lot_count: int
    expired_lot_count: int
    depleted_lot_count: int
    unknown_expiry_lot_count: int
    earliest_usable_expiry: date | None
    incompatible_lot_count: int = 0

    def to_dict(self) -> dict[str, object]:
        return {
            "ingredient_id": self.ingredient_id,
            "ingredient_name": self.ingredient_name,
            "ingredient_category": self.ingredient_category,
            "measurement_type": self.measurement_type,
            "canonical_unit_id": self.canonical_unit_id,
            "canonical_unit_symbol": self.canonical_unit_symbol,
            "usable_quantity": format_quantity(self.usable_quantity),
            "available_quantity": format_quantity(self.available_quantity),
            "expiring_quantity": format_quantity(self.expiring_quantity),
            "expired_quantity": format_quantity(self.expired_quantity),
            "usable_lot_count": self.usable_lot_count,
            "expiring_lot_count": self.expiring_lot_count,
            "expired_lot_count": self.expired_lot_count,
            "depleted_lot_count": self.depleted_lot_count,
            "unknown_expiry_lot_count": self.unknown_expiry_lot_count,
            "earliest_usable_expiry": (
                self.earliest_usable_expiry.isoformat()
                if self.earliest_usable_expiry
                else None
            ),
            "incompatible_lot_count": self.incompatible_lot_count,
        }


def aggregate_pantry_lots(
    lots: list[PantryLot],
    units_by_id: Mapping[int, Unit],
    *,
    reference_date: date | None = None,
    expiry_alert_days: int = DEFAULT_EXPIRY_ALERT_DAYS,
) -> tuple[InventoryStatusCounts, list[IngredientInventoryTotal]]:
    """Classify lots and aggregate compatible quantities into each ingredient's canonical unit.

    Mirrors SQL query Q-01 in exact Decimal arithmetic:
      - Expired and depleted lots do not contribute to usable_quantity.
      - Unknown expiration dates contribute to usable_quantity/available_quantity
        without triggering an expiring alert.
      - Lots whose unit measurement_type differs from the ingredient's canonical
        unit dimension are never combined into totals.
    """
    today = reference_date or date.today()
    counts = {"available": 0, "expiring": 0, "expired": 0, "depleted": 0}
    grouped: dict[int, dict[str, object]] = {}

    for lot in lots:
        status = classify_lot_status(
            lot.remaining_quantity,
            lot.expiration_date,
            reference_date=today,
            expiry_alert_days=expiry_alert_days,
        )
        counts[status] += 1

        lot_unit = units_by_id.get(lot.unit_id)
        canonical_unit_id = lot.default_unit_id or lot.unit_id
        canonical_unit = units_by_id.get(canonical_unit_id)
        if canonical_unit is None:
            continue

        bucket = grouped.get(lot.ingredient_id)
        if bucket is None:
            bucket = {
                "ingredient_id": lot.ingredient_id,
                "ingredient_name": lot.ingredient_name,
                "ingredient_category": lot.ingredient_category,
                "measurement_type": canonical_unit.measurement_type,
                "canonical_unit_id": canonical_unit.unit_id,
                "canonical_unit_symbol": canonical_unit.symbol,
                "usable_base": Decimal("0"),
                "available_base": Decimal("0"),
                "expiring_base": Decimal("0"),
                "expired_base": Decimal("0"),
                "usable_lot_count": 0,
                "expiring_lot_count": 0,
                "expired_lot_count": 0,
                "depleted_lot_count": 0,
                "unknown_expiry_lot_count": 0,
                "earliest_usable_expiry": None,
                "incompatible_lot_count": 0,
                "canonical_unit": canonical_unit,
            }
            grouped[lot.ingredient_id] = bucket

        if status == "depleted":
            bucket["depleted_lot_count"] = int(bucket["depleted_lot_count"]) + 1
            continue

        if lot_unit is None or not are_units_compatible(lot_unit, canonical_unit):
            bucket["incompatible_lot_count"] = int(bucket["incompatible_lot_count"]) + 1
            continue

        base_qty = to_base_quantity(lot.remaining_quantity, lot_unit)
        if status == "expired":
            bucket["expired_base"] = Decimal(bucket["expired_base"]) + base_qty
            bucket["expired_lot_count"] = int(bucket["expired_lot_count"]) + 1
            continue

        # Usable lot (available or expiring)
        bucket["usable_base"] = Decimal(bucket["usable_base"]) + base_qty
        bucket["usable_lot_count"] = int(bucket["usable_lot_count"]) + 1
        if status == "expiring":
            bucket["expiring_base"] = Decimal(bucket["expiring_base"]) + base_qty
            bucket["expiring_lot_count"] = int(bucket["expiring_lot_count"]) + 1
        else:
            bucket["available_base"] = Decimal(bucket["available_base"]) + base_qty

        if lot.expiration_date is None:
            bucket["unknown_expiry_lot_count"] = int(bucket["unknown_expiry_lot_count"]) + 1
        else:
            earliest = bucket["earliest_usable_expiry"]
            if earliest is None or lot.expiration_date < earliest:
                bucket["earliest_usable_expiry"] = lot.expiration_date

    totals: list[IngredientInventoryTotal] = []
    for bucket in grouped.values():
        canonical_unit = bucket["canonical_unit"]
        assert isinstance(canonical_unit, Unit)
        divisor = canonical_unit.base_multiplier
        totals.append(
            IngredientInventoryTotal(
                ingredient_id=int(bucket["ingredient_id"]),
                ingredient_name=str(bucket["ingredient_name"]),
                ingredient_category=str(bucket["ingredient_category"]),
                measurement_type=str(bucket["measurement_type"]),
                canonical_unit_id=int(bucket["canonical_unit_id"]),
                canonical_unit_symbol=str(bucket["canonical_unit_symbol"]),
                usable_quantity=(Decimal(bucket["usable_base"]) / divisor).quantize(
                    QUANTITY_QUANTUM, rounding=ROUND_HALF_UP
                ),
                available_quantity=(Decimal(bucket["available_base"]) / divisor).quantize(
                    QUANTITY_QUANTUM, rounding=ROUND_HALF_UP
                ),
                expiring_quantity=(Decimal(bucket["expiring_base"]) / divisor).quantize(
                    QUANTITY_QUANTUM, rounding=ROUND_HALF_UP
                ),
                expired_quantity=(Decimal(bucket["expired_base"]) / divisor).quantize(
                    QUANTITY_QUANTUM, rounding=ROUND_HALF_UP
                ),
                usable_lot_count=int(bucket["usable_lot_count"]),
                expiring_lot_count=int(bucket["expiring_lot_count"]),
                expired_lot_count=int(bucket["expired_lot_count"]),
                depleted_lot_count=int(bucket["depleted_lot_count"]),
                unknown_expiry_lot_count=int(bucket["unknown_expiry_lot_count"]),
                earliest_usable_expiry=bucket["earliest_usable_expiry"],
                incompatible_lot_count=int(bucket["incompatible_lot_count"]),
            )
        )

    totals.sort(
        key=lambda item: (
            item.earliest_usable_expiry is None,
            item.earliest_usable_expiry or date.max,
            item.ingredient_name.lower(),
            item.ingredient_id,
        )
    )
    return (
        InventoryStatusCounts(
            available=counts["available"],
            expiring=counts["expiring"],
            expired=counts["expired"],
            depleted=counts["depleted"],
        ),
        totals,
    )
