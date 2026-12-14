"""Consumption logging, history, correction, and monthly report routes (FR-15--18)."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
import math

from flask import Blueprint, flash, jsonify, redirect, render_template, request, url_for

from smart_pantry.core.errors import ApplicationError, ValidationError, wants_json_response
from smart_pantry.core.security import current_user, login_required, validate_csrf
from smart_pantry.models.pantry import format_quantity
from smart_pantry.services.consumption_service import ConsumptionService


consumption_bp = Blueprint("consumption", __name__, url_prefix="/consumption")
reports_bp = Blueprint("reports", __name__, url_prefix="/reports")
EVENTS_PER_PAGE = 20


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


def _parse_int(value, *, field_name: str, default: int | None = None) -> int:
    raw = str(value).strip() if value is not None else ""
    if not raw:
        if default is not None:
            return default
        raise ValidationError(
            f"Valid {field_name.replace('_', ' ')} is required.",
            field_errors={field_name: "Select a valid value."},
        )
    try:
        return int(raw)
    except ValueError:
        raise ValidationError(
            f"Valid {field_name.replace('_', ' ')} is required.",
            field_errors={field_name: "Enter a whole number."},
        ) from None


def _parse_optional_int(value) -> int | None:
    raw = str(value).strip() if value is not None else ""
    if not raw:
        return None
    try:
        return int(raw)
    except ValueError:
        return -1


def _parse_decimal(value) -> Decimal:
    if isinstance(value, (bool, float)):
        raise ValidationError(
            "Invalid quantity.",
            field_errors={"quantity": "Enter a positive decimal quantity."},
        )
    if isinstance(value, Decimal):
        return value
    raw = str(value).strip() if value is not None else ""
    if not raw:
        raise ValidationError(
            "Quantity is required.",
            field_errors={"quantity": "Enter a quantity greater than zero."},
        )
    try:
        return Decimal(raw)
    except InvalidOperation:
        raise ValidationError(
            "Invalid quantity.",
            field_errors={"quantity": "Enter a valid decimal quantity."},
        ) from None


def _parse_date(raw: str | None) -> date | None:
    text = (raw or "").strip()
    if not text:
        return None
    try:
        return date.fromisoformat(text)
    except ValueError:
        raise ValidationError("Dates must use YYYY-MM-DD format.") from None


def _event_json(event) -> dict:
    return {
        "event_id": event.event_id,
        "recipe_id": event.recipe_id,
        "recipe_title": event.recipe_title,
        "event_type": event.event_type,
        "servings_cooked": event.servings_cooked,
        "consumed_at": event.consumed_at.isoformat() if event.consumed_at else None,
        "corrected_at": event.corrected_at.isoformat() if event.corrected_at else None,
        "deductions": [
            {
                "pantry_item_id": d.pantry_item_id,
                "ingredient_id": d.ingredient_id,
                "ingredient_name": d.ingredient_name,
                "unit_id": d.unit_id,
                "unit_symbol": d.unit_symbol,
                "quantity_deducted": format_quantity(d.quantity_deducted),
            }
            for d in event.deductions
        ],
    }


def _run(action, *, back: str, message: str, status: int = 200):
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


@consumption_bp.get("")
@login_required
def index():
    """Display paginated consumption history and logging forms (FR-15--17)."""
    user_id = _uid()
    try:
        page = max(1, int(request.args.get("page", "1")))
    except ValueError:
        page = 1

    event_type = (request.args.get("event_type") or "").strip() or None
    recipe_id = _parse_optional_int(request.args.get("recipe_id"))
    start_date_raw = request.args.get("start_date", "")
    end_date_raw = request.args.get("end_date", "")

    start_at = None
    end_at = None
    try:
        parsed_start = _parse_date(start_date_raw)
        parsed_end = _parse_date(end_date_raw)
        if parsed_start is not None:
            start_at = datetime.combine(parsed_start, datetime.min.time())
        if parsed_end is not None:
            end_at = datetime.combine(parsed_end + timedelta(days=1), datetime.min.time())
        history = ConsumptionService.history_for_user(
            user_id,
            start_at=start_at,
            end_at=end_at,
            event_type=event_type,
            recipe_id=recipe_id,
            limit=EVENTS_PER_PAGE,
            offset=(page - 1) * EVENTS_PER_PAGE,
        )
    except ApplicationError as exc:
        if wants_json_response():
            raise
        flash(exc.message, "danger")
        history = ConsumptionService.history_for_user(
            user_id, limit=EVENTS_PER_PAGE, offset=0
        )

    if wants_json_response():
        return jsonify(
            {
                "total": history.total,
                "limit": history.limit,
                "offset": history.offset,
                "events": [_event_json(ev) for ev in history.events],
            }
        )

    choices = ConsumptionService.form_choices(user_id)
    total_pages = max(1, math.ceil(history.total / EVENTS_PER_PAGE))
    return render_template(
        "consumption/index.html",
        history=history,
        page=page,
        total_pages=total_pages,
        filters={
            "event_type": event_type or "",
            "recipe_id": recipe_id or "",
            "start_date": start_date_raw,
            "end_date": end_date_raw,
        },
        format_quantity=format_quantity,
        **choices,
    )


@consumption_bp.post("/cooking")
@login_required
def record_cooking():
    """Atomically deduct FIFO pantry stock for a cooked recipe (FR-15)."""
    user_id = _uid()
    data = _data()
    fallback_recipe = data.get("recipe_id")
    back_url = url_for("consumption.index")
    if request.form.get("next") == "recipe" and str(fallback_recipe or "").isdigit():
        back_url = url_for("recipes.detail", recipe_id=int(fallback_recipe))

    def action():
        recipe_id = _parse_int(data.get("recipe_id"), field_name="recipe_id")
        servings = _parse_int(data.get("servings"), field_name="servings")
        event = ConsumptionService.record_cooking(user_id, recipe_id, servings)
        target = back_url if request.form.get("next") == "recipe" else url_for("consumption.index")
        return target, {**_event_json(event), "message": "Cooking event recorded and pantry updated."}, 201

    return _run(action, back=back_url, message="Cooking event recorded.", status=201)


@consumption_bp.post("/direct")
@login_required
def record_direct():
    """Atomically deduct FIFO pantry stock for direct ingredient consumption (FR-16)."""
    user_id = _uid()
    data = _data()

    def action():
        ingredient_id = _parse_int(data.get("ingredient_id"), field_name="ingredient_id")
        unit_id = _parse_int(data.get("unit_id"), field_name="unit_id")
        quantity = _parse_decimal(data.get("quantity"))
        event = ConsumptionService.record_direct(user_id, ingredient_id, quantity, unit_id)
        return url_for("consumption.index"), {
            **_event_json(event),
            "message": "Direct consumption recorded and pantry updated.",
        }, 201

    return _run(
        action,
        back=url_for("consumption.index"),
        message="Direct consumption recorded.",
        status=201,
    )


@consumption_bp.get("/<int:event_id>/edit")
@login_required
def edit(event_id: int):
    """Render correction form for an owned consumption event (FR-17)."""
    user_id = _uid()
    event = ConsumptionService.get_owned_event(user_id, event_id)
    choices = ConsumptionService.form_choices(user_id)
    return render_template(
        "consumption/edit.html",
        event=event,
        format_quantity=format_quantity,
        **choices,
    )


@consumption_bp.post("/<int:event_id>/edit")
@login_required
def correct(event_id: int):
    """Restore previous deductions and apply corrected quantities atomically (FR-17)."""
    user_id = _uid()
    data = _data()

    def action():
        existing = ConsumptionService.get_owned_event(user_id, event_id)
        if existing.event_type == "cooking":
            recipe_id = _parse_int(data.get("recipe_id"), field_name="recipe_id")
            servings = _parse_int(data.get("servings"), field_name="servings")
            updated = ConsumptionService.correct_cooking(
                event_id, user_id, recipe_id, servings
            )
        else:
            ingredient_id = _parse_int(data.get("ingredient_id"), field_name="ingredient_id")
            unit_id = _parse_int(data.get("unit_id"), field_name="unit_id")
            quantity = _parse_decimal(data.get("quantity"))
            updated = ConsumptionService.correct_direct(
                event_id, user_id, ingredient_id, quantity, unit_id
            )
        return url_for("consumption.index"), {
            **_event_json(updated),
            "message": "Consumption event corrected and pantry balances restored.",
        }

    return _run(
        action,
        back=url_for("consumption.edit", event_id=event_id),
        message="Consumption event corrected.",
    )


@consumption_bp.post("/<int:event_id>/delete")
@login_required
def delete(event_id: int):
    """Delete an owned consumption event and restore deducted pantry stock (FR-17)."""
    user_id = _uid()

    def action():
        ConsumptionService.delete_event(event_id, user_id)
        return url_for("consumption.index"), {
            "event_id": event_id,
            "message": "Consumption event deleted and pantry stock restored.",
        }

    return _run(
        action,
        back=url_for("consumption.index"),
        message="Consumption event deleted.",
    )


@reports_bp.get("")
@login_required
def monthly():
    """Render monthly ingredient usage and most-cooked recipe report (FR-18, Q-06)."""
    today = date.today()
    year_raw = request.args.get("year")
    month_raw = request.args.get("month")
    try:
        year = _parse_int(year_raw, field_name="year", default=today.year)
        month = _parse_int(month_raw, field_name="month", default=today.month)
        report = ConsumptionService.monthly_report(_uid(), year, month)
    except ApplicationError as exc:
        if wants_json_response():
            raise
        flash(exc.message, "danger")
        year, month = today.year, today.month
        report = ConsumptionService.monthly_report(_uid(), year, month)

    if wants_json_response():
        return jsonify(
            {
                "year": report.year,
                "month": report.month,
                "range_start": report.range_start.isoformat(),
                "range_end": report.range_end.isoformat(),
                "event_counts": {
                    "total": report.event_counts.total,
                    "cooking": report.event_counts.cooking,
                    "direct": report.event_counts.direct,
                },
                "ingredient_totals": [
                    {
                        "ingredient_id": item.ingredient_id,
                        "ingredient_name": item.ingredient_name,
                        "unit_id": item.unit_id,
                        "unit_symbol": item.unit_symbol,
                        "quantity": format_quantity(item.quantity),
                    }
                    for item in report.ingredient_totals
                ],
                "most_cooked_recipes": [
                    {
                        "recipe_id": rec.recipe_id,
                        "recipe_title": rec.recipe_title,
                        "cook_count": rec.cook_count,
                    }
                    for rec in report.most_cooked_recipes
                ],
            }
        )

    return render_template(
        "reports/monthly.html",
        report=report,
        format_quantity=format_quantity,
    )
