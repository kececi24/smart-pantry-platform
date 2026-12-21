"""Authentication, profile, preference, and account-deletion controller routes."""

from __future__ import annotations

import os

from flask import (
    Blueprint,
    current_app,
    flash,
    make_response,
    redirect,
    render_template,
    request,
    url_for,
)

from smart_pantry.core.errors import ApplicationError, AuthenticationError, ValidationError
from smart_pantry.core.security import (
    clear_auth_cookie,
    create_access_token,
    current_user,
    login_required,
    set_auth_cookie,
    validate_csrf,
)
from smart_pantry.models.account import VALID_SORT_ORDERS
from smart_pantry.services.account_service import AccountService


auth_bp = Blueprint("auth", __name__, url_prefix="/auth")


def _safe_next_url(raw_next: str | None) -> str | None:
    if not raw_next:
        return None
    candidate = raw_next.strip()
    if not candidate.startswith("/") or candidate.startswith("//") or "\\" in candidate:
        return None
    return candidate


def _issue_session_redirect(user, target_url: str):
    token = create_access_token(user.user_id, user.role, user.token_version)
    response = make_response(redirect(target_url))
    set_auth_cookie(response, token)
    return response


def _render_account_page(
    *,
    status_code: int = 200,
    active_section: str | None = None,
    section_error: str | None = None,
    field_errors: dict[str, str] | None = None,
    profile_form: dict[str, str] | None = None,
    prefs_form: dict[str, object] | None = None,
):
    active_user = current_user()
    assert active_user is not None
    user, preferences, available_tags = AccountService.get_account_overview(
        active_user.user_id
    )
    if current_app.config.get("TESTING") and os.getenv("RUN_MYSQL_TESTS") != "1":
        try:
            unit_defaults = AccountService.get_unit_default_options()
        except Exception:
            unit_defaults = {"mass": [], "volume": []}
    else:
        unit_defaults = AccountService.get_unit_default_options()
    resolved_profile = profile_form or {
        "full_name": user.full_name,
        "email": user.normalized_email,
        "username": user.username or "",
        "bio": user.bio or "",
        "avatar_url": user.avatar_url or "",
    }
    resolved_prefs = prefs_form or {
        "expiry_alert_days": str(preferences.expiry_alert_days),
        "preferred_sort_order": preferences.preferred_sort_order,
        "default_mass_unit_id": preferences.default_mass_unit_id,
        "default_volume_unit_id": preferences.default_volume_unit_id,
        "tag_ids": {tag.tag_id for tag in preferences.dietary_tags},
    }
    return (
        render_template(
            "auth/account.html",
            account=user,
            preferences=preferences,
            available_tags=available_tags,
            unit_defaults=unit_defaults,
            sort_orders=VALID_SORT_ORDERS,
            profile_form=resolved_profile,
            prefs_form=resolved_prefs,
            active_section=active_section,
            section_error=section_error,
            field_errors=field_errors or {},
        ),
        status_code,
    )


@auth_bp.route("/register", methods=["GET", "POST"])
def register():
    """Render registration form or create an account and issue a session cookie."""
    if current_user() is not None:
        return redirect(url_for("auth.account"))

    if request.method == "GET":
        return render_template(
            "auth/register.html",
            form_values={"full_name": "", "email": ""},
            field_errors={},
            form_error=None,
        )

    validate_csrf(request.form.get("csrf_token"))
    full_name = request.form.get("full_name", "")
    email = request.form.get("email", "")
    password = request.form.get("password", "")
    confirm_password = request.form.get("confirm_password", "")
    safe_values = {"full_name": full_name, "email": email}

    if password != confirm_password:
        return (
            render_template(
                "auth/register.html",
                form_values=safe_values,
                field_errors={"confirm_password": "Passwords do not match."},
                form_error="Please review the highlighted fields.",
            ),
            400,
        )

    try:
        user = AccountService.register(full_name, email, password)
    except ApplicationError as exc:
        return (
            render_template(
                "auth/register.html",
                form_values=safe_values,
                field_errors=exc.field_errors,
                form_error=exc.message,
            ),
            exc.status_code,
        )

    flash("Welcome to PantryPal! Your account and default preferences are ready.", "success")
    return _issue_session_redirect(user, url_for("auth.account"))


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    """Render sign-in form or authenticate and issue an HttpOnly JWT cookie."""
    if current_user() is not None:
        return redirect(url_for("auth.account"))

    next_url = _safe_next_url(
        request.args.get("next") if request.method == "GET" else request.form.get("next")
    )
    if request.method == "GET":
        return render_template(
            "auth/login.html",
            form_values={"email": ""},
            next_url=next_url,
            form_error=None,
        )

    validate_csrf(request.form.get("csrf_token"))
    email = request.form.get("email", "")
    password = request.form.get("password", "")

    try:
        user = AccountService.authenticate(email, password)
    except AuthenticationError as exc:
        return (
            render_template(
                "auth/login.html",
                form_values={"email": email},
                next_url=next_url,
                form_error=exc.message,
            ),
            401,
        )

    flash("Signed in successfully.", "success")
    return _issue_session_redirect(user, next_url or url_for("auth.account"))


