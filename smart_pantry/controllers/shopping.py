"""Shopping-list and purchase routes. Forms redirect; JSON callers get JSON."""

from __future__ import annotations

from flask import Blueprint, flash, jsonify, redirect, render_template, request, url_for

from smart_pantry.core.errors import ApplicationError, ValidationError, wants_json_response
from smart_pantry.core.security import current_user, login_required, validate_csrf
from smart_pantry.models.shopping import validate_id
from smart_pantry.services.shopping_service import ShoppingService


shopping_bp = Blueprint("shopping", __name__, url_prefix="/shopping-lists")
# Kept apart so that the path can live under /recipes without touching that blueprint.
shortage_bp = Blueprint("shortages", __name__)


def _uid():
    user = current_user()
    assert user is not None
    return user.user_id


def _data():
    if not request.is_json:
        return request.form
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        raise ValidationError("Send a JSON object.")
    return body


def _iso(value):
    return None if value is None else value.isoformat()


def _list_json(shopping_list):
    return {
        "list_id": shopping_list.list_id,
        "title": shopping_list.title,
        "status": shopping_list.status,
        "item_count": shopping_list.item_count,
        "purchased_count": shopping_list.purchased_count,
        "confirmed_count": shopping_list.confirmed_count,
        "created_at": _iso(shopping_list.created_at),
        "updated_at": _iso(shopping_list.updated_at),
    }


def _item_json(item):
    return {
        "ingredient_id": item.ingredient_id,
        "ingredient": item.ingredient_name,
        "quantity": str(item.quantity),
        "unit_id": item.unit_id,
        "unit": item.unit_symbol,
        "state": item.state,
        "purchased_pantry_item_id": item.purchased_pantry_item_id,
        "source_recipe_id": item.source_recipe_id,
        "source_recipe": item.source_recipe_title,
        "created_at": _iso(item.created_at),
        "updated_at": _iso(item.updated_at),
    }


def _run(action, *, back, message, status=200):
    """Run one mutation. action() returns (target URL, JSON payload, optional status)."""
    validate_csrf()
    if wants_json_response():
        result = action()
        return jsonify(result[1]), (result[2] if len(result) > 2 else status)
    try:
        target, payload = action()[:2]
    except ApplicationError as exc:
        if exc.status_code in (401, 403, 404):
            raise
        flash(exc.message, "danger")
        return redirect(back)
    flash(payload.get("message", message), "success")
    return redirect(target)


def _show_url(list_id):
    return url_for("shopping.show", list_id=list_id)


@shopping_bp.get("")
@login_required
def index():
    status = request.args.get("status", "open")
    lists = ShoppingService.list_lists(_uid(), status)
    if wants_json_response():
        return jsonify({"lists": [_list_json(entry) for entry in lists]})
    return render_template(
        "shopping/index.html",
        lists=lists,
        status=status,
        recipes=ShoppingService.form_choices(_uid())["recipes"],
    )


@shopping_bp.post("")
@login_required
def create():
    def action():
        list_id = ShoppingService.create_list(_uid(), _data().get("title"))
        return _show_url(list_id), {"list_id": list_id}

    return _run(action, back=url_for("shopping.index"), message="List created.", status=201)


@shopping_bp.get("/<int:list_id>")
@login_required
def show(list_id):
    shopping_list, items = ShoppingService.get_list(_uid(), list_id)
    if wants_json_response():
        return jsonify(
            {**_list_json(shopping_list), "items": [_item_json(item) for item in items]}
        )
    return render_template(
        "shopping/show.html",
        shopping_list=shopping_list,
        items=items,
        **ShoppingService.form_choices(_uid()),
    )


@shopping_bp.post("/<int:list_id>/rename")
@login_required
def rename(list_id):
    def action():
        ShoppingService.rename_list(_uid(), list_id, _data().get("title"))
        return _show_url(list_id), {"list_id": list_id}

    return _run(action, back=_show_url(list_id), message="List renamed.")


@shopping_bp.post("/<int:list_id>/status")
@login_required
def set_status(list_id):
    def action():
        status = _data().get("status")
        ShoppingService.set_status(_uid(), list_id, status)
        return _show_url(list_id), {"list_id": list_id, "status": status}

    return _run(action, back=_show_url(list_id), message="List status updated.")


@shopping_bp.post("/<int:list_id>/delete")
@login_required
def delete(list_id):
    def action():
        ShoppingService.delete_list(_uid(), list_id)
        return url_for("shopping.index"), {"list_id": list_id}

    return _run(action, back=_show_url(list_id), message="List deleted. Pantry food was kept.")


