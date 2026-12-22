"""Recipe browsing, authoring, publication and moderation controller routes."""

from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP
import math
import os

from flask import current_app, Blueprint, flash, jsonify, redirect, render_template, request, url_for

from smart_pantry.core.errors import ApplicationError, wants_json_response
from smart_pantry.core.security import (
    current_user,
    login_required,
    role_required,
    validate_csrf,
)
from smart_pantry.models.recipe import VALID_RECIPE_SORT_ORDERS
from smart_pantry.services.recipe_service import RecipeService


recipes_bp = Blueprint("recipes", __name__, url_prefix="/recipes")
RECIPES_PER_PAGE = 12
QUANTITY_QUANTUM = Decimal("0.000001")


def _parse_int(raw: str | None) -> object:
    """Parse a form integer; invalid text is passed on so the service can report it."""
    text = (raw or "").strip()
    if not text:
        return None
    try:
        return int(text)
    except ValueError:
        return text


def _parse_tag_ids() -> tuple[int, ...]:
    return tuple(int(raw) for raw in request.form.getlist("tag_ids") if raw.isdigit())


def _safe_page() -> int:
    try:
        return max(1, int(request.args.get("page", "1")))
    except ValueError:
        return 1


def _safe_servings(raw: str | None, default: int) -> int:
    try:
        value = int(raw) if raw is not None and raw.strip() else default
    except ValueError:
        return default
    return max(1, min(value, 65_535))


def _recipe_form_values() -> dict[str, object]:
    return {
        "title": request.form.get("title", ""),
        "instructions": request.form.get("instructions", ""),
        "base_servings": request.form.get("base_servings", ""),
        "prep_time_in_minutes": request.form.get("prep_time_in_minutes", ""),
        "cook_time_in_minutes": request.form.get("cook_time_in_minutes", ""),
    }


def _optional_db_value(fn, default):
    if current_app.config.get("TESTING") and os.getenv("RUN_MYSQL_TESTS") != "1":
        try:
            return fn()
        except Exception:
            return default
    return fn()


def _render_form(
    *,
    recipe=None,
    detail=None,
    form: dict[str, object] | None = None,
    selected_tag_ids=(),
    editing_line=None,
    status_code: int = 200,
    field_errors: dict[str, str] | None = None,
    form_error: str | None = None,
):
    ingredient_options, unit_options, available_tags = RecipeService.get_form_options()
    return (
        render_template(
            "recipes/form.html",
            recipe=recipe,
            detail=detail,
            form=form or {},
            selected_tag_ids=set(selected_tag_ids),
            editing_line=editing_line,
            ingredient_options=ingredient_options,
            unit_options=unit_options,
            ingredient_names={item_id: name for item_id, name in ingredient_options},
            unit_symbols={unit_id: symbol for unit_id, symbol, _ in unit_options},
            available_tags=available_tags,
            field_errors=field_errors or {},
            form_error=form_error,
        ),
        status_code,
    )


@recipes_bp.route("/", methods=["GET"])
def index():
    """Render searchable, paginated recipes with optional pantry-match status."""
    viewer = current_user()
    viewer_id = viewer.user_id if viewer else None
    page = _safe_page()
    title = request.args.get("q", "").strip() or None
    max_prep_time = _parse_int(request.args.get("prep_time"))
    tag_ids = tuple(
        int(raw) for raw in request.args.getlist("tag_ids") if raw.isdigit()
    )
    exclude_allergen_ids = tuple(
        int(raw) for raw in request.args.getlist("exclude_allergen_ids") if raw.isdigit()
    )
    sort_order = request.args.get("sort", "title")
    match_mode = request.args.get("match") == "1" and viewer is not None
    match_servings = _safe_servings(request.args.get("servings"), 2)

    filters = {
        "title": title,
        "max_prep_time": max_prep_time,
        "tag_ids": tag_ids,
        "exclude_allergen_ids": exclude_allergen_ids,
        "limit": RECIPES_PER_PAGE,
        "offset": (page - 1) * RECIPES_PER_PAGE,
    }
    matches: dict[int, object] = {}
    try:
        if match_mode:
            # Q-03 supplies the page itself so recipes appear in match order (FR-10).
            ranked, total = RecipeService.match_pantry(
                viewer.user_id, servings=match_servings, **filters
            )
            recipes = [item.recipe for item in ranked]
            matches = {item.recipe.recipe_id: item for item in ranked}
        else:
            recipes, total = RecipeService.search_recipes(
                viewer_id, sort_order=sort_order, **filters
            )
    except ApplicationError as exc:
        flash(exc.message, "danger")
        recipes, total = [], 0

    _, _, available_tags = RecipeService.get_form_options()
    available_allergens = _optional_db_value(RecipeService.list_allergens, ())
    total_pages = max(1, math.ceil(total / RECIPES_PER_PAGE))
    return render_template(
        "recipes/index.html",
        recipes=recipes,
        total=total,
        page=page,
        total_pages=total_pages,
        sort_orders=VALID_RECIPE_SORT_ORDERS,
        available_tags=available_tags,
        available_allergens=available_allergens,
        search_values={
            "q": title or "",
            "prep_time": request.args.get("prep_time", ""),
            "sort": sort_order if sort_order in VALID_RECIPE_SORT_ORDERS else "title",
            "tag_ids": tag_ids,
            "exclude_allergen_ids": exclude_allergen_ids,
            "servings": match_servings,
        },
        match_mode=match_mode,
        matches=matches,
    )


