"""Administrator account-management controller routes."""

from __future__ import annotations

import math
import uuid

from flask import Blueprint, flash, redirect, render_template, request, url_for

from smart_pantry.core.errors import ApplicationError, NotFoundError, ValidationError
from smart_pantry.core.security import current_user, role_required, validate_csrf
from smart_pantry.services.account_service import AccountService


admin_bp = Blueprint("admin", __name__, url_prefix="/admin")
USERS_PER_PAGE = 25


def _parse_user_uuid(raw_id: str) -> uuid.UUID:
    try:
        return uuid.UUID(raw_id)
    except ValueError as exc:
        raise NotFoundError("Account not found.") from exc


@admin_bp.route("/users", methods=["GET"])
@role_required("admin")
def users_index():
    """Render paginated user accounts for administrator management (FR-02)."""
    admin = current_user()
    assert admin is not None

    try:
        page = max(1, int(request.args.get("page", "1")))
    except ValueError:
        page = 1

    offset = (page - 1) * USERS_PER_PAGE
    users, total = AccountService.admin_list_users_with_total(
        admin.user_id,
        limit=USERS_PER_PAGE,
        offset=offset,
    )
    total_pages = max(1, math.ceil(total / USERS_PER_PAGE))
    return render_template(
        "admin/users.html",
        users=users,
        total_users=total,
        page=page,
        total_pages=total_pages,
        acting_admin_id=admin.user_id,
    )


@admin_bp.route("/users/<user_id>/status", methods=["POST"])
@role_required("admin")
def update_user_status(user_id: str):
    """Enable/disable a target account or change its role (FR-02, NFR-02)."""
    validate_csrf(request.form.get("csrf_token"))
    admin = current_user()
    assert admin is not None
    target_id = _parse_user_uuid(user_id)

    raw_active = request.form.get("is_active")
    raw_role = request.form.get("role")

    is_active: bool | None = None
    if raw_active is not None:
        if raw_active not in {"0", "1"}:
            raise ValidationError("Invalid account status flag.")
        is_active = raw_active == "1"

    try:
        updated = AccountService.admin_update_account(
            admin.user_id,
            target_id,
            is_active=is_active,
            role=raw_role,
        )
    except ApplicationError as exc:
        flash(exc.message, "danger")
        return redirect(url_for("admin.users_index"))

    state_label = "active" if updated.is_active else "disabled"
    flash(
        f"Updated {updated.normalized_email} ({updated.role}, {state_label}).",
        "success",
    )
    return redirect(url_for("admin.users_index"))