@auth_bp.route("/logout", methods=["POST"])
@login_required
def logout():
    """Increment token_version and clear the authentication cookie."""
    validate_csrf(request.form.get("csrf_token"))
    user = current_user()
    assert user is not None
    AccountService.logout(user.user_id)
    response = make_response(redirect(url_for("home_page")))
    clear_auth_cookie(response)
    flash("You have been signed out.", "info")
    return response


@auth_bp.route("/account", methods=["GET"])
@login_required
def account():
    """Display the authenticated user's profile, preferences, security, and deletion controls."""
    return _render_account_page()


@auth_bp.route("/profile", methods=["POST"])
@login_required
def update_profile():
    """Update the authenticated user's profile fields and normalized e-mail."""
    validate_csrf(request.form.get("csrf_token"))
    user = current_user()
    assert user is not None

    full_name = request.form.get("full_name", "")
    email = request.form.get("email", "")
    username = request.form.get("username")
    bio = request.form.get("bio")
    avatar_url = request.form.get("avatar_url")
    try:
        kwargs = {"full_name": full_name, "email": email}
        if username is not None:
            kwargs["username"] = username
        if bio is not None:
            kwargs["bio"] = bio
        if avatar_url is not None:
            kwargs["avatar_url"] = avatar_url
        AccountService.update_profile(user.user_id, **kwargs)
    except ApplicationError as exc:
        return _render_account_page(
            status_code=exc.status_code,
            active_section="profile",
            section_error=exc.message,
            field_errors=exc.field_errors,
            profile_form={
                "full_name": full_name,
                "email": email,
                "username": username or "",
                "bio": bio or "",
                "avatar_url": avatar_url or "",
            },
        )

    flash("Account details updated.", "success")
    return redirect(url_for("auth.account"))


@auth_bp.route("/password", methods=["POST"])
@login_required
def change_password():
    """Verify current password, store new Argon2id hash, and rotate session token."""
    validate_csrf(request.form.get("csrf_token"))
    user = current_user()
    assert user is not None

    current_password = request.form.get("current_password", "")
    new_password = request.form.get("new_password", "")
    confirm_new_password = request.form.get("confirm_new_password", "")

    if new_password != confirm_new_password:
        return _render_account_page(
            status_code=400,
            active_section="password",
            section_error="Please review the highlighted password fields.",
            field_errors={"confirm_new_password": "New passwords do not match."},
        )

    try:
        new_tv = AccountService.change_password(
            user.user_id,
            current_password=current_password,
            new_password=new_password,
        )
    except ApplicationError as exc:
        return _render_account_page(
            status_code=exc.status_code,
            active_section="password",
            section_error=exc.message,
            field_errors=exc.field_errors,
        )

    token = create_access_token(user.user_id, user.role, new_tv)
    response = make_response(redirect(url_for("auth.account")))
    set_auth_cookie(response, token)
    flash("Password updated. Earlier sessions have been signed out.", "success")
    return response


