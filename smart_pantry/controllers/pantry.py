"""Flask blueprint for owner-scoped pantry-lot CRUD (FR-05, WBS-4.2)."""

from __future__ import annotations

from flask import (
    Blueprint,
    current_app,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    url_for,
)

from smart_pantry.core.errors import ConflictError, ValidationError, wants_json_response
from smart_pantry.core.security import current_user, login_required, validate_csrf
from smart_pantry.models.pantry import LOT_STATUSES, PantryLotCommand, format_quantity
from smart_pantry.services.catalog_service import CatalogService
from smart_pantry.services.pantry_service import PantryService


pantry_bp = Blueprint("pantry", __name__, url_prefix="/pantry")


def _pantry_service() -> PantryService:
    service = current_app.extensions.get("pantry_service")
    if service is None:
        service = PantryService()
    return service


def _catalog_service() -> CatalogService:
    service = current_app.extensions.get("catalog_service")
    if service is None:
        service = CatalogService()
    return service


def _parse_optional_int(raw: str | None) -> int | None:
    if not raw or not raw.strip():
        return None
    try:
        value = int(raw.strip())
    except ValueError:
        return None
    return value if value > 0 else None


def _parse_page(raw: str | None) -> int:
    try:
        value = int(raw or "1")
    except ValueError:
        return 1
    return max(1, value)


def _request_payload() -> dict[str, object]:
    if request.is_json:
        body = request.get_json(silent=True)
        return body if isinstance(body, dict) else {}
    return dict(request.form)


@pantry_bp.route("", methods=["GET"])
@login_required
def index():
    """Display and filter the authenticated user's pantry lots."""
    user = current_user()
    assert user is not None

    service = _pantry_service()
    catalog = _catalog_service()
    page_result = service.list_lots(
        user.user_id,
        ingredient_id=_parse_optional_int(request.args.get("ingredient_id")),
        query=request.args.get("q"),
        location=request.args.get("location"),
        status=request.args.get("status"),
        sort=request.args.get("sort", "expiry_asc"),
        page=_parse_page(request.args.get("page")),
    )

    if wants_json_response():
        return jsonify(
            {
                "lots": [lot.to_dict() for lot in page_result.lots],
                "total": page_result.total,
                "page": page_result.page,
                "per_page": page_result.per_page,
                "total_pages": page_result.total_pages,
                "locations": page_result.locations,
                "expiry_alert_days": page_result.expiry_alert_days,
            }
        )

    ingredients = catalog.list_ingredients_for_selection()
    return render_template(
        "pantry/index.html",
        page_result=page_result,
        ingredients=ingredients,
        statuses=LOT_STATUSES,
        format_quantity=format_quantity,
    )


@pantry_bp.route("/new", methods=["GET", "POST"])
@login_required
def create():
    """Add a new physical pantry lot for the authenticated user."""
    user = current_user()
    assert user is not None

    service = _pantry_service()
    catalog = _catalog_service()
    ingredients = catalog.list_ingredients_for_selection()
    units = catalog.list_units()

    if request.method == "GET":
        preselected_ingredient = request.args.get("ingredient_id", "")
        preselected_unit = ""
        for item in ingredients:
            if str(item.ingredient_id) == preselected_ingredient:
                preselected_unit = str(item.default_unit_id)
                break
        return render_template(
            "pantry/form.html",
            mode="create",
            lot=None,
            ingredients=ingredients,
            units=units,
            form_data={
                "ingredient_id": preselected_ingredient,
                "unit_id": preselected_unit,
                "initial_quantity": "",
                "remaining_quantity": "",
                "storage_location": "Pantry",
                "expiration_date": "",
            },
            field_errors={},
        )

    validate_csrf()
    payload = _request_payload()
    try:
        command = PantryLotCommand.from_mapping(payload, default_remaining_to_initial=True)
        created = service.add_lot(user.user_id, command)
    except (ValidationError, ConflictError) as exc:
        if wants_json_response():
            raise
        return (
            render_template(
                "pantry/form.html",
                mode="create",
                lot=None,
                ingredients=ingredients,
                units=units,
                form_data={
                    "ingredient_id": str(payload.get("ingredient_id") or ""),
                    "unit_id": str(payload.get("unit_id") or ""),
                    "initial_quantity": str(payload.get("initial_quantity") or ""),
                    "remaining_quantity": str(payload.get("remaining_quantity") or ""),
                    "storage_location": str(payload.get("storage_location") or ""),
                    "expiration_date": str(payload.get("expiration_date") or ""),
                },
                field_errors=exc.field_errors,
                form_error=exc.message,
            ),
            exc.status_code,
        )

    if wants_json_response():
        return jsonify({"lot": created.to_dict()}), 201

    flash(f'Added pantry lot for "{created.ingredient_name}".', "success")
    return redirect(url_for("pantry.index"))