@shopping_bp.post("/<int:list_id>/items")
@login_required
def add_item(list_id):
    def action():
        data = _data()
        ShoppingService.add_item(
            _uid(),
            list_id,
            ingredient_id=data.get("ingredient_id"),
            unit_id=data.get("unit_id"),
            quantity=data.get("quantity"),
        )
        return _show_url(list_id), {"list_id": list_id}

    return _run(action, back=_show_url(list_id), message="Item added.", status=201)


@shopping_bp.post("/<int:list_id>/items/<int:ingredient_id>/edit")
@login_required
def edit_item(list_id, ingredient_id):
    def action():
        data = _data()
        ShoppingService.edit_item(
            _uid(),
            list_id,
            ingredient_id,
            unit_id=data.get("unit_id"),
            quantity=data.get("quantity"),
        )
        return _show_url(list_id), {"ingredient_id": ingredient_id}

    return _run(action, back=_show_url(list_id), message="Item updated.")


@shopping_bp.post("/<int:list_id>/items/<int:ingredient_id>/mark")
@login_required
def mark_item(list_id, ingredient_id):
    def action():
        ShoppingService.mark_item(
            _uid(), list_id, ingredient_id, _data().get("is_purchased")
        )
        return _show_url(list_id), {"ingredient_id": ingredient_id}

    return _run(action, back=_show_url(list_id), message="Item updated.")


@shopping_bp.post("/<int:list_id>/items/<int:ingredient_id>/delete")
@login_required
def remove_item(list_id, ingredient_id):
    def action():
        ShoppingService.remove_item(_uid(), list_id, ingredient_id)
        return _show_url(list_id), {"ingredient_id": ingredient_id}

    return _run(action, back=_show_url(list_id), message="Item removed.")


@shopping_bp.post("/<int:list_id>/items/<int:ingredient_id>/confirm")
@login_required
def confirm(list_id, ingredient_id):
    def action():
        data = _data()
        result = ShoppingService.confirm_purchase(
            _uid(),
            list_id,
            ingredient_id,
            storage_location=data.get("storage_location"),
            expiration_date=data.get("expiration_date"),
        )
        payload = {
            "pantry_item_id": result.pantry_item_id,
            "created": result.created,
            "message": (
                "Added to your pantry."
                if result.created
                else "Already in your pantry. Nothing was added twice."
            ),
        }
        return _show_url(list_id), payload, 201 if result.created else 200

    return _run(action, back=_show_url(list_id), message="Added to your pantry.")


@shopping_bp.get("/recipe-shortages")
@login_required
def choose_recipe():
    """Turn the recipe form into the shortage page's address."""
    recipe_id = validate_id(request.args.get("recipe_id"), "recipe_id")
    return redirect(
        url_for(
            "shopping.shortages",
            recipe_id=recipe_id,
            servings=request.args.get("servings"),
            list_id=request.args.get("list_id") or None,
        )
    )


@shopping_bp.get("/recipe-shortages/<int:recipe_id>")
@login_required
def shortages(recipe_id):
    """Show required, available, and missing amounts before anything is saved."""
    servings = request.args.get("servings", "1")
    title, needs = ShoppingService.recipe_needs(_uid(), recipe_id, servings)
    if wants_json_response():
        return jsonify(
            {
                "recipe": title,
                "lines": [
                    {
                        "ingredient_id": n.ingredient_id,
                        "ingredient": n.ingredient_name,
                        "unit": n.unit_symbol,
                        "required": str(n.required),
                        "available": str(n.available),
                        "missing": str(n.missing),
                    }
                    for n in needs
                ],
            }
        )
    return render_template(
        "shopping/shortages.html",
        recipe_id=recipe_id,
        recipe_title=title,
        servings=servings,
        needs=needs,
        lists=ShoppingService.list_lists(_uid()),
        selected=request.args.get("list_id"),
    )


@shortage_bp.post("/recipes/<int:recipe_id>/shortages")
@login_required
def add_shortages(recipe_id):
    """Documented route: add the missing amounts to a new or existing list."""
    form = {} if request.is_json else request.form
    back = url_for(
        "shopping.shortages", recipe_id=recipe_id, servings=form.get("servings") or "1"
    )

    def action():
        data = _data()
        target = data.get("list_id")
        list_id, missing = ShoppingService.add_recipe_shortages(
            _uid(),
            recipe_id=recipe_id,
            servings=data.get("servings"),
            list_id=None if target in (None, "") else validate_id(target, "list_id"),
        )
        payload = {
            "list_id": list_id,
            "shortages": [
                {
                    "ingredient_id": need.ingredient_id,
                    "ingredient": need.ingredient_name,
                    "quantity": str(need.missing),
                    "unit": need.unit_symbol,
                }
                for need in missing
            ],
            "message": (
                f"Added {len(missing)} missing ingredient(s)."
                if missing
                else "You already have everything for this recipe."
            ),
        }
        return (back if list_id is None else _show_url(list_id)), payload

    return _run(action, back=back, message="Shortages added.")
