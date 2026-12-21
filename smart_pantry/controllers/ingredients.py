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

from urllib.parse import urlsplit

from smart_pantry.core.errors import ConflictError, ValidationError, wants_json_response
from smart_pantry.core.security import (
    current_user,
    login_required,
    role_required,
    validate_csrf,
)
from smart_pantry.models.pantry import (
    ALLOWED_ALLERGEN_RELATIONS,
    ALLOWED_MEASUREMENT_TYPES,
    ALLOWED_STORAGE_LOCATION_TYPES,
    Ingredient,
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


def _parse_optional_int_arg(raw: str | None) -> int | None:
    if not raw:
        return None
    try:
        value = int(str(raw).strip())
    except ValueError:
        return None
    return value if value > 0 else None


def _request_payload() -> dict[str, object]:
    if request.is_json:
        body = request.get_json(silent=True)
        return body if isinstance(body, dict) else {}
    return dict(request.form)


def _parse_allergen_selection(
    payload: dict[str, object],
) -> tuple[list[tuple[int, str]] | None, dict[int, str]]:
    if request.is_json:
        if "allergens" in payload and isinstance(payload["allergens"], list):
            pairs: list[tuple[int, str]] = []
            selected: dict[int, str] = {}
            for entry in payload["allergens"]:
                if isinstance(entry, dict) and entry.get("allergen_id"):
                    try:
                        aid = int(entry["allergen_id"])
                    except (TypeError, ValueError):
                        continue
                    rel = str(entry.get("relation_type") or "contains").lower()
                    if rel not in ALLOWED_ALLERGEN_RELATIONS:
                        rel = "contains"
                    pairs.append((aid, rel))
                    selected[aid] = rel
            return pairs, selected
        if "allergen_ids" in payload and isinstance(payload["allergen_ids"], list):
            pairs = []
            selected = {}
            for raw_id in payload["allergen_ids"]:
                try:
                    aid = int(raw_id)
                except (TypeError, ValueError):
                    continue
                if aid > 0:
                    pairs.append((aid, "contains"))
                    selected[aid] = "contains"
            return pairs, selected
        return None, {}

    raw_ids = request.form.getlist("allergen_ids")
    pairs = []
    selected = {}
    for raw_id in raw_ids:
        try:
            aid = int(raw_id)
        except ValueError:
            continue
        if aid <= 0:
            continue
        rel = str(request.form.get(f"allergen_relation_{aid}") or "contains").lower()
        if rel not in ALLOWED_ALLERGEN_RELATIONS:
            rel = "contains"
        pairs.append((aid, rel))
        selected[aid] = rel
    return pairs, selected


def _parse_dietary_tag_selection(
    payload: dict[str, object],
) -> tuple[list[int] | None, set[int]]:
    if request.is_json:
        if "dietary_tag_ids" not in payload:
            return None, set()
        raw_list = payload.get("dietary_tag_ids")
        if not isinstance(raw_list, list):
            return [], set()
    else:
        raw_list = request.form.getlist("dietary_tag_ids")

    tag_ids: list[int] = []
    for raw_id in raw_list:
        try:
            tid = int(raw_id)
        except (TypeError, ValueError):
            continue
        if tid > 0:
            tag_ids.append(tid)
    return tag_ids, set(tag_ids)


def _ingredient_form_data(
    payload: dict[str, object] | None = None,
    ingredient: Ingredient | None = None,
) -> dict[str, object]:
    if payload is not None:
        return {
            "name": str(payload.get("name") or ""),
            "category": str(payload.get("category") or ""),
            "default_unit_id": str(payload.get("default_unit_id") or ""),
            "description": str(payload.get("description") or ""),
            "barcode": str(payload.get("barcode") or ""),
            "brand": str(payload.get("brand") or ""),
            "default_storage_type": str(payload.get("default_storage_type") or ""),
            "default_shelf_life_days": str(payload.get("default_shelf_life_days") or ""),
            "is_perishable": bool(
                str(payload.get("is_perishable") or "").lower()
                in {"1", "true", "yes", "on"}
            ),
            "is_verified": bool(
                str(payload.get("is_verified") or "").lower()
                in {"1", "true", "yes", "on"}
            ),
            "calories_kcal": str(payload.get("calories_kcal") or ""),
            "protein_g": str(payload.get("protein_g") or ""),
            "carbohydrate_g": str(payload.get("carbohydrate_g") or ""),
            "fat_g": str(payload.get("fat_g") or ""),
            "nutrition_basis_quantity": str(
                payload.get("nutrition_basis_quantity") or ""
            ),
        }
    if ingredient is not None:
        return {
            "name": ingredient.name,
            "category": ingredient.category,
            "default_unit_id": str(ingredient.default_unit_id),
            "description": ingredient.description or "",
            "barcode": ingredient.barcode or "",
            "brand": ingredient.brand or "",
            "default_storage_type": ingredient.default_storage_type or "",
            "default_shelf_life_days": (
                str(ingredient.default_shelf_life_days)
                if ingredient.default_shelf_life_days is not None
                else ""
            ),
            "is_perishable": ingredient.is_perishable,
            "is_verified": ingredient.is_verified,
            "calories_kcal": (
                format_quantity(ingredient.calories_kcal)
                if ingredient.calories_kcal is not None
                else ""
            ),
            "protein_g": (
                format_quantity(ingredient.protein_g)
                if ingredient.protein_g is not None
                else ""
            ),
            "carbohydrate_g": (
                format_quantity(ingredient.carbohydrate_g)
                if ingredient.carbohydrate_g is not None
                else ""
            ),
            "fat_g": (
                format_quantity(ingredient.fat_g)
                if ingredient.fat_g is not None
                else ""
            ),
            "nutrition_basis_quantity": (
                format_quantity(ingredient.nutrition_basis_quantity)
                if ingredient.nutrition_basis_quantity is not None
                else ""
            ),
        }
    return {
        "name": "",
        "category": "",
        "default_unit_id": "",
        "description": "",
        "barcode": "",
        "brand": "",
        "default_storage_type": "",
        "default_shelf_life_days": "",
        "is_perishable": False,
        "is_verified": False,
        "calories_kcal": "",
        "protein_g": "",
        "carbohydrate_g": "",
        "fat_g": "",
        "nutrition_basis_quantity": "",
    }


@ingredients_bp.route("", methods=["GET"])
def index():
    """Publicly browse and search canonical ingredients (Guest, Member, Admin)."""
    service = _catalog_service()
    exclude_allergen_id = _parse_optional_int_arg(
        request.args.get("exclude_allergen_id")
    )
    dietary_tag_id = _parse_optional_int_arg(request.args.get("dietary_tag_id"))
    page_result = service.search_ingredients(
        query=request.args.get("q"),
        category=request.args.get("category"),
        measurement_type=request.args.get("measurement_type"),
        exclude_allergen_id=exclude_allergen_id,
        dietary_tag_id=dietary_tag_id,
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
                "exclude_allergen_id": page_result.exclude_allergen_id,
                "dietary_tag_id": page_result.dietary_tag_id,
            }
        )

    return render_template(
        "ingredients/index.html",
        page_result=page_result,
        measurement_types=ALLOWED_MEASUREMENT_TYPES,
        allergens=service.list_allergens(),
        dietary_tags=service.list_dietary_tags(),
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
                "allergens": [a.to_dict() for a in info.allergens],
                "dietary_tags": [t.to_dict() for t in info.dietary_tags],
            }
        )

    return render_template(
        "ingredients/detail.html",
        detail=info,
        format_quantity=format_quantity,
    )


