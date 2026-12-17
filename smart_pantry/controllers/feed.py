"""Cooking feed routes: posts, images, likes and comments.

Forms redirect back with a flash message; JSON callers get JSON (same contract
as the shopping blueprint).
"""

from __future__ import annotations

from flask import (
    Blueprint,
    current_app,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    send_from_directory,
    url_for,
)

from smart_pantry.core.errors import ApplicationError, ValidationError, wants_json_response
from smart_pantry.core.images import process_image, read_limited
from smart_pantry.core.security import current_user, login_required, role_required, validate_csrf
from smart_pantry.models.feed import MAX_IMAGES_PER_POST, validate_id
from smart_pantry.services.feed_service import FeedService


feed_bp = Blueprint("feed", __name__, url_prefix="/feed")


def _user():
    user = current_user()
    assert user is not None
    return user


def _data():
    if not request.is_json:
        return request.form
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        raise ValidationError("Send a JSON object.")
    return body


def _uploads(field: str = "images"):
    """Validate every uploaded file before any database work starts."""
    files = [f for f in request.files.getlist(field) if f and f.filename]
    if len(files) > MAX_IMAGES_PER_POST:
        raise ValidationError(f"A post can have at most {MAX_IMAGES_PER_POST} images.")
    return [process_image(read_limited(f.stream)) for f in files]


def _post_json(post):
    return {
        "post_id": post.post_id,
        "author": post.author_name,
        "recipe_id": post.recipe_id,
        "recipe": post.recipe_title,
        "verified_cook": post.is_verified_cook,
        "caption": post.caption,
        "rating": post.rating,
        "actual_prep_minutes": post.actual_prep_minutes,
        "visibility": post.visibility,
        "status": post.status,
        "like_count": post.like_count,
        "comment_count": post.comment_count,
        "liked": post.liked_by_viewer,
        "bookmarked": post.bookmarked_by_viewer,
        "recipe_saved": post.recipe_saved_by_viewer,
        "pantry_ready": post.pantry_ready,
        "pantry_missing_count": post.pantry_missing_count,
        "created_at": post.created_at.isoformat(),
    }


