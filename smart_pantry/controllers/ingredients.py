"""Flask blueprint for canonical ingredient and unit catalog (FR-04, WBS-4.1)."""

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
from smart_pantry.core.security import current_user, role_required, validate_csrf
from smart_pantry.models.pantry import (
    ALLOWED_MEASUREMENT_TYPES,
    IngredientCommand,
    UnitCommand,
    format_quantity,
)
from smart_pantry.services.catalog_service import CatalogService


ingredients_bp = Blueprint("ingredients", __name__, url_prefix="/ingredients")


def _catalog_service() -> CatalogService:
    service = current_app.extensions.get("catalog_service")
    if service is None:
        service = CatalogService()
    return service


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


@ingredients_bp.route("", methods=["GET"])
def index():
    """Publicly browse and search canonical ingredients (Guest, Member, Admin)."""
    service = _catalog_service()
    page_result = service.search_ingredients(
        query=request.args.get("q"),
        category=request.args.get("category"),
        measurement_type=request.args.get("measurement_type"),
        sort=request.args.get("sort", "name_asc"),
        page=_parse_page(request.args.get("page")),
    )

    if wants_json_response():
        return jsonify(
            {
                "items": [item.to_dict() for item in page_result.items],
                "total": page_result.total,
                "page": page_result.page,
                "per_page": page_result.per_page,
                "total_pages": page_result.total_pages,
                "categories": page_result.categories,
            }
        )

    return render_template(
        "ingredients/index.html",
        page_result=page_result,
        measurement_types=ALLOWED_MEASUREMENT_TYPES,
    )


@ingredients_bp.route("/<int:ingredient_id>", methods=["GET"])
def detail(ingredient_id: int):
    """Publicly inspect one canonical ingredient and its compatible units."""
    service = _catalog_service()
    info = service.get_ingredient_detail(ingredient_id)

    if wants_json_response():
        return jsonify(
            {
                "ingredient": info.ingredient.to_dict(),
                "compatible_units": [u.to_dict() for u in info.compatible_units],
                "reference_count": info.references.total,
            }
        )

    return render_template(
        "ingredients/detail.html",
        detail=info,
        format_quantity=format_quantity,
    )


@ingredients_bp.route("/new", methods=["GET", "POST"])
@role_required("admin")
def create():
    """Create a canonical ingredient (Admin only)."""
    service = _catalog_service()
    units = service.list_units()

    if request.method == "GET":
        return render_template(
            "ingredients/form.html",
            mode="create",
            ingredient=None,
            units=units,
            form_data={"name": "", "category": "", "default_unit_id": ""},
            field_errors={},
        )

    validate_csrf()
    payload = _request_payload()
    try:
        command = IngredientCommand.from_mapping(payload)
        user = current_user()
        created = service.create_ingredient(
            command, created_by=user.user_id if user else None
        )
    except (ValidationError, ConflictError) as exc:
        if wants_json_response():
            raise
        return (
            render_template(
                "ingredients/form.html",
                mode="create",
                ingredient=None,
                units=units,
                form_data={
                    "name": str(payload.get("name") or ""),
                    "category": str(payload.get("category") or ""),
                    "default_unit_id": str(payload.get("default_unit_id") or ""),
                },
                field_errors=exc.field_errors,
                form_error=exc.message,
            ),
            exc.status_code,
        )

    if wants_json_response():
        return jsonify({"ingredient": created.to_dict()}), 201

    flash(f'Ingredient "{created.name}" added to the catalog.', "success")
    return redirect(url_for("ingredients.detail", ingredient_id=created.ingredient_id))


@ingredients_bp.route("/<int:ingredient_id>/edit", methods=["GET", "POST"])
@role_required("admin")
def edit(ingredient_id: int):
    """Edit an existing canonical ingredient (Admin only)."""
    service = _catalog_service()
    info = service.get_ingredient_detail(ingredient_id)
    units = service.list_units()

    if request.method == "GET":
        return render_template(
            "ingredients/form.html",
            mode="edit",
            ingredient=info.ingredient,
            references=info.references,
            units=units,
            form_data={
                "name": info.ingredient.name,
                "category": info.ingredient.category,
                "default_unit_id": str(info.ingredient.default_unit_id),
            },
            field_errors={},
        )

    validate_csrf()
    payload = _request_payload()
    try:
        command = IngredientCommand.from_mapping(payload)
        updated = service.update_ingredient(ingredient_id, command)
    except (ValidationError, ConflictError) as exc:
        if wants_json_response():
            raise
        return (
            render_template(
                "ingredients/form.html",
                mode="edit",
                ingredient=info.ingredient,
                references=info.references,
                units=units,
                form_data={
                    "name": str(payload.get("name") or ""),
                    "category": str(payload.get("category") or ""),
                    "default_unit_id": str(payload.get("default_unit_id") or ""),
                },
                field_errors=exc.field_errors,
                form_error=exc.message,
            ),
            exc.status_code,
        )

    if wants_json_response():
        return jsonify({"ingredient": updated.to_dict()}), 200

    flash(f'Ingredient "{updated.name}" updated.', "success")
    return redirect(url_for("ingredients.detail", ingredient_id=updated.ingredient_id))