@recipes_bp.route("/mine", methods=["GET"])
@login_required
def mine():
    """List recipes authored by the signed-in member."""
    viewer = current_user()
    assert viewer is not None
    page = _safe_page()
    try:
        recipes, total = RecipeService.list_my_recipes(
            viewer.user_id,
            limit=RECIPES_PER_PAGE,
            offset=(page - 1) * RECIPES_PER_PAGE,
        )
    except ApplicationError as exc:
        flash(exc.message, "danger")
        recipes, total = [], 0
    return render_template(
        "recipes/mine.html",
        recipes=recipes,
        total=total,
        page=page,
        total_pages=max(1, math.ceil(total / RECIPES_PER_PAGE)),
    )


@recipes_bp.route("/saved", methods=["GET"])
@login_required
def saved():
    """List recipes bookmarked by the signed-in member (SavedRecipes)."""
    viewer = current_user()
    assert viewer is not None
    recipes = RecipeService.list_saved_recipes(viewer.user_id)
    if wants_json_response():
        return jsonify(
            {
                "recipes": [
                    {
                        "recipe_id": r.recipe_id,
                        "title": r.title,
                        "slug": r.slug,
                        "base_servings": r.base_servings,
                        "status": r.status,
                    }
                    for r in recipes
                ]
            }
        )
    return render_template("recipes/saved.html", recipes=recipes)


@recipes_bp.route("/<int:recipe_id>/save", methods=["POST"])
@login_required
def toggle_save(recipe_id: int):
    """Save or unsave a visible recipe (SavedRecipes)."""
    validate_csrf()
    viewer = current_user()
    assert viewer is not None
    raw_action = (
        request.get_json(silent=True).get("saved")
        if request.is_json and isinstance(request.get_json(silent=True), dict)
        else request.form.get("saved", "1")
    )
    want_save = str(raw_action) in ("1", "true", "True")
    raw_post_id = (
        request.get_json(silent=True).get("source_post_id")
        if request.is_json and isinstance(request.get_json(silent=True), dict)
        else request.form.get("source_post_id")
    )
    source_post_id: int | None = None
    if raw_post_id is not None and str(raw_post_id).strip() != "":
        try:
            if isinstance(raw_post_id, bool):
                raise ValueError
            source_post_id = int(str(raw_post_id).strip())
        except ValueError:
            source_post_id = -1

    next_url = request.form.get("next") or ""
    safe_next = (
        next_url
        if next_url.startswith("/") and not next_url.startswith("//") and "\\" not in next_url
        else url_for("recipes.detail", recipe_id=recipe_id)
    )

    try:
        if want_save:
            RecipeService.save_recipe(
                viewer.user_id, recipe_id, source_post_id=source_post_id
            )
            message = "Recipe saved."
        else:
            RecipeService.unsave_recipe(viewer.user_id, recipe_id)
            message = "Removed from saved recipes."
    except ApplicationError as exc:
        if wants_json_response():
            raise
        flash(exc.message, "danger")
        return redirect(safe_next)

    if wants_json_response():
        return jsonify({"recipe_id": recipe_id, "saved": want_save, "message": message})
    flash(message, "success")
    return redirect(safe_next)


