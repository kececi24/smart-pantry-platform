"""Domain records, validators and query results for recipes and their lines."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import re
import uuid
from typing import Sequence

from smart_pantry.core.errors import ValidationError
from smart_pantry.models.account import DietaryTag


VALID_RECIPE_STATUSES = ("draft", "published")
DEFAULT_RECIPE_STATUS = "draft"
VALID_RECIPE_SORT_ORDERS = ("expiry", "title", "prep_time", "recent")
MAX_TITLE_LENGTH = 160
MAX_MODERATION_REASON_LENGTH = 500
MAX_PREPARATION_NOTE_LENGTH = 255
MAX_SMALLINT = 65_535
MAX_DECIMAL_INTEGER_DIGITS = 8  # DECIMAL(14, 6) leaves eight digits before the point.
QUANTITY_QUANTUM = Decimal("0.000001")


@dataclass(frozen=True)
class Recipe:
    """A row in Recipes: authorship, content, yield and publication state."""

    recipe_id: int
    author_id: uuid.UUID
    title: str
    instructions: str | None
    base_servings: int
    prep_time_in_minutes: int | None
    status: str
    moderation_reason: str | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None
    parent_recipe_id: int | None = None
    slug: str | None = None
    cover_image_url: str | None = None
    cook_time_in_minutes: int | None = None
    moderated_by: uuid.UUID | None = None
    moderated_at: datetime | None = None

    @property
    def is_published(self) -> bool:
        """Return True when the recipe is visible outside its author's drafts."""
        return self.status == "published"


@dataclass(frozen=True)
class RecipeIngredient:
    """A row in RecipeIngredients: one requirement for the recipe's base servings."""

    recipe_id: int
    ingredient_id: int
    unit_id: int
    required_quantity: Decimal
    preparation_note: str | None = None


@dataclass(frozen=True)
class RecipeDietaryTag:
    """A row in RecipeDietaryTags: one dietary tag assigned to a recipe."""

    recipe_id: int
    tag_id: int


@dataclass(frozen=True)
class RecipeDetail:
    """A recipe together with its ingredient lines and assigned dietary tags."""

    recipe: Recipe
    ingredients: tuple[RecipeIngredient, ...] = ()
    dietary_tags: tuple[DietaryTag, ...] = ()


@dataclass(frozen=True)
class RecipeMatchLine:
    """One scaled requirement with usable pantry stock and its shortage."""

    ingredient_id: int
    ingredient_name: str
    required_quantity: Decimal
    unit_id: int
    unit_symbol: str
    available_quantity: Decimal
    shortage_quantity: Decimal
    uses_expiring_stock: bool


@dataclass(frozen=True)
class RecipeMatch:
    """A visible recipe ranked against the member's pantry (Q-03)."""

    recipe: Recipe
    full_match: bool
    shortage_line_count: int
    expiring_line_count: int
    lines: tuple[RecipeMatchLine, ...]


@dataclass(frozen=True)
class RecipeShortage:
    """A missing amount for one recipe line, expressed in the ingredient's default unit."""

    ingredient_id: int
    ingredient_name: str
    quantity: Decimal
    unit_id: int
    unit_symbol: str
    list_quantity: Decimal | None = None


def validate_title(title: str) -> str:
    cleaned = (title or "").strip()
    if not cleaned:
        raise ValidationError(
            "Recipe title is required.",
            field_errors={"title": "Title cannot be blank."},
        )
    if len(cleaned) > MAX_TITLE_LENGTH:
        raise ValidationError(
            f"Recipe title must be {MAX_TITLE_LENGTH} characters or fewer.",
            field_errors={"title": f"Maximum length is {MAX_TITLE_LENGTH} characters."},
        )
    return cleaned


def validate_servings(value: object, *, field_name: str = "base_servings") -> int:
    if not isinstance(value, int) or isinstance(value, bool):
        raise ValidationError(
            "Servings must be a whole number.",
            field_errors={field_name: "Enter a whole number greater than zero."},
        )
    if value <= 0 or value > MAX_SMALLINT:
        raise ValidationError(
            "Servings must be between 1 and 65535.",
            field_errors={field_name: "Enter a value between 1 and 65535."},
        )
    return value