def _safe_next_url(raw: str | None) -> str | None:
    if not raw:
        return None
    candidate = raw.strip()
    if not candidate.startswith("/") or candidate.startswith("//") or "\\" in candidate:
        return None
    parsed = urlsplit(candidate)
    if parsed.scheme or parsed.netloc:
        return None
    return candidate


def _handle_create_ingredient(*, mode: str):
    """Shared handler for admin canonical creation and member custom submissions."""
    service = _catalog_service()
    units = service.list_units()
    allergens = service.list_allergens()
    dietary_tags = service.list_dietary_tags()

    raw_next = request.args.get("next") if request.method == "GET" else request.form.get("next")
    next_url = _safe_next_url(raw_next)

    if request.method == "GET":
        initial_data = _ingredient_form_data()
        prefill_name = (request.args.get("name") or "").strip()
        if prefill_name:
            initial_data["name"] = prefill_name[:120]
        return render_template(
            "ingredients/form.html",
            mode=mode,
            ingredient=None,
            units=units,
            allergens=allergens,
            dietary_tags=dietary_tags,
            storage_types=ALLOWED_STORAGE_LOCATION_TYPES,
            selected_allergens={},
            selected_tag_ids=set(),
            form_data=initial_data,
            field_errors={},
            next_url=next_url,
        )

    validate_csrf()
    payload = _request_payload()
    allergen_pairs, selected_allergens = _parse_allergen_selection(payload)
    dietary_tag_ids, selected_tag_ids = _parse_dietary_tag_selection(payload)
    try:
        command = IngredientCommand.from_mapping(payload)
        user = current_user()
        created = service.create_ingredient(
            command,
            created_by=user.user_id if user else None,
            verified_by=(user.user_id if (user and mode == "create") else None),
            allergen_relations=allergen_pairs,
            dietary_tag_ids=dietary_tag_ids,
        )
    except (ValidationError, ConflictError) as exc:
        if wants_json_response():
            raise
        return (
            render_template(
                "ingredients/form.html",
                mode=mode,
                ingredient=None,
                units=units,
                allergens=allergens,
                dietary_tags=dietary_tags,
                storage_types=ALLOWED_STORAGE_LOCATION_TYPES,
                selected_allergens=selected_allergens,
                selected_tag_ids=selected_tag_ids,
                form_data=_ingredient_form_data(payload=payload),
                field_errors=exc.field_errors,
                form_error=exc.message,
                next_url=next_url,
            ),
            exc.status_code,
        )

    if wants_json_response():
        return jsonify({"ingredient": created.to_dict()}), 201

    if mode == "custom":
        flash(
            f'Custom ingredient "{created.name}" added and ready to use.',
            "success",
        )
    else:
        flash(f'Ingredient "{created.name}" added to the catalog.', "success")

    if next_url == url_for("pantry.create"):
        return redirect(url_for("pantry.create", ingredient_id=created.ingredient_id))
    if next_url:
        return redirect(next_url)
    return redirect(url_for("ingredients.detail", ingredient_id=created.ingredient_id))


