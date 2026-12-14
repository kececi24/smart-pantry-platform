"""Domain records and input validators for the cooking feed.

Tables: FeedPosts (migration 004) and FeedPostImages, FeedPostLikes,
FeedPostComments (migration 005, owner Ömer Türk).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
import uuid

from smart_pantry.core.errors import ValidationError


MAX_ID = 4294967295
MAX_CAPTION_LENGTH = 2000
MAX_COMMENT_LENGTH = 1000
MAX_ALT_TEXT_LENGTH = 255
MAX_IMAGES_PER_POST = 4
VALID_VISIBILITIES = ("public", "private")
DELETED_COMMENT_BODY = "[deleted]"


@dataclass(frozen=True)
class FeedImage:
    image_id: int
    post_id: int
    storage_key: str
    mime_type: str
    file_size_bytes: int
    width: int
    height: int
    alt_text: str | None
    display_order: int
    is_cover: bool


@dataclass(frozen=True)
class FeedComment:
    comment_id: int
    post_id: int
    author_id: uuid.UUID
    author_name: str
    parent_comment_id: int | None
    body: str
    is_deleted: bool
    created_at: datetime
    replies: list["FeedComment"] = field(default_factory=list)


@dataclass(frozen=True)
class FeedPost:
    post_id: int
    author_id: uuid.UUID
    author_name: str
    recipe_id: int | None
    recipe_title: str | None
    consumption_event_id: int | None
    caption: str | None
    rating: int | None
    actual_prep_minutes: int | None
    visibility: str
    status: str
    created_at: datetime
    updated_at: datetime
    like_count: int = 0
    comment_count: int = 0
    liked_by_viewer: bool = False
    cover_storage_key: str | None = None
    bookmarked_by_viewer: bool = False
    recipe_saved_by_viewer: bool = False
    pantry_ready: bool | None = None
    pantry_missing_count: int | None = None

    @property
    def is_verified_cook(self) -> bool:
        return self.consumption_event_id is not None


@dataclass(frozen=True)
class FeedPostDetail:
    post: FeedPost
    images: list[FeedImage]
    comments: list[FeedComment]


@dataclass(frozen=True)
class NewPost:
    """Validated input for FeedService.create_post."""

    caption: str | None
    recipe_id: int | None
    consumption_event_id: int | None
    rating: int | None
    actual_prep_minutes: int | None
    visibility: str


def _invalid(field_name: str, message: str) -> ValidationError:
    return ValidationError(message, field_errors={field_name: message})


def _blank(value) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def validate_id(value, field_name: str) -> int:
    if isinstance(value, bool):
        raise _invalid(field_name, "Choose a valid option.")
    try:
        parsed = int(str(value).strip())
    except (TypeError, ValueError):
        raise _invalid(field_name, "Choose a valid option.") from None
    if not 1 <= parsed <= MAX_ID:
        raise _invalid(field_name, "Choose a valid option.")
    return parsed


def validate_optional_id(value, field_name: str) -> int | None:
    return None if _blank(value) else validate_id(value, field_name)


def _optional_int(value, field_name: str, label: str, low: int, high: int) -> int | None:
    if _blank(value):
        return None
    if isinstance(value, bool):
        raise _invalid(field_name, f"{label} must be a whole number.")
    try:
        parsed = int(str(value).strip())
    except (TypeError, ValueError):
        raise _invalid(field_name, f"{label} must be a whole number.") from None
    if not low <= parsed <= high:
        raise _invalid(field_name, f"{label} must be between {low} and {high}.")
    return parsed


def validate_rating(value) -> int | None:
    return _optional_int(value, "rating", "Rating", 1, 5)


def validate_prep_minutes(value) -> int | None:
    return _optional_int(value, "actual_prep_minutes", "Preparation time", 1, 65535)


def validate_caption(value) -> str | None:
    if _blank(value):
        return None
    if not isinstance(value, str):
        raise _invalid("caption", "Caption must be text.")
    cleaned = value.strip()
    if len(cleaned) > MAX_CAPTION_LENGTH:
        raise _invalid("caption", f"Caption must be {MAX_CAPTION_LENGTH} characters or fewer.")
    return cleaned


def validate_visibility(value) -> str:
    if _blank(value):
        return "public"
    if value not in VALID_VISIBILITIES:
        raise _invalid("visibility", "Visibility must be public or private.")
    return value


def validate_comment_body(value) -> str:
    if not isinstance(value, str) or not value.strip():
        raise _invalid("body", "Comment cannot be empty.")
    cleaned = value.strip()
    if len(cleaned) > MAX_COMMENT_LENGTH:
        raise _invalid("body", f"Comment must be {MAX_COMMENT_LENGTH} characters or fewer.")
    return cleaned


def validate_alt_text(value) -> str | None:
    if _blank(value):
        return None
    if not isinstance(value, str):
        raise _invalid("alt_text", "Image description must be text.")
    cleaned = value.strip()
    if len(cleaned) > MAX_ALT_TEXT_LENGTH:
        raise _invalid(
            "alt_text", f"Image description must be {MAX_ALT_TEXT_LENGTH} characters or fewer."
        )
    return cleaned


def validate_new_post(data) -> NewPost:
    """Validate a create-post form. A post needs a caption, a recipe, or both."""
    post = NewPost(
        caption=validate_caption(data.get("caption")),
        recipe_id=validate_optional_id(data.get("recipe_id"), "recipe_id"),
        consumption_event_id=validate_optional_id(
            data.get("consumption_event_id"), "consumption_event_id"
        ),
        rating=validate_rating(data.get("rating")),
        actual_prep_minutes=validate_prep_minutes(data.get("actual_prep_minutes")),
        visibility=validate_visibility(data.get("visibility")),
    )
    if post.caption is None and post.recipe_id is None:
        raise _invalid("caption", "Write a caption or choose a recipe.")
    if post.rating is not None and post.recipe_id is None:
        raise _invalid("rating", "Choose the recipe you are rating.")
    if post.consumption_event_id is not None and post.recipe_id is None:
        raise _invalid("consumption_event_id", "A verified cook must name its recipe.")
    return post


def build_comment_tree(comments: list[FeedComment]) -> list[FeedComment]:
    """Group one level of replies under their top-level comment, oldest first."""
    top_level = [c for c in comments if c.parent_comment_id is None]
    by_id = {c.comment_id: c for c in top_level}
    for comment in comments:
        parent = by_id.get(comment.parent_comment_id) if comment.parent_comment_id else None
        if parent is not None:
            parent.replies.append(comment)
    return top_level