def validate_prep_time(value: object) -> int | None:
    if value is None or value == "":
        return None
    if not isinstance(value, int) or isinstance(value, bool):
        raise ValidationError(
            "Preparation time must be a whole number of minutes.",
            field_errors={"prep_time_in_minutes": "Enter a whole number of minutes."},
        )
    if value <= 0 or value > MAX_SMALLINT:
        raise ValidationError(
            "Preparation time must be between 1 and 65535 minutes.",
            field_errors={"prep_time_in_minutes": "Enter a value between 1 and 65535."},
        )
    return value


def validate_cook_time(value: object) -> int | None:
    if value is None or value == "":
        return None
    if not isinstance(value, int) or isinstance(value, bool):
        raise ValidationError(
            "Cook time must be a whole number of minutes.",
            field_errors={"cook_time_in_minutes": "Enter a whole number of minutes."},
        )
    if value <= 0 or value > MAX_SMALLINT:
        raise ValidationError(
            "Cook time must be between 1 and 65535 minutes.",
            field_errors={"cook_time_in_minutes": "Enter a value between 1 and 65535."},
        )
    return value


def recipe_slug(title: str, recipe_id: int) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-") or "recipe"
    return f"{base[:150]}-{recipe_id}"


def validate_instructions(instructions: str | None) -> str | None:
    """Return trimmed instructions, or None for a blank draft (publication then fails)."""
    if instructions is None:
        return None
    cleaned = instructions.strip()
    return cleaned or None


def validate_quantity(value: object, *, field_name: str = "required_quantity") -> Decimal:
    if isinstance(value, bool) or value is None:
        raise ValidationError(
            "Quantity must be a positive number.",
            field_errors={field_name: "Enter a positive quantity."},
        )
    try:
        quantity = Decimal(str(value)).quantize(QUANTITY_QUANTUM, rounding=ROUND_HALF_UP)
    except (InvalidOperation, ValueError) as exc:
        raise ValidationError(
            "Quantity must be a valid number.",
            field_errors={field_name: "Enter a valid number."},
        ) from exc
    if not quantity.is_finite() or quantity <= 0:
        raise ValidationError(
            "Quantity must be greater than zero.",
            field_errors={field_name: "Enter a quantity greater than zero."},
        )
    if quantity >= Decimal(10) ** MAX_DECIMAL_INTEGER_DIGITS:
        raise ValidationError(
            "Quantity is too large.",
            field_errors={field_name: "Enter a smaller quantity."},
        )
    return quantity


def validate_preparation_note(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    if len(cleaned) > MAX_PREPARATION_NOTE_LENGTH:
        raise ValidationError(
            f"Preparation note must be {MAX_PREPARATION_NOTE_LENGTH} characters or fewer.",
            field_errors={"preparation_note": "Note is too long."},
        )
    return cleaned or None


def validate_moderation_reason(reason: str) -> str:
    cleaned = (reason or "").strip()
    if not cleaned:
        raise ValidationError(
            "A moderation reason is required.",
            field_errors={"moderation_reason": "Explain why the recipe was unpublished."},
        )
    if len(cleaned) > MAX_MODERATION_REASON_LENGTH:
        raise ValidationError(
            f"Moderation reason must be {MAX_MODERATION_REASON_LENGTH} characters or fewer.",
            field_errors={"moderation_reason": "Reason is too long."},
        )
    return cleaned


def validate_tag_ids(tag_ids: Sequence[int]) -> tuple[int, ...]:
    """Return unique positive tag IDs in a stable order."""
    cleaned: set[int] = set()
    for tag_id in tag_ids:
        if not isinstance(tag_id, int) or isinstance(tag_id, bool) or tag_id <= 0:
            raise ValidationError(
                "Dietary tags must be selected from the available labels.",
                field_errors={"tag_ids": "Invalid dietary tag selection."},
            )
        cleaned.add(tag_id)
    return tuple(sorted(cleaned))


def validate_sort_order(value: str | None) -> str:
    sort_order = value or "title"
    if sort_order not in VALID_RECIPE_SORT_ORDERS:
        raise ValidationError(
            "Invalid recipe sort order.",
            field_errors={"sort_order": "Choose a supported sort order."},
        )
    return sort_order


def validate_pagination(limit: object = 20, offset: object = 0) -> tuple[int, int]:
    if not isinstance(limit, int) or isinstance(limit, bool) or not 1 <= limit <= 100:
        raise ValidationError("Page size must be between 1 and 100.")
    if not isinstance(offset, int) or isinstance(offset, bool) or offset < 0:
        raise ValidationError("Page offset cannot be negative.")
    return limit, offset