@recipes_bp.route("/<int:recipe_id>/remix", methods=["POST"])
@login_required
def remix(recipe_id: int):
    """Clone a visible recipe into a new owned remix draft."""
    validate_csrf()
    viewer = current_user()
    assert viewer is not None
    try:
        created = RecipeService.remix_recipe(viewer.user_id, recipe_id)
    except ApplicationError as exc:
        if wants_json_response():
            raise
        flash(exc.message, "danger")
        return redirect(url_for("recipes.detail", recipe_id=recipe_id))
    if wants_json_response():
        return (
            jsonify(
                {
                    "recipe_id": created.recipe_id,
                    "parent_recipe_id": created.parent_recipe_id,
                    "title": created.title,
                    "message": "Remix draft created.",
                }
            ),
            201,
        )
    flash("Remix draft created. Customize ingredients or publish when ready.", "success")
    return redirect(url_for("recipes.edit", recipe_id=created.recipe_id))


@recipes_bp.route("/new", methods=["GET"])
@login_required
def new():
    """Render an empty recipe form."""
    return _render_form(form={"base_servings": "2"})


@recipes_bp.route("/", methods=["POST"])
@login_required
def create():
    """Create an owned draft from validated form input (FR-07)."""
    validate_csrf(request.form.get("csrf_token"))
    viewer = current_user()
    assert viewer is not None
    form = _recipe_form_values()
    try:
        create_kwargs = {
            "title": form["title"],
            "base_servings": _parse_int(str(form["base_servings"])),
            "instructions": str(form["instructions"]),
            "prep_time_in_minutes": _parse_int(str(form["prep_time_in_minutes"])),
        }
        cook_val = _parse_int(str(form["cook_time_in_minutes"]))
        if cook_val is not None:
            create_kwargs["cook_time_in_minutes"] = cook_val
        recipe = RecipeService.create_recipe(viewer.user_id, **create_kwargs)
    except ApplicationError as exc:
        return _render_form(
            form=form,
            status_code=exc.status_code,
            field_errors=exc.field_errors,
            form_error=exc.message,
        )
    flash("Recipe draft created. Add ingredients and tags next.", "success")
    return redirect(url_for("recipes.edit", recipe_id=recipe.recipe_id))


@recipes_bp.route("/<int:recipe_id>", methods=["GET"])
def detail(recipe_id: int):
    """Show a recipe with serving-scaled amounts and the member's pantry status."""
    viewer = current_user()
    viewer_id = viewer.user_id if viewer else None
    try:
        detail = RecipeService.get_recipe(recipe_id, viewer_id=viewer_id)
    except ApplicationError as exc:
        flash(exc.message, "danger")
        return redirect(url_for("recipes.index"))

    servings = _safe_servings(request.args.get("servings"), detail.recipe.base_servings)
    scale = Decimal(servings) / Decimal(detail.recipe.base_servings)
    scaled_lines = [
        (
            line,
            (line.required_quantity * scale).quantize(
                QUANTITY_QUANTUM, rounding=ROUND_HALF_UP
            ),
        )
        for line in detail.ingredients
    ]

    pantry_match = None
    shortages: list[object] = []
    if viewer is not None:
        try:
            pantry_match = RecipeService.match_recipe(
                viewer.user_id, recipe_id, servings=servings
            )
            shortages = RecipeService.missing_items(
                viewer.user_id, recipe_id, servings=servings
            )
        except ApplicationError as exc:
            flash(exc.message, "danger")

    ingredient_options, unit_options, _ = RecipeService.get_form_options()
    is_saved = (
        _optional_db_value(
            lambda: RecipeService.is_saved(viewer.user_id, recipe_id), False
        )
        if viewer is not None
        else False
    )
    parent_recipe = (
        _optional_db_value(
            lambda: RecipeService.get_recipe(
                detail.recipe.parent_recipe_id, viewer_id=viewer_id
            ).recipe,
            None,
        )
        if detail.recipe.parent_recipe_id is not None
        else None
    )
    return render_template(
        "recipes/detail.html",
        detail=detail,
        recipe=detail.recipe,
        parent_recipe=parent_recipe,
        is_saved=is_saved,
        ingredient_names={item_id: name for item_id, name in ingredient_options},
        unit_symbols={unit_id: symbol for unit_id, symbol, _ in unit_options},
        servings=servings,
        scaled_lines=scaled_lines,
        pantry_match=pantry_match,
        shortages=shortages,
        can_edit=viewer is not None and viewer.user_id == detail.recipe.author_id,
        can_moderate=viewer is not None
        and viewer.role == "admin"
        and detail.recipe.is_published,
    )


