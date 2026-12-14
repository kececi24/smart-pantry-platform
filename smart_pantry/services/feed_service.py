"""Transactional cooking-feed workflows: posts, images, likes and comments.

Rules enforced here (the database cannot express them):
- a member sees their own posts and every active public post;
- only the author edits or deletes a post and its images;
- a linked recipe must be visible to the author, and a verified-cook event must
  be the author's own cooking event for that same recipe;
- replies are one level deep and stay on the parent's post;
- a comment can be removed by its author, the post author or an administrator.
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
import uuid

from flask import current_app

from smart_pantry.core.database import get_db, transaction
from smart_pantry.core.errors import (
    AuthorizationError,
    ConflictError,
    NotFoundError,
    ValidationError,
)
from smart_pantry.core.images import (
    ProcessedImage,
    is_valid_storage_key,
    remove_images,
    save_image,
)
from smart_pantry.models.feed import (
    MAX_IMAGES_PER_POST,
    FeedPost,
    FeedPostDetail,
    build_comment_tree,
    validate_alt_text,
    validate_caption,
    validate_comment_body,
    validate_id,
    validate_new_post,
    validate_optional_id,
    validate_prep_minutes,
    validate_rating,
    validate_visibility,
)
from smart_pantry.repositories.feed_repository import FeedRepository as Repo


def _upload_dir(upload_dir: Path | None) -> Path:
    return Path(upload_dir or current_app.config["FEED_UPLOAD_DIR"])


def _visible_post(conn, viewer_id, post_id, *, lock=False) -> FeedPost:
    post = Repo.get_visible_post(conn, viewer_id, post_id, lock=lock)
    if post is None:
        raise NotFoundError("Post not found.")
    return post


def _own_post(conn, user_id, post_id) -> FeedPost:
    post = _visible_post(conn, user_id, post_id, lock=True)
    if post.author_id != user_id:
        raise AuthorizationError("Only the author can change this post.")
    return post


def _check_links(conn, author_id, recipe_id, event_id) -> None:
    if recipe_id is not None and not Repo.recipe_visible_to(conn, author_id, recipe_id):
        message = "Choose a recipe you can see."
        raise ValidationError(message, field_errors={"recipe_id": message})
    if event_id is None:
        return
    event = Repo.cooking_event_for(conn, author_id, event_id)
    if event is None or event["event_type"] != "cooking":
        message = "Choose one of your own cooking sessions."
        raise ValidationError(message, field_errors={"consumption_event_id": message})
    if event["recipe_id"] is None or int(event["recipe_id"]) != recipe_id:
        message = "This cooking session was for a different recipe."
        raise ValidationError(message, field_errors={"consumption_event_id": message})


def _free_display_order(images) -> int:
    used = {image.display_order for image in images}
    for slot in range(1, MAX_IMAGES_PER_POST + 1):
        if slot not in used:
            return slot
    raise ConflictError(f"A post can have at most {MAX_IMAGES_PER_POST} images.")


def _attach_pantry_match(conn, viewer_id, posts: list[FeedPost]) -> list[FeedPost]:
    recipe_ids = [p.recipe_id for p in posts if p.recipe_id is not None and p.recipe_title is not None]
    if not recipe_ids:
        return posts
    readiness = Repo.pantry_readiness_for_recipes(conn, viewer_id, recipe_ids)
    enriched: list[FeedPost] = []
    for post in posts:
        if post.recipe_id is not None and post.recipe_id in readiness:
            ready, missing = readiness[post.recipe_id]
            enriched.append(
                replace(post, pantry_ready=ready, pantry_missing_count=missing)
            )
        else:
            enriched.append(post)
    return enriched


class FeedService:
    # ----- reading -----

    @staticmethod
    def list_feed(
        viewer_id,
        *,
        mine=False,
        following=False,
        bookmarked=False,
        page=1,
        per_page=20,
        connection=None,
    ):
        conn = connection or get_db()
        safe_page = max(1, int(page))
        kwargs = {
            "author_id": viewer_id if mine else None,
            "limit": per_page,
            "offset": (safe_page - 1) * per_page,
        }
        if following:
            kwargs["following_only"] = True
        if bookmarked:
            kwargs["bookmarked_only"] = True
        posts = Repo.list_visible_posts(conn, viewer_id, **kwargs)
        return _attach_pantry_match(conn, viewer_id, posts)

    @staticmethod
    def get_post(viewer_id, post_id, *, connection=None) -> FeedPostDetail:
        conn = connection or get_db()
        post = _visible_post(conn, viewer_id, post_id)
        enriched = _attach_pantry_match(conn, viewer_id, [post])[0]
        return FeedPostDetail(
            post=enriched,
            images=Repo.images_for_post(conn, post_id),
            comments=build_comment_tree(Repo.comments_for_post(conn, post_id)),
        )

    @staticmethod
    def form_choices(user_id, *, connection=None) -> dict:
        conn = connection or get_db()
        return {
            "recipes": Repo.postable_recipes(conn, user_id),
            "events": Repo.shareable_cooking_events(conn, user_id),
        }

    # ----- posts (FeedPosts) -----

    @staticmethod
    def create_post(
        author_id,
        data,
        *,
        images: list[tuple[ProcessedImage, str | None]] = (),
        upload_dir: Path | None = None,
        connection=None,
    ) -> int:
        """Create a post and its images in one transaction.

        images holds already validated uploads with their alt text. Files are
        written inside the transaction and removed again if it fails.
        """
        post = validate_new_post(data)
        if len(images) > MAX_IMAGES_PER_POST:
            raise ValidationError(f"A post can have at most {MAX_IMAGES_PER_POST} images.")
        directory = _upload_dir(upload_dir)
        written: list[str] = []
        try:
            with transaction(connection) as conn:
                _check_links(conn, author_id, post.recipe_id, post.consumption_event_id)
                post_id = Repo.insert_post(conn, author_id, post)
                for order, (image, alt_text) in enumerate(images, start=1):
                    Repo.insert_image(
                        conn,
                        post_id,
                        storage_key=image.storage_key,
                        mime_type=image.mime_type,
                        file_size_bytes=image.file_size_bytes,
                        width=image.width,
                        height=image.height,
                        alt_text=validate_alt_text(alt_text),
                        display_order=order,
                        is_cover=order == 1,
                    )
                    save_image(directory, image)
                    written.append(image.storage_key)
                return post_id
        except Exception:
            remove_images(directory, written)
            raise

    @staticmethod
    def update_post(author_id, post_id, data, *, connection=None) -> None:
        caption = validate_caption(data.get("caption"))
        rating = validate_rating(data.get("rating"))
        minutes = validate_prep_minutes(data.get("actual_prep_minutes"))
        visibility = validate_visibility(data.get("visibility"))
        with transaction(connection) as conn:
            post = _own_post(conn, author_id, post_id)
            if caption is None and post.recipe_id is None:
                message = "A post without a recipe needs a caption."
                raise ValidationError(message, field_errors={"caption": message})
            if rating is not None and post.recipe_id is None:
                message = "Only a post with a recipe can have a rating."
                raise ValidationError(message, field_errors={"rating": message})
            Repo.update_post(
                conn,
                author_id,
                post_id,
                caption=caption,
                rating=rating,
                actual_prep_minutes=minutes,
                visibility=visibility,
            )

    @staticmethod
    def delete_post(author_id, post_id, *, upload_dir: Path | None = None, connection=None):
        """Delete the post; image, like and comment rows cascade, files follow."""
        with transaction(connection) as conn:
            _own_post(conn, author_id, post_id)
            keys = Repo.storage_keys_for_post(conn, post_id)
            Repo.delete_post(conn, author_id, post_id)
        remove_images(_upload_dir(upload_dir), keys)

    @staticmethod
    def moderate_post(admin_id, post_id, *, hide: bool, reason=None, connection=None):
        """Administrator hides or restores a post (the author still sees it)."""
        cleaned = None
        if hide:
            cleaned = (reason or "").strip()[:255] or None
            if cleaned is None:
                message = "Give a reason for hiding the post."
                raise ValidationError(message, field_errors={"reason": message})
        with transaction(connection) as conn:
            if Repo.get_post_for_moderation(conn, post_id) is None:
                raise NotFoundError("Post not found.")
            Repo.set_moderation(
                conn,
                post_id,
                status="hidden" if hide else "active",
                moderator_id=admin_id if hide else None,
                reason=cleaned,
            )

    # ----- images (FeedPostImages) -----

    @staticmethod
    def add_image(
        author_id,
        post_id,
        image: ProcessedImage,
        *,
        alt_text=None,
        upload_dir: Path | None = None,
        connection=None,
    ) -> int:
        cleaned_alt = validate_alt_text(alt_text)
        directory = _upload_dir(upload_dir)
        written = False
        try:
            with transaction(connection) as conn:
                _own_post(conn, author_id, post_id)
                existing = Repo.images_for_post(conn, post_id)
                image_id = Repo.insert_image(
                    conn,
                    post_id,
                    storage_key=image.storage_key,
                    mime_type=image.mime_type,
                    file_size_bytes=image.file_size_bytes,
                    width=image.width,
                    height=image.height,
                    alt_text=cleaned_alt,
                    display_order=_free_display_order(existing),
                    is_cover=not any(item.is_cover for item in existing),
                )
                save_image(directory, image)
                written = True
                return image_id
        except Exception:
            if written:
                remove_images(directory, [image.storage_key])
            raise

    @staticmethod
    def remove_image(
        author_id, post_id, image_id, *, upload_dir: Path | None = None, connection=None
    ) -> None:
        """Delete one image; if it was the cover, the first remaining image takes over."""
        with transaction(connection) as conn:
            _own_post(conn, author_id, post_id)
            images = Repo.images_for_post(conn, post_id)
            target = next((img for img in images if img.image_id == image_id), None)
            if target is None:
                raise NotFoundError("Image not found.")
            Repo.delete_image(conn, post_id, image_id)
            remaining = [img for img in images if img.image_id != image_id]
            if target.is_cover and remaining:
                Repo.set_cover(conn, post_id, remaining[0].image_id)
        remove_images(_upload_dir(upload_dir), [target.storage_key])

    @staticmethod
    def set_cover(author_id, post_id, image_id, *, connection=None) -> None:
        with transaction(connection) as conn:
            _own_post(conn, author_id, post_id)
            if not any(img.image_id == image_id for img in Repo.images_for_post(conn, post_id)):
                raise NotFoundError("Image not found.")
            Repo.set_cover(conn, post_id, image_id)

    @staticmethod
    def image_for_viewer(viewer_id, storage_key, *, connection=None):
        """Return (storage_key, mime_type) if the viewer may see the image."""
        if not is_valid_storage_key(storage_key):
            raise NotFoundError("Image not found.")
        row = Repo.visible_image_by_key(connection or get_db(), viewer_id, storage_key)
        if row is None:
            raise NotFoundError("Image not found.")
        return str(row["storage_key"]), str(row["mime_type"])

    # ----- likes (FeedPostLikes) -----

    @staticmethod
    def set_like(user_id, post_id, liked: bool, *, connection=None) -> int:
        """Like or unlike; repeating either is harmless. Returns the new like count."""
        with transaction(connection) as conn:
            _visible_post(conn, user_id, post_id)
            if liked:
                Repo.add_like(conn, post_id, user_id)
            else:
                Repo.remove_like(conn, post_id, user_id)
            return Repo.like_count(conn, post_id)

    # ----- comments (FeedPostComments) -----

    @staticmethod
    def add_comment(user_id, post_id, body, *, parent_comment_id=None, connection=None) -> int:
        cleaned = validate_comment_body(body)
        parent_id = validate_optional_id(parent_comment_id, "parent_comment_id")
        with transaction(connection) as conn:
            _visible_post(conn, user_id, post_id)
            if parent_id is not None:
                parent = Repo.get_comment(conn, post_id, parent_id, lock=True)
                if parent is None:
                    raise NotFoundError("The comment you are replying to was not found.")
                if parent["parent_comment_id"] is not None:
                    raise ValidationError("Replies can only answer a top-level comment.")
                if parent["is_deleted"]:
                    raise ConflictError("You cannot reply to a deleted comment.")
            return Repo.insert_comment(conn, post_id, user_id, cleaned, parent_id)

    @staticmethod
    def delete_comment(user_id, post_id, comment_id, *, is_admin=False, connection=None):
        comment_id = validate_id(comment_id, "comment_id")
        with transaction(connection) as conn:
            post = _visible_post(conn, user_id, post_id)
            comment = Repo.get_comment(conn, post_id, comment_id, lock=True)
            if comment is None:
                raise NotFoundError("Comment not found.")
            if comment["is_deleted"]:
                return
            author = comment["author_id"]
            author = author if isinstance(author, uuid.UUID) else uuid.UUID(bytes=author)
            if not (is_admin or author == user_id or post.author_id == user_id):
                raise AuthorizationError("You cannot delete this comment.")
            Repo.soft_delete_comment(conn, post_id, comment_id)