@ingredients_bp.route("/<int:ingredient_id>/delete", methods=["POST"])
@role_required("admin")
def delete(ingredient_id: int):
    """Delete an unreferenced canonical ingredient (Admin only)."""
    validate_csrf()
    service = _catalog_service()
    try:
        service.delete_ingredient(ingredient_id)
    except ConflictError as exc:
        if wants_json_response():
            raise
        flash(exc.message, "danger")
        return redirect(url_for("ingredients.detail", ingredient_id=ingredient_id))

    if wants_json_response():
        return jsonify({"deleted": True, "ingredient_id": ingredient_id}), 200

    flash("Ingredient deleted from the catalog.", "success")
    return redirect(url_for("ingredients.index"))


@ingredients_bp.route("/units", methods=["GET"])
def units_index():
    """Publicly list measurement units and conversion multipliers."""
    service = _catalog_service()
    measurement_type = (request.args.get("measurement_type") or "").strip().lower()
    if measurement_type and measurement_type not in ALLOWED_MEASUREMENT_TYPES:
        measurement_type = ""
    units = service.list_units(measurement_type=measurement_type or None)

    if wants_json_response():
        return jsonify({"units": [unit.to_dict() for unit in units]})

    return render_template(
        "ingredients/units.html",
        units=units,
        selected_type=measurement_type,
        measurement_types=ALLOWED_MEASUREMENT_TYPES,
        format_quantity=format_quantity,
    )


@ingredients_bp.route("/units/new", methods=["GET", "POST"])
@role_required("admin")
def create_unit():
    """Create a measurement unit (Admin only)."""
    service = _catalog_service()

    if request.method == "GET":
        return render_template(
            "ingredients/unit_form.html",
            mode="create",
            unit=None,
            measurement_types=ALLOWED_MEASUREMENT_TYPES,
            form_data={
                "symbol": "",
                "full_name": "",
                "measurement_type": "mass",
                "base_multiplier": "",
            },
            field_errors={},
        )

    validate_csrf()
    payload = _request_payload()
    try:
        command = UnitCommand.from_mapping(payload)
        created = service.create_unit(command)
    except (ValidationError, ConflictError) as exc:
        if wants_json_response():
            raise
        return (
            render_template(
                "ingredients/unit_form.html",
                mode="create",
                unit=None,
                measurement_types=ALLOWED_MEASUREMENT_TYPES,
                form_data={
                    "symbol": str(payload.get("symbol") or ""),
                    "full_name": str(payload.get("full_name") or ""),
                    "measurement_type": str(payload.get("measurement_type") or ""),
                    "base_multiplier": str(payload.get("base_multiplier") or ""),
                },
                field_errors=exc.field_errors,
                form_error=exc.message,
            ),
            exc.status_code,
        )

    if wants_json_response():
        return jsonify({"unit": created.to_dict()}), 201

    flash(f'Measurement unit "{created.full_name} ({created.symbol})" added.', "success")
    return redirect(url_for("ingredients.units_index"))


@ingredients_bp.route("/units/<int:unit_id>/edit", methods=["GET", "POST"])
@role_required("admin")
def edit_unit(unit_id: int):
    """Edit a measurement unit (Admin only)."""
    service = _catalog_service()
    unit = service.get_unit(unit_id)
    refs = service.get_unit_references(unit_id)

    if request.method == "GET":
        return render_template(
            "ingredients/unit_form.html",
            mode="edit",
            unit=unit,
            references=refs,
            measurement_types=ALLOWED_MEASUREMENT_TYPES,
            form_data={
                "symbol": unit.symbol,
                "full_name": unit.full_name,
                "measurement_type": unit.measurement_type,
                "base_multiplier": format_quantity(unit.base_multiplier),
            },
            field_errors={},
        )

    validate_csrf()
    payload = _request_payload()
    try:
        command = UnitCommand.from_mapping(payload)
        updated = service.update_unit(unit_id, command)
    except (ValidationError, ConflictError) as exc:
        if wants_json_response():
            raise
        return (
            render_template(
                "ingredients/unit_form.html",
                mode="edit",
                unit=unit,
                references=refs,
                measurement_types=ALLOWED_MEASUREMENT_TYPES,
                form_data={
                    "symbol": str(payload.get("symbol") or ""),
                    "full_name": str(payload.get("full_name") or ""),
                    "measurement_type": str(payload.get("measurement_type") or ""),
                    "base_multiplier": str(payload.get("base_multiplier") or ""),
                },
                field_errors=exc.field_errors,
                form_error=exc.message,
            ),
            exc.status_code,
        )

    if wants_json_response():
        return jsonify({"unit": updated.to_dict()}), 200

    flash(f'Measurement unit "{updated.full_name}" updated.', "success")
    return redirect(url_for("ingredients.units_index"))


@ingredients_bp.route("/units/<int:unit_id>/delete", methods=["POST"])
@role_required("admin")
def delete_unit(unit_id: int):
    """Delete an unreferenced measurement unit (Admin only)."""
    validate_csrf()
    service = _catalog_service()
    try:
        service.delete_unit(unit_id)
    except ConflictError as exc:
        if wants_json_response():
            raise
        flash(exc.message, "danger")
        return redirect(url_for("ingredients.units_index"))

    if wants_json_response():
        return jsonify({"deleted": True, "unit_id": unit_id}), 200

    flash("Measurement unit deleted.", "success")
    return redirect(url_for("ingredients.units_index"))