@pantry_bp.route("/<int:pantry_item_id>/edit", methods=["GET", "POST"])
@login_required
def edit(pantry_item_id: int):
    """Edit an owned pantry lot."""
    user = current_user()
    assert user is not None

    service = _pantry_service()
    catalog = _catalog_service()
    lot = service.get_lot(user.user_id, pantry_item_id)
    ingredients = catalog.list_ingredients_for_selection()
    units = catalog.list_units()

    if request.method == "GET":
        return render_template(
            "pantry/form.html",
            mode="edit",
            lot=lot,
            ingredients=ingredients,
            units=units,
            form_data={
                "ingredient_id": str(lot.ingredient_id),
                "unit_id": str(lot.unit_id),
                "initial_quantity": format_quantity(lot.initial_quantity),
                "remaining_quantity": format_quantity(lot.remaining_quantity),
                "storage_location": lot.storage_location,
                "expiration_date": (
                    lot.expiration_date.isoformat() if lot.expiration_date else ""
                ),
            },
            field_errors={},
        )

    validate_csrf()
    payload = _request_payload()
    try:
        command = PantryLotCommand.from_mapping(payload, default_remaining_to_initial=False)
        updated = service.edit_lot(user.user_id, pantry_item_id, command)
    except (ValidationError, ConflictError) as exc:
        if wants_json_response():
            raise
        return (
            render_template(
                "pantry/form.html",
                mode="edit",
                lot=lot,
                ingredients=ingredients,
                units=units,
                form_data={
                    "ingredient_id": str(payload.get("ingredient_id") or ""),
                    "unit_id": str(payload.get("unit_id") or ""),
                    "initial_quantity": str(payload.get("initial_quantity") or ""),
                    "remaining_quantity": str(payload.get("remaining_quantity") or ""),
                    "storage_location": str(payload.get("storage_location") or ""),
                    "expiration_date": str(payload.get("expiration_date") or ""),
                },
                field_errors=exc.field_errors,
                form_error=exc.message,
            ),
            exc.status_code,
        )

    if wants_json_response():
        return jsonify({"lot": updated.to_dict()}), 200

    flash(f'Updated pantry lot for "{updated.ingredient_name}".', "success")
    return redirect(url_for("pantry.index"))


@pantry_bp.route("/<int:pantry_item_id>/delete", methods=["POST"])
@login_required
def delete(pantry_item_id: int):
    """Delete an owned empty, unreferenced pantry lot."""
    user = current_user()
    assert user is not None

    validate_csrf()
    service = _pantry_service()
    try:
        service.delete_lot(user.user_id, pantry_item_id)
    except ConflictError as exc:
        if wants_json_response():
            raise
        flash(exc.message, "danger")
        return redirect(url_for("pantry.index"))

    if wants_json_response():
        return jsonify({"deleted": True, "pantry_item_id": pantry_item_id}), 200

    flash("Depleted pantry lot deleted.", "success")
    return redirect(url_for("pantry.index"))