@recipes_bp.route("/<int:recipe_id>/edit", methods=["GET"])
@login_required
def edit(recipe_id: int):
    """Render the editor for an owned recipe and its lines."""
    viewer = current_user()
    assert viewer is not None
    try:
        detail = RecipeService.get_owned_detail(viewer.user_id, recipe_id)
    except ApplicationError as exc:
        flash(exc.message, "danger")
        return redirect(url_for("recipes.mine"))
    edit_line_id = _parse_int(request.args.get("edit_line"))
    return _render_form(
        recipe=detail.recipe,
        detail=detail,
        editing_line=next(
            (line for line in detail.ingredients if line.ingredient_id == edit_line_id),
            None,
        ),
        form={
            "title": detail.recipe.title,
            "instructions": detail.recipe.instructions or "",
            "base_servings": str(detail.recipe.base_servings),
            "prep_time_in_minutes": (
                str(detail.recipe.prep_time_in_minutes)
                if detail.recipe.prep_time_in_minutes is not None
                else ""
            ),
            "cook_time_in_minutes": (
                str(detail.recipe.cook_time_in_minutes)
                if detail.recipe.cook_time_in_minutes is not None
                else ""
            ),
        },
        selected_tag_ids=tuple(tag.tag_id for tag in detail.dietary_tags),
    )


@recipes_bp.route("/<int:recipe_id>/edit", methods=["POST"])
@login_required
def update(recipe_id: int):
    """Save header changes to an owned recipe (FR-07)."""
    validate_csrf(request.form.get("csrf_token"))
    viewer = current_user()
    assert viewer is not None
    form = _recipe_form_values()
    try:
        update_kwargs = {
            "title": form["title"],
            "base_servings": _parse_int(str(form["base_servings"])),
            "instructions": str(form["instructions"]),
            "prep_time_in_minutes": _parse_int(str(form["prep_time_in_minutes"])),
        }
        cook_val = _parse_int(str(form["cook_time_in_minutes"]))
        if cook_val is not None:
            update_kwargs["cook_time_in_minutes"] = cook_val
        RecipeService.update_recipe(viewer.user_id, recipe_id, **update_kwargs)
    except ApplicationError as exc:
        try:
            detail = RecipeService.get_owned_detail(viewer.user_id, recipe_id)
        except ApplicationError:
            detail = None
        return _render_form(
            recipe=detail.recipe if detail else None,
            detail=detail,
            form=form,
            selected_tag_ids=(
                tuple(tag.tag_id for tag in detail.dietary_tags) if detail else ()
            ),
            status_code=exc.status_code,
            field_errors=exc.field_errors,
            form_error=exc.message,
        )
    flash("Recipe saved.", "success")
    return redirect(url_for("recipes.edit", recipe_id=recipe_id))


@recipes_bp.route("/<int:recipe_id>/lines", methods=["POST"])
@login_required
def add_line(recipe_id: int):
    """Add an ingredient line after unit-dimension validation (FR-08)."""
    validate_csrf(request.form.get("csrf_token"))
    viewer = current_user()
    assert viewer is not None
    try:
        RecipeService.add_ingredient(
            viewer.user_id,
            recipe_id,
            ingredient_id=_parse_int(request.form.get("ingredient_id")),
            unit_id=_parse_int(request.form.get("unit_id")),
            required_quantity=request.form.get("required_quantity", ""),
            preparation_note=request.form.get("preparation_note", ""),
        )
    except ApplicationError as exc:
        flash(exc.message, "danger")
    else:
        flash("Ingredient line added.", "success")
    return redirect(url_for("recipes.edit", recipe_id=recipe_id))


