"""Application service for recipe authoring, publication, search and pantry matching.

Services own transaction boundaries and enforce ownership, publication and
unit-compatibility rules across repositories (FR-07–10, FR-13, FR-20).
"""

from __future__ import annotations

from decimal import Decimal
import uuid

from smart_pantry.core.database import get_db, transaction
from smart_pantry.core.errors import (
    AuthenticationError,
    AuthorizationError,
    ConflictError,
    NotFoundError,
    ValidationError,
)
from smart_pantry.models.account import User
from smart_pantry.models.recipe import (
    DEFAULT_RECIPE_STATUS,
    MAX_TITLE_LENGTH,
    Recipe,
    RecipeDetail,
    RecipeIngredient,
    RecipeMatch,
    RecipeShortage,
    validate_cook_time,
    validate_instructions,
    validate_moderation_reason,
    validate_pagination,
    validate_prep_time,
    validate_preparation_note,
    validate_quantity,
    validate_servings,
    validate_sort_order,
    validate_tag_ids,
    validate_title,
)
from smart_pantry.repositories.feed_repository import FeedRepository
from smart_pantry.repositories.preference_repository import PreferenceRepository
from smart_pantry.repositories.recipe_repository import RecipeRepository
from smart_pantry.repositories.user_repository import UserRepository


def _positive_int(value: object, field_name: str) -> int:
    if not isinstance(value, int) or isinstance(value, bool) or value <= 0:
        raise ValidationError(
            f"{field_name.replace('_', ' ').capitalize()} is invalid.",
            field_errors={field_name: "Select a valid value."},
        )
    return value


def _require_admin(connection, acting_admin_id: uuid.UUID) -> User:
    admin = UserRepository.get_active_by_id(connection, acting_admin_id)
    if admin is None:
        raise AuthenticationError("An active administrator account is required.")
    if admin.role != "admin":
        raise AuthorizationError("Administrator permission is required.")
    return admin


def _validate_search_filters(title, max_prep_time, exclude_allergen_ids) -> dict:
    """Validate the filters shared by recipe search and pantry matching."""
    prep_time = validate_prep_time(max_prep_time)
    if title is not None and len(title.strip()) > MAX_TITLE_LENGTH:
        raise ValidationError(
            f"Title filter must be {MAX_TITLE_LENGTH} characters or fewer.",
            field_errors={"title": "Search term is too long."},
        )
    return {
        "title": (title.strip() or None) if title is not None else None,
        "max_prep_time": prep_time,
        "exclude_allergen_ids": validate_tag_ids(exclude_allergen_ids or ()),
    }


def _get_owned(
    connection, recipe_id: int, user_id: uuid.UUID, *, lock: bool = False
) -> Recipe:
    recipe = (
        RecipeRepository.get_by_id(connection, recipe_id, lock=True)
        if lock
        else RecipeRepository.get_by_id(connection, recipe_id)
    )
    if recipe is None:
        raise NotFoundError("Recipe not found.")
    if recipe.author_id != user_id:
        raise AuthorizationError("You can only change recipes you authored.")
    return recipe