def _comment_json(comment):
    return {
        "comment_id": comment.comment_id,
        "author": comment.author_name,
        "body": comment.body,
        "is_deleted": comment.is_deleted,
        "created_at": comment.created_at.isoformat(),
        "replies": [_comment_json(reply) for reply in comment.replies],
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


def _safe_next(default):
    """Only same-site paths are accepted, so the form cannot redirect elsewhere."""
    target = request.form.get("next") or ""
    if target.startswith("/") and not target.startswith("//") and "\\" not in target:
        return target
    return default


def _post_url(post_id, anchor=None):
    return url_for("feed.show", post_id=post_id, _anchor=anchor)


# ----- posts -----


def render_feed_index():
    """Render the authenticated user's cooking feed (used by both / and /feed)."""
    user = _user()
    tab = (request.args.get("tab") or "").strip().lower()
    mine = request.args.get("mine") == "1" or tab == "mine"
    following = tab == "following"
    bookmarked = tab == "bookmarks"
    try:
        page = max(1, int(request.args.get("page", "1")))
    except ValueError:
        page = 1
    feed_kwargs = {"mine": mine, "page": page}
    if following:
        feed_kwargs["following"] = True
    if bookmarked:
        feed_kwargs["bookmarked"] = True
    posts = FeedService.list_feed(user.user_id, **feed_kwargs)
    if wants_json_response():
        return jsonify({"posts": [_post_json(post) for post in posts], "page": page})
    return render_template(
        "feed/index.html",
        posts=posts,
        mine=mine,
        following=following,
        bookmarked=bookmarked,
        page=page,
        max_images=MAX_IMAGES_PER_POST,
        **FeedService.form_choices(user.user_id),
    )


@feed_bp.get("")
@login_required
def index():
    return render_feed_index()


@feed_bp.post("")
@login_required
def create():
    def action():
        images = _uploads()
        alts = request.form.getlist("alt_text")
        post_id = FeedService.create_post(
            _user().user_id,
            _data(),
            images=[(img, alts[i] if i < len(alts) else None) for i, img in enumerate(images)],
        )
        return _post_url(post_id), {"post_id": post_id, "message": "Post shared."}, 201

    return _run(action, back=url_for("feed.index"), message="Post shared.", status=201)


@feed_bp.get("/<int:post_id>")
@login_required
def show(post_id):
    detail = FeedService.get_post(_user().user_id, post_id)
    if wants_json_response():
        return jsonify(
            {
                **_post_json(detail.post),
                "images": [
                    {
                        "image_id": img.image_id,
                        "url": url_for("feed.media", storage_key=img.storage_key),
                        "alt_text": img.alt_text,
                        "width": img.width,
                        "height": img.height,
                        "is_cover": img.is_cover,
                    }
                    for img in detail.images
                ],
                "comments": [_comment_json(c) for c in detail.comments],
            }
        )
    return render_template(
        "feed/show.html", detail=detail, post=detail.post, max_images=MAX_IMAGES_PER_POST
    )


@feed_bp.post("/<int:post_id>/edit")
@login_required
def edit(post_id):
    def action():
        FeedService.update_post(_user().user_id, post_id, _data())
        return _post_url(post_id), {"post_id": post_id, "message": "Post updated."}

    return _run(action, back=_post_url(post_id), message="Post updated.")


@feed_bp.post("/<int:post_id>/delete")
@login_required
def delete(post_id):
    def action():
        FeedService.delete_post(_user().user_id, post_id)
        return url_for("feed.index", mine=1), {"post_id": post_id, "message": "Post deleted."}

    return _run(action, back=_post_url(post_id), message="Post deleted.")


@feed_bp.post("/<int:post_id>/moderation")
@role_required("admin")
def moderate(post_id):
    def action():
        data = _data()
        hide = str(data.get("action")) == "hide"
        FeedService.moderate_post(
            _user().user_id, post_id, hide=hide, reason=data.get("reason")
        )
        message = "Post hidden from the feed." if hide else "Post restored."
        return _post_url(post_id), {"post_id": post_id, "message": message}

    return _run(action, back=_post_url(post_id), message="Post updated.")


# ----- images (FeedPostImages) -----


@feed_bp.post("/<int:post_id>/images")
@login_required
def add_image(post_id):
    def action():
        images = _uploads("image")
        if len(images) != 1:
            raise ValidationError("Choose one image file.", field_errors={"image": "Required."})
        image_id = FeedService.add_image(
            _user().user_id, post_id, images[0], alt_text=_data().get("alt_text")
        )
        return _post_url(post_id), {"image_id": image_id, "message": "Image added."}, 201

    return _run(action, back=_post_url(post_id), message="Image added.", status=201)


@feed_bp.post("/<int:post_id>/images/<int:image_id>/cover")
@login_required
def set_cover(post_id, image_id):
    def action():
        FeedService.set_cover(_user().user_id, post_id, image_id)
        return _post_url(post_id), {"image_id": image_id, "message": "Cover image changed."}

    return _run(action, back=_post_url(post_id), message="Cover image changed.")


@feed_bp.post("/<int:post_id>/images/<int:image_id>/delete")
@login_required
def remove_image(post_id, image_id):
    def action():
        FeedService.remove_image(_user().user_id, post_id, image_id)
        return _post_url(post_id), {"image_id": image_id, "message": "Image removed."}

    return _run(action, back=_post_url(post_id), message="Image removed.")


@feed_bp.get("/media/<storage_key>")
@login_required
def media(storage_key):
    """Serve an image only to members who may see its post."""
    key, mime_type = FeedService.image_for_viewer(_user().user_id, storage_key)
    response = send_from_directory(
        current_app.config["FEED_UPLOAD_DIR"], key, mimetype=mime_type, max_age=3600
    )
    response.headers["Cache-Control"] = "private, max-age=3600"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


# ----- likes (FeedPostLikes) -----


@feed_bp.post("/<int:post_id>/like")
@login_required
def like(post_id):
    def action():
        liked = str(_data().get("liked", "1")) in ("1", "true", "True")
        count = FeedService.set_like(_user().user_id, post_id, liked)
        payload = {
            "post_id": post_id,
            "liked": liked,
            "like_count": count,
            "message": "Liked." if liked else "Like removed.",
        }
        return _safe_next(_post_url(post_id)), payload

    target = _safe_next(_post_url(post_id))
    return _run(action, back=target, message="Updated.")


# ----- comments (FeedPostComments) -----


@feed_bp.post("/<int:post_id>/comments")
@login_required
def add_comment(post_id):
    def action():
        data = _data()
        comment_id = FeedService.add_comment(
            _user().user_id,
            post_id,
            data.get("body"),
            parent_comment_id=data.get("parent_comment_id"),
        )
        target = _post_url(post_id, anchor=f"comment-{comment_id}")
        return target, {"comment_id": comment_id, "message": "Comment added."}, 201

    return _run(action, back=_post_url(post_id, "comments"), message="Comment added.", status=201)


@feed_bp.post("/<int:post_id>/comments/<int:comment_id>/delete")
@login_required
def delete_comment(post_id, comment_id):
    def action():
        user = _user()
        FeedService.delete_comment(
            user.user_id, post_id, validate_id(comment_id, "comment_id"),
            is_admin=user.role == "admin",
        )
        return _post_url(post_id, "comments"), {
            "comment_id": comment_id,
            "message": "Comment deleted.",
        }

    return _run(action, back=_post_url(post_id, "comments"), message="Comment deleted.")
