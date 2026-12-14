"""Public member profile, follow/unfollow, and feed bookmark routes."""

from __future__ import annotations

import uuid

from flask import Blueprint, abort, flash, jsonify, redirect, render_template, request, url_for

from smart_pantry.core.errors import ApplicationError, ValidationError, wants_json_response
from smart_pantry.core.security import current_user, login_required, validate_csrf
from smart_pantry.services.social_service import SocialService


social_bp = Blueprint("social", __name__)


def _parse_user_uuid(raw_id: str) -> uuid.UUID:
    try:
        return uuid.UUID(raw_id)
    except ValueError:
        abort(404)


def _safe_next(default: str) -> str:
    target = request.form.get("next") or ""
    if target.startswith("/") and not target.startswith("//") and "\\" not in target:
        return target
    return default


@social_bp.get("/users/<user_id>")
def profile(user_id: str):
    """Display an active member's public profile, published recipes, and feed posts."""
    target_id = _parse_user_uuid(user_id)
    viewer = current_user()
    viewer_id = viewer.user_id if viewer else None
    data = SocialService.get_public_profile(viewer_id, target_id)
    if wants_json_response():
        p = data["profile"]
        return jsonify(
            {
                "user_id": str(p["user_id"]),
                "username": p["username"],
                "full_name": p["full_name"],
                "bio": p["bio"],
                "followers_count": data["followers_count"],
                "following_count": data["following_count"],
                "is_following": data["is_following"],
                "post_count": len(data["posts"]),
                "recipe_count": len(data["recipes"]),
            }
        )
    return render_template("social/profile.html", viewer=viewer, **data)


@social_bp.post("/users/<user_id>/follow")
@login_required
def toggle_follow(user_id: str):
    """Follow or unfollow another active member."""
    validate_csrf()
    target_id = _parse_user_uuid(user_id)
    viewer = current_user()
    assert viewer is not None
    raw = (
        request.get_json(silent=True).get("follow")
        if request.is_json and isinstance(request.get_json(silent=True), dict)
        else request.form.get("follow", "1")
    )
    want_follow = str(raw) in ("1", "true", "True")
    try:
        following, followers_count = SocialService.set_follow(
            viewer.user_id, target_id, follow=want_follow
        )
    except ApplicationError as exc:
        if wants_json_response() or exc.status_code in (401, 403, 404):
            raise
        flash(exc.message, "danger")
        return redirect(url_for("social.profile", user_id=target_id))

    message = "Now following this member." if following else "Unfollowed."
    if wants_json_response():
        return jsonify(
            {
                "followee_id": str(target_id),
                "following": following,
                "followers_count": followers_count,
                "message": message,
            }
        )
    flash(message, "success")
    return redirect(_safe_next(url_for("social.profile", user_id=target_id)))


@social_bp.post("/feed/<int:post_id>/bookmark")
@login_required
def toggle_bookmark(post_id: int):
    """Bookmark or remove a bookmark on a visible feed post."""
    validate_csrf()
    viewer = current_user()
    assert viewer is not None
    raw = (
        request.get_json(silent=True).get("bookmarked")
        if request.is_json and isinstance(request.get_json(silent=True), dict)
        else request.form.get("bookmarked", "1")
    )
    want_bookmark = str(raw) in ("1", "true", "True")
    bookmarked = SocialService.set_bookmark(
        viewer.user_id, post_id, bookmarked=want_bookmark
    )
    message = "Post bookmarked." if bookmarked else "Bookmark removed."
    if wants_json_response():
        return jsonify({"post_id": post_id, "bookmarked": bookmarked, "message": message})
    flash(message, "success")
    return redirect(_safe_next(url_for("feed.show", post_id=post_id)))