@auth_bp.route("/preferences", methods=["POST"])
@login_required
def update_preferences():
    """Save expiry alert window, preferred sort order, and dietary tags."""
    validate_csrf(request.form.get("csrf_token"))
    user = current_user()
    assert user is not None

    raw_days = request.form.get("expiry_alert_days", "").strip()
    sort_order = request.form.get("preferred_sort_order", "").strip()
    raw_mass_unit = (request.form.get("default_mass_unit_id") or "").strip()
    raw_volume_unit = (request.form.get("default_volume_unit_id") or "").strip()
    raw_tag_ids = request.form.getlist("tag_ids")

    submitted_tag_ints: list[int] = []
    submitted_tag_set: set[int] = set()
    try:
        for raw_tag in raw_tag_ids:
            parsed_tag = int(raw_tag)
            submitted_tag_ints.append(parsed_tag)
            submitted_tag_set.add(parsed_tag)
    except ValueError:
        return _render_account_page(
            status_code=400,
            active_section="preferences",
            section_error="Invalid dietary tag selection.",
            field_errors={"tag_ids": "Dietary tag identifiers must be integers."},
            prefs_form={
                "expiry_alert_days": raw_days,
                "preferred_sort_order": sort_order,
                "tag_ids": submitted_tag_set,
            },
        )

    unit_errors: dict[str, str] = {}
    default_mass_unit_id: int | None = None
    default_volume_unit_id: int | None = None
    if raw_mass_unit:
        try:
            default_mass_unit_id = int(raw_mass_unit)
        except ValueError:
            unit_errors["default_mass_unit_id"] = "Choose a valid mass unit."
    if raw_volume_unit:
        try:
            default_volume_unit_id = int(raw_volume_unit)
        except ValueError:
            unit_errors["default_volume_unit_id"] = "Choose a valid volume unit."
    if unit_errors:
        return _render_account_page(
            status_code=400,
            active_section="preferences",
            section_error="Invalid default measurement unit selection.",
            field_errors=unit_errors,
            prefs_form={
                "expiry_alert_days": raw_days,
                "preferred_sort_order": sort_order,
                "default_mass_unit_id": default_mass_unit_id,
                "default_volume_unit_id": default_volume_unit_id,
                "tag_ids": submitted_tag_set,
            },
        )

    try:
        days = int(raw_days)
    except ValueError:
        return _render_account_page(
            status_code=400,
            active_section="preferences",
            section_error="Please enter a whole number of days.",
            field_errors={"expiry_alert_days": "Alert window must be a whole number."},
            prefs_form={
                "expiry_alert_days": raw_days,
                "preferred_sort_order": sort_order,
                "default_mass_unit_id": default_mass_unit_id,
                "default_volume_unit_id": default_volume_unit_id,
                "tag_ids": submitted_tag_set,
            },
        )

    try:
        pref_kwargs = {
            "expiry_alert_days": days,
            "preferred_sort_order": sort_order,
            "tag_ids": submitted_tag_ints,
        }
        if default_mass_unit_id is not None:
            pref_kwargs["default_mass_unit_id"] = default_mass_unit_id
        if default_volume_unit_id is not None:
            pref_kwargs["default_volume_unit_id"] = default_volume_unit_id
        AccountService.update_preferences(user.user_id, **pref_kwargs)
    except ApplicationError as exc:
        return _render_account_page(
            status_code=exc.status_code,
            active_section="preferences",
            section_error=exc.message,
            field_errors=exc.field_errors,
            prefs_form={
                "expiry_alert_days": raw_days,
                "preferred_sort_order": sort_order,
                "default_mass_unit_id": default_mass_unit_id,
                "default_volume_unit_id": default_volume_unit_id,
                "tag_ids": submitted_tag_set,
            },
        )

    flash("Preferences saved.", "success")
    return redirect(url_for("auth.account"))


@auth_bp.route("/preferences/reset", methods=["POST"])
@login_required
def reset_preferences():
    """Restore default preference values and clear selected dietary tags."""
    validate_csrf(request.form.get("csrf_token"))
    user = current_user()
    assert user is not None
    AccountService.reset_preferences(user.user_id)
    flash("Preferences restored to defaults.", "info")
    return redirect(url_for("auth.account"))


@auth_bp.route("/delete", methods=["POST"])
@login_required
def delete_account():
    """Verify current password and permanently remove the owned account and records."""
    validate_csrf(request.form.get("csrf_token"))
    user = current_user()
    assert user is not None

    password = request.form.get("password", "")
    confirmed = request.form.get("confirm_delete") == "yes"

    try:
        AccountService.delete_account(
            user.user_id,
            password=password,
            confirmed=confirmed,
        )
    except ValidationError as exc:
        return _render_account_page(
            status_code=exc.status_code,
            active_section="delete",
            section_error=exc.message,
            field_errors=exc.field_errors,
        )

    response = make_response(redirect(url_for("home_page")))
    clear_auth_cookie(response)
    flash("Your account and personal data have been permanently deleted.", "info")
    return response