@ingredients_bp.route("/custom", methods=["GET", "POST"])
@login_required
def create_custom():
    """Let any signed-in member add a custom ingredient (unverified until admin review)."""
    return _handle_create_ingredient(mode="custom")


@ingredients_bp.route("/new", methods=["GET", "POST"])
@role_required("admin")
def create():
    """Create a canonical ingredient (Admin only)."""
    return _handle_create_ingredient(mode="create")


@ingredients_bp.route("/<int:ingredient_id>/edit", methods=["GET", "POST"])
@role_required("admin")
def edit(ingredient_id: int):
    """Edit an existing canonical ingredient (Admin only)."""
    service = _catalog_service()
    info = service.get_ingredient_detail(ingredient_id)
    units = service.list_units()
    allergens = service.list_allergens()
    dietary_tags = service.list_dietary_tags()

    if request.method == "GET":
        return render_template(
            "ingredients/form.html",
            mode="edit",
            ingredient=info.ingredient,
            references=info.references,
            units=units,
            allergens=allergens,
            dietary_tags=dietary_tags,
            storage_types=ALLOWED_STORAGE_LOCATION_TYPES,
            selected_allergens={
                a.allergen_id: a.relation_type for a in info.allergens
            },
            selected_tag_ids={t.tag_id for t in info.dietary_tags},
            form_data=_ingredient_form_data(ingredient=info.ingredient),
            field_errors={},
        )

    validate_csrf()
    payload = _request_payload()
    allergen_pairs, selected_allergens = _parse_allergen_selection(payload)
    dietary_tag_ids, selected_tag_ids = _parse_dietary_tag_selection(payload)
    try:
        command = IngredientCommand.from_mapping(payload)
        user = current_user()
        if request.is_json:
            if "is_verified" in payload:
                is_verified_flag: bool | None = (
                    str(payload.get("is_verified") or "").lower()
                    in {"1", "true", "yes", "on"}
                )
            else:
                is_verified_flag = None
        else:
            is_verified_flag = (
                str(payload.get("is_verified") or "").lower()
                in {"1", "true", "yes", "on"}
            )
        updated = service.update_ingredient(
            ingredient_id,
            command,
            updated_by=user.user_id if user else None,
            is_verified=is_verified_flag,
            verified_by=(user.user_id if (user and is_verified_flag) else None),
            allergen_relations=allergen_pairs,
            dietary_tag_ids=dietary_tag_ids,
        )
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
                allergens=allergens,
                dietary_tags=dietary_tags,
                storage_types=ALLOWED_STORAGE_LOCATION_TYPES,
                selected_allergens=selected_allergens,
                selected_tag_ids=selected_tag_ids,
                form_data=_ingredient_form_data(payload=payload),
                field_errors=exc.field_errors,
                form_error=exc.message,
            ),
            exc.status_code,
        )

    if wants_json_response():
        return jsonify({"ingredient": updated.to_dict()}), 200

    flash(f'Ingredient "{updated.name}" updated.', "success")
    return redirect(url_for("ingredients.detail", ingredient_id=updated.ingredient_id))


@ingredients_bp.route("/<int:ingredient_id>/verify", methods=["POST"])
@role_required("admin")
def verify(ingredient_id: int):
    """Mark an ingredient as admin-verified (Admin only)."""
    validate_csrf()
    user = current_user()
    assert user is not None
    service = _catalog_service()
    verified = service.verify_ingredient(ingredient_id, verified_by=user.user_id)

    if wants_json_response():
        return jsonify({"ingredient": verified.to_dict()}), 200

    flash(f'Ingredient "{verified.name}" marked as verified.', "success")
    return redirect(url_for("ingredients.detail", ingredient_id=ingredient_id))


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