class RecipeService:
    """Use cases for FR-07, FR-08, FR-09, FR-10, FR-13 and FR-20."""

    # ---------- Authoring ----------

    @staticmethod
    def create_recipe(
        user_id: uuid.UUID,
        *,
        title: str,
        base_servings: int,
        instructions: str | None = None,
        prep_time_in_minutes: int | None = None,
        cook_time_in_minutes: int | None = None,
        connection=None,
    ) -> Recipe:
        """Create an owned draft with validated content (FR-07)."""
        cleaned_title = validate_title(title)
        servings = validate_servings(base_servings)
        cleaned_instructions = validate_instructions(instructions)
        prep_time = validate_prep_time(prep_time_in_minutes)
        cook_time = validate_cook_time(cook_time_in_minutes)

        with transaction(connection) as conn:
            return RecipeRepository.create(
                conn,
                author_id=user_id,
                title=cleaned_title,
                instructions=cleaned_instructions,
                base_servings=servings,
                prep_time_in_minutes=prep_time,
                cook_time_in_minutes=cook_time,
                status=DEFAULT_RECIPE_STATUS,
            )

    @staticmethod
    def update_recipe(
        user_id: uuid.UUID,
        recipe_id: int,
        *,
        title: str,
        base_servings: int,
        instructions: str | None = None,
        prep_time_in_minutes: int | None = None,
        cook_time_in_minutes: int | None = None,
        connection=None,
    ) -> Recipe:
        """Edit an owned recipe's header fields (FR-07)."""
        cleaned_title = validate_title(title)
        servings = validate_servings(base_servings)
        cleaned_instructions = validate_instructions(instructions)
        prep_time = validate_prep_time(prep_time_in_minutes)
        cook_time = validate_cook_time(cook_time_in_minutes)

        with transaction(connection) as conn:
            _get_owned(conn, recipe_id, user_id)
            return RecipeRepository.update(
                conn,
                recipe_id,
                title=cleaned_title,
                instructions=cleaned_instructions,
                base_servings=servings,
                prep_time_in_minutes=prep_time,
                cook_time_in_minutes=cook_time,
            )

    @staticmethod
    def delete_recipe(user_id: uuid.UUID, recipe_id: int, *, connection=None) -> bool:
        """Delete an owned draft; published recipes must be unpublished first (FR-07)."""
        with transaction(connection) as conn:
            recipe = _get_owned(conn, recipe_id, user_id)
            if recipe.is_published:
                raise ConflictError("Unpublish this recipe before deleting it.")
            return RecipeRepository.delete(conn, recipe_id)

    @staticmethod
    def get_recipe(
        recipe_id: int,
        *,
        viewer_id: uuid.UUID | None = None,
        connection=None,
    ) -> RecipeDetail:
        """Read a published recipe or the viewer's own draft with lines and tags."""
        conn = connection or get_db()
        detail = RecipeRepository.get_detail(conn, recipe_id)
        if detail is None or (
            not detail.recipe.is_published
            and (viewer_id is None or detail.recipe.author_id != viewer_id)
        ):
            raise NotFoundError("Recipe not found.")
        return detail

    @staticmethod
    def list_my_recipes(
        user_id: uuid.UUID,
        *,
        limit: int = 20,
        offset: int = 0,
        connection=None,
    ) -> tuple[list[Recipe], int]:
        """List the member's own recipes with a bounded page size."""
        page_size, page_offset = validate_pagination(limit, offset)
        conn = connection or get_db()
        return RecipeRepository.list_by_author(
            conn, user_id, limit=page_size, offset=page_offset
        )

    @staticmethod
    def get_owned_detail(
        user_id: uuid.UUID, recipe_id: int, *, connection=None
    ) -> RecipeDetail:
        """Load a recipe the member authored, including drafts, for editing."""
        conn = connection or get_db()
        detail = RecipeRepository.get_detail(conn, recipe_id)
        if detail is None:
            raise NotFoundError("Recipe not found.")
        if detail.recipe.author_id != user_id:
            raise AuthorizationError("You can only edit recipes you authored.")
        return detail

    @staticmethod
    def get_form_options(*, connection=None):
        """Return ingredient choices, unit choices and dietary tags for recipe forms."""
        conn = connection or get_db()
        return (
            RecipeRepository.list_ingredient_options(conn),
            RecipeRepository.list_unit_options(conn),
            PreferenceRepository.list_all_dietary_tags(conn),
        )

    # ---------- Publication and moderation ----------

    @staticmethod
    def publish_recipe(user_id: uuid.UUID, recipe_id: int, *, connection=None) -> Recipe:
        """Publish an owned recipe only with instructions and at least one line (FR-07)."""
        with transaction(connection) as conn:
            recipe = _get_owned(conn, recipe_id, user_id)
            if validate_instructions(recipe.instructions) is None:
                raise ValidationError(
                    "Add instructions before publishing this recipe.",
                    field_errors={"instructions": "Instructions are required."},
                )
            if RecipeRepository.count_lines(conn, recipe_id) == 0:
                raise ValidationError(
                    "Add at least one ingredient line before publishing.",
                    field_errors={"ingredients": "At least one ingredient is required."},
                )
            return RecipeRepository.set_status(
                conn, recipe_id, status="published", moderation_reason=None
            )

    @staticmethod
    def unpublish_recipe(user_id: uuid.UUID, recipe_id: int, *, connection=None) -> Recipe:
        """Move an owned recipe back to draft without a moderation reason (FR-07)."""
        with transaction(connection) as conn:
            _get_owned(conn, recipe_id, user_id)
            return RecipeRepository.set_status(
                conn, recipe_id, status="draft", moderation_reason=None
            )

    @staticmethod
    def moderate_recipe(
        acting_admin_id: uuid.UUID,
        recipe_id: int,
        *,
        reason: str,
        connection=None,
    ) -> Recipe:
        """Unpublish a published recipe and record why, for the owner to review (FR-20)."""
        cleaned_reason = validate_moderation_reason(reason)
        with transaction(connection) as conn:
            _require_admin(conn, acting_admin_id)
            recipe = RecipeRepository.get_by_id(conn, recipe_id)
            if recipe is None:
                raise NotFoundError("Recipe not found.")
            if not recipe.is_published:
                raise ConflictError("Only published recipes can be moderated.")
            return RecipeRepository.set_status(
                conn,
                recipe_id,
                status="draft",
                moderation_reason=cleaned_reason,
                moderated_by=acting_admin_id,
            )

    # ---------- Ingredient lines ----------

    @staticmethod
    def add_ingredient(
        user_id: uuid.UUID,
        recipe_id: int,
        *,
        ingredient_id: int,
        unit_id: int,
        required_quantity: Decimal | str | int,
        preparation_note: str | None = None,
        connection=None,
    ) -> RecipeIngredient:
        """Add a unique, dimension-compatible ingredient line (FR-08)."""
        ingredient = _positive_int(ingredient_id, "ingredient_id")
        unit = _positive_int(unit_id, "unit_id")
        quantity = validate_quantity(required_quantity)
        note = validate_preparation_note(preparation_note)

        with transaction(connection) as conn:
            _get_owned(conn, recipe_id, user_id)
            if not RecipeRepository.ingredient_unit_is_compatible(
                conn, ingredient, unit
            ):
                raise ValidationError(
                    "The selected unit is not compatible with this ingredient.",
                    field_errors={"unit_id": "Choose a unit of the same dimension."},
                )
            return RecipeRepository.add_ingredient(
                conn,
                RecipeIngredient(
                    recipe_id=recipe_id,
                    ingredient_id=ingredient,
                    unit_id=unit,
                    required_quantity=quantity,
                    preparation_note=note,
                ),
            )

    @staticmethod
    def update_ingredient(
        user_id: uuid.UUID,
        recipe_id: int,
        ingredient_id: int,
        *,
        unit_id: int,
        required_quantity: Decimal | str | int,
        preparation_note: str | None = None,
        connection=None,
    ) -> RecipeIngredient:
        """Edit one owned recipe line after rechecking unit compatibility (FR-08)."""
        ingredient = _positive_int(ingredient_id, "ingredient_id")
        unit = _positive_int(unit_id, "unit_id")
        quantity = validate_quantity(required_quantity)
        note = validate_preparation_note(preparation_note)

        with transaction(connection) as conn:
            _get_owned(conn, recipe_id, user_id, lock=True)
            existing = RecipeRepository.list_ingredients(conn, recipe_id)
            if not any(line.ingredient_id == ingredient for line in existing):
                raise NotFoundError("Recipe line not found.")
            if not RecipeRepository.ingredient_unit_is_compatible(
                conn, ingredient, unit
            ):
                raise ValidationError(
                    "The selected unit is not compatible with this ingredient.",
                    field_errors={"unit_id": "Choose a unit of the same dimension."},
                )
            return RecipeRepository.update_ingredient(
                conn,
                recipe_id,
                ingredient,
                unit_id=unit,
                required_quantity=quantity,
                preparation_note=note,
            )

    @staticmethod
    def remove_ingredient(
        user_id: uuid.UUID,
        recipe_id: int,
        ingredient_id: int,
        *,
        connection=None,
    ) -> bool:
        """Remove one owned recipe line; lock and protect published last-line invariant."""
        ingredient = _positive_int(ingredient_id, "ingredient_id")
        with transaction(connection) as conn:
            recipe = _get_owned(conn, recipe_id, user_id, lock=True)
            if recipe.is_published and RecipeRepository.count_lines(conn, recipe_id) <= 1:
                raise ConflictError(
                    "Published recipes must keep at least one ingredient line. Unpublish first."
                )
            if not RecipeRepository.remove_ingredient(conn, recipe_id, ingredient):
                raise NotFoundError("Recipe line not found.")
            return True

    # ---------- Dietary tags ----------

    @staticmethod
    def replace_dietary_tags(
        user_id: uuid.UUID,
        recipe_id: int,
        *,
        tag_ids,
        connection=None,
    ) -> tuple[int, ...]:
        """Replace all dietary labels assigned to an owned recipe (FR-07/09)."""
        cleaned_tag_ids = validate_tag_ids(tag_ids)
        with transaction(connection) as conn:
            _get_owned(conn, recipe_id, user_id)
            return RecipeRepository.replace_tags(conn, recipe_id, cleaned_tag_ids)

    # ---------- Search, matching and shortages ----------

    @staticmethod
    def search_recipes(
        viewer_id: uuid.UUID | None = None,
        *,
        title: str | None = None,
        max_prep_time: int | None = None,
        tag_ids=None,
        exclude_allergen_ids=None,
        sort_order: str | None = None,
        limit: int = 20,
        offset: int = 0,
        connection=None,
    ) -> tuple[list[Recipe], int]:
        """Search visible recipes with dietary & allergen filters and pagination (Q-02, FR-09)."""
        page_size, page_offset = validate_pagination(limit, offset)
        order = validate_sort_order(sort_order)
        filters = _validate_search_filters(title, max_prep_time, exclude_allergen_ids)

        conn = connection or get_db()
        requested_tags = tag_ids
        if requested_tags is None and viewer_id is not None:
            preferences = PreferenceRepository.get_for_user(conn, viewer_id)
            requested_tags = preferences.dietary_tags if preferences else ()
            requested_tags = tuple(tag.tag_id for tag in requested_tags)
        cleaned_tags = validate_tag_ids(requested_tags or ())

        return RecipeRepository.search(
            conn,
            viewer_id,
            required_tag_ids=cleaned_tags,
            sort_order=order,
            limit=page_size,
            offset=page_offset,
            **filters,
        )

    # ---------- Remix, saved recipes & allergens (Extended ER) ----------

    @staticmethod
    def remix_recipe(
        user_id: uuid.UUID,
        source_recipe_id: int,
        *,
        connection=None,
    ) -> Recipe:
        """Clone a visible published recipe (or own recipe) into a new owned draft."""
        checked_id = _positive_int(source_recipe_id, "recipe_id")
        with transaction(connection) as conn:
            detail = RecipeRepository.get_detail(conn, checked_id)
            if detail is None or (
                not detail.recipe.is_published and detail.recipe.author_id != user_id
            ):
                raise NotFoundError("Recipe not found.")
            suffix = " (Remix)"
            max_base = MAX_TITLE_LENGTH - len(suffix)
            remix_title = detail.recipe.title[:max_base].rstrip() + suffix
            created = RecipeRepository.create(
                conn,
                author_id=user_id,
                parent_recipe_id=detail.recipe.recipe_id,
                title=remix_title,
                instructions=detail.recipe.instructions,
                base_servings=detail.recipe.base_servings,
                prep_time_in_minutes=detail.recipe.prep_time_in_minutes,
                cook_time_in_minutes=detail.recipe.cook_time_in_minutes,
                cover_image_url=detail.recipe.cover_image_url,
                status=DEFAULT_RECIPE_STATUS,
            )
            for line in detail.ingredients:
                RecipeRepository.add_ingredient(
                    conn,
                    RecipeIngredient(
                        recipe_id=created.recipe_id,
                        ingredient_id=line.ingredient_id,
                        unit_id=line.unit_id,
                        required_quantity=line.required_quantity,
                        preparation_note=line.preparation_note,
                    ),
                )
            if detail.dietary_tags:
                RecipeRepository.replace_tags(
                    conn,
                    created.recipe_id,
                    [tag.tag_id for tag in detail.dietary_tags],
                )
            return created

    @staticmethod
    def save_recipe(
        user_id: uuid.UUID,
        recipe_id: int,
        *,
        source_post_id: int | None = None,
        connection=None,
    ) -> None:
        checked_id = _positive_int(recipe_id, "recipe_id")
        checked_post_id = (
            _positive_int(source_post_id, "source_post_id")
            if source_post_id is not None
            else None
        )
        with transaction(connection) as conn:
            recipe = RecipeRepository.get_by_id(conn, checked_id)
            if recipe is None or (not recipe.is_published and recipe.author_id != user_id):
                raise NotFoundError("Recipe not found.")
            if checked_post_id is not None:
                post = FeedRepository.get_visible_post(conn, user_id, checked_post_id)
                if post is None:
                    raise ValidationError(
                        "Source post does not exist or is not visible to you.",
                        field_errors={"source_post_id": "Choose a visible feed post."},
                    )
                if post.recipe_id != checked_id:
                    raise ValidationError(
                        "Source post does not link to this recipe.",
                        field_errors={
                            "source_post_id": "Source post must reference the same recipe."
                        },
                    )
            RecipeRepository.save_recipe(
                conn, user_id, checked_id, source_post_id=checked_post_id
            )

    @staticmethod
    def unsave_recipe(user_id: uuid.UUID, recipe_id: int, *, connection=None) -> None:
        checked_id = _positive_int(recipe_id, "recipe_id")
        with transaction(connection) as conn:
            RecipeRepository.unsave_recipe(conn, user_id, checked_id)

    @staticmethod
    def is_saved(user_id: uuid.UUID, recipe_id: int, *, connection=None) -> bool:
        return RecipeRepository.is_saved_by(connection or get_db(), user_id, recipe_id)

    @staticmethod
    def list_saved_recipes(user_id: uuid.UUID, *, connection=None) -> list[Recipe]:
        return RecipeRepository.list_saved_by_user(connection or get_db(), user_id)

    @staticmethod
    def list_allergens(*, connection=None) -> list[dict]:
        return RecipeRepository.list_allergens(connection or get_db())

    @staticmethod
    def match_pantry(
        user_id: uuid.UUID,
        *,
        servings: int,
        title: str | None = None,
        max_prep_time: int | None = None,
        tag_ids=(),
        exclude_allergen_ids=(),
        limit: int = 20,
        offset: int = 0,
        connection=None,
    ) -> tuple[list[RecipeMatch], int]:
        """Rank visible recipes against the member's usable pantry (Q-03, FR-10).

        The member's saved dietary tags always apply; ``tag_ids`` narrows further.
        """
        requested_servings = validate_servings(servings, field_name="servings")
        filters = _validate_search_filters(title, max_prep_time, exclude_allergen_ids)
        selected_tags = validate_tag_ids(tag_ids)
        page_size, page_offset = validate_pagination(limit, offset)

        conn = connection or get_db()
        preferences = PreferenceRepository.get_for_user(conn, user_id)
        if preferences is None:
            raise NotFoundError("Member preferences not found.")
        saved_tags = tuple(tag.tag_id for tag in preferences.dietary_tags)

        return RecipeRepository.match_pantry(
            conn,
            user_id=user_id,
            servings=requested_servings,
            expiry_alert_days=preferences.expiry_alert_days,
            required_tag_ids=validate_tag_ids(saved_tags + selected_tags),
            limit=page_size,
            offset=page_offset,
            **filters,
        )

    @staticmethod
    def match_recipe(
        user_id: uuid.UUID,
        recipe_id: int,
        *,
        servings: int,
        connection=None,
    ) -> RecipeMatch | None:
        """Return one visible recipe's pantry match, or None when it is not visible."""
        requested_servings = validate_servings(servings, field_name="servings")
        conn = connection or get_db()
        preferences = PreferenceRepository.get_for_user(conn, user_id)
        if preferences is None:
            raise NotFoundError("Member preferences not found.")
        matches, _ = RecipeRepository.match_pantry(
            conn,
            user_id=user_id,
            servings=requested_servings,
            expiry_alert_days=preferences.expiry_alert_days,
            required_tag_ids=tuple(tag.tag_id for tag in preferences.dietary_tags),
            only_recipe_id=recipe_id,
            limit=1,
            offset=0,
        )
        return matches[0] if matches else None

    @staticmethod
    def missing_items(
        user_id: uuid.UUID,
        recipe_id: int,
        *,
        servings: int,
        list_id: int | None = None,
        connection=None,
    ) -> list[RecipeShortage]:
        """Compute shortages for the requested servings, optionally against a list (Q-04)."""
        requested_servings = validate_servings(servings, field_name="servings")
        conn = connection or get_db()
        detail = RecipeRepository.get_detail(conn, recipe_id)
        if detail is None or (
            not detail.recipe.is_published and detail.recipe.author_id != user_id
        ):
            raise NotFoundError("Recipe not found.")
        if list_id is not None:
            list_id = _positive_int(list_id, "list_id")
            if not RecipeRepository.shopping_list_is_owned(conn, list_id, user_id):
                raise AuthorizationError("You can only use your own shopping lists.")

        return RecipeRepository.missing_items(
            conn,
            recipe_id=recipe_id,
            servings=requested_servings,
            user_id=user_id,
            list_id=list_id,
        )