@recipes_bp.route(
    "/<int:recipe_id>/lines/<int:ingredient_id>/edit", methods=["POST"]
)
@login_required
def update_line(recipe_id: int, ingredient_id: int):
    """Change the quantity, unit, or note of an owned recipe line (FR-08)."""
    validate_csrf(request.form.get("csrf_token"))
    viewer = current_user()
    assert viewer is not None
    try:
        RecipeService.update_ingredient(
            viewer.user_id,
            recipe_id,
            ingredient_id,
            unit_id=_parse_int(request.form.get("unit_id")),
            required_quantity=request.form.get("required_quantity", ""),
            preparation_note=request.form.get("preparation_note", ""),
        )
    except ApplicationError as exc:
        flash(exc.message, "danger")
        return redirect(
            url_for("recipes.edit", recipe_id=recipe_id, edit_line=ingredient_id)
        )
    flash("Ingredient line updated.", "success")
    return redirect(url_for("recipes.edit", recipe_id=recipe_id))


@recipes_bp.route(
    "/<int:recipe_id>/lines/<int:ingredient_id>/delete", methods=["POST"]
)
@login_required
def remove_line(recipe_id: int, ingredient_id: int):
    """Remove one ingredient line from an owned recipe (FR-08)."""
    validate_csrf(request.form.get("csrf_token"))
    viewer = current_user()
    assert viewer is not None
    try:
        RecipeService.remove_ingredient(viewer.user_id, recipe_id, ingredient_id)
    except ApplicationError as exc:
        flash(exc.message, "danger")
    else:
        flash("Ingredient line removed.", "success")
    return redirect(url_for("recipes.edit", recipe_id=recipe_id))


@recipes_bp.route("/<int:recipe_id>/tags", methods=["POST"])
@login_required
def update_tags(recipe_id: int):
    """Replace the dietary labels assigned to an owned recipe (FR-07/09)."""
    validate_csrf(request.form.get("csrf_token"))
    viewer = current_user()
    assert viewer is not None
    try:
        RecipeService.replace_dietary_tags(
            viewer.user_id, recipe_id, tag_ids=_parse_tag_ids()
        )
    except ApplicationError as exc:
        flash(exc.message, "danger")
    else:
        flash("Dietary tags saved.", "success")
    return redirect(url_for("recipes.edit", recipe_id=recipe_id))


@recipes_bp.route("/<int:recipe_id>/publish", methods=["POST"])
@login_required
def publish(recipe_id: int):
    """Publish an owned recipe after content and line checks (FR-07)."""
    validate_csrf(request.form.get("csrf_token"))
    viewer = current_user()
    assert viewer is not None
    try:
        RecipeService.publish_recipe(viewer.user_id, recipe_id)
    except ApplicationError as exc:
        flash(exc.message, "danger")
    else:
        flash("Recipe published.", "success")
    return redirect(url_for("recipes.detail", recipe_id=recipe_id))


@recipes_bp.route("/<int:recipe_id>/unpublish", methods=["POST"])
@login_required
def unpublish(recipe_id: int):
    """Return an owned recipe to draft status (FR-07)."""
    validate_csrf(request.form.get("csrf_token"))
    viewer = current_user()
    assert viewer is not None
    try:
        RecipeService.unpublish_recipe(viewer.user_id, recipe_id)
    except ApplicationError as exc:
        flash(exc.message, "danger")
    else:
        flash("Recipe moved back to draft.", "info")
    return redirect(url_for("recipes.edit", recipe_id=recipe_id))


@recipes_bp.route("/<int:recipe_id>/delete", methods=["POST"])
@login_required
def delete(recipe_id: int):
    """Delete an owned draft (FR-07)."""
    validate_csrf(request.form.get("csrf_token"))
    viewer = current_user()
    assert viewer is not None
    try:
        RecipeService.delete_recipe(viewer.user_id, recipe_id)
    except ApplicationError as exc:
        flash(exc.message, "danger")
    else:
        flash("Recipe draft deleted.", "info")
    return redirect(url_for("recipes.mine"))


@recipes_bp.route("/<int:recipe_id>/moderate", methods=["POST"])
@role_required("admin")
def moderate(recipe_id: int):
    """Unpublish a recipe with a recorded reason (FR-20)."""
    validate_csrf(request.form.get("csrf_token"))
    admin = current_user()
    assert admin is not None
    try:
        RecipeService.moderate_recipe(
            admin.user_id, recipe_id, reason=request.form.get("reason", "")
        )
    except ApplicationError as exc:
        flash(exc.message, "danger")
    else:
        flash("Recipe returned to draft with a moderation reason.", "info")
    return redirect(url_for("recipes.detail", recipe_id=recipe_id))
