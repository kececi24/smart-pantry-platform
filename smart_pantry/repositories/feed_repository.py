"""Handwritten MySQL queries for the cooking feed (migrations 004 and 005).

Repositories do not commit or roll back; FeedService owns transactions.
A viewer sees a post when it is their own, or when it is active and public.
"""

from __future__ import annotations

import uuid

from smart_pantry.core.errors import ConflictError
from smart_pantry.core.identifiers import uuid_from_db, uuid_to_db
from smart_pantry.models.feed import (
    DELETED_COMMENT_BODY,
    FeedComment,
    FeedImage,
    FeedPost,
    NewPost,
)


_DUPLICATE_KEY = 1062

# Parameters, in order: viewer (liked flag), viewer (bookmarked flag),
# viewer (saved recipe flag), viewer (recipe visibility).
_POST_SELECT = """
    SELECT p.post_id, p.author_id, u.full_name AS author_name,
           p.recipe_id, r.title AS recipe_title, p.consumption_event_id,
           p.caption, p.rating, p.actual_prep_minutes, p.visibility, p.status,
           p.created_at, p.updated_at,
           (SELECT COUNT(*) FROM FeedPostLikes fl WHERE fl.post_id = p.post_id) AS like_count,
           (SELECT COUNT(*) FROM FeedPostComments fc
             WHERE fc.post_id = p.post_id AND fc.is_deleted = 0) AS comment_count,
           EXISTS (SELECT 1 FROM FeedPostLikes vl
                    WHERE vl.post_id = p.post_id AND vl.user_id = %s) AS liked_by_viewer,
           EXISTS (SELECT 1 FROM FeedPostBookmarks fb
                    WHERE fb.post_id = p.post_id AND fb.user_id = %s) AS bookmarked_by_viewer,
           (p.recipe_id IS NOT NULL AND EXISTS (
               SELECT 1 FROM SavedRecipes sr
                WHERE sr.recipe_id = p.recipe_id AND sr.user_id = %s
           )) AS recipe_saved_by_viewer,
           (SELECT fi.storage_key FROM FeedPostImages fi
             WHERE fi.post_id = p.post_id
             ORDER BY fi.is_cover DESC, fi.display_order ASC
             LIMIT 1) AS cover_storage_key
    FROM FeedPosts p
    JOIN Users u ON u.user_id = p.author_id
    LEFT JOIN Recipes r ON r.recipe_id = p.recipe_id
         AND (r.status = 'published' OR r.author_id = %s)
"""

_GUEST_POST_SELECT = """
    SELECT p.post_id, p.author_id, u.full_name AS author_name,
           p.recipe_id, r.title AS recipe_title, p.consumption_event_id,
           p.caption, p.rating, p.actual_prep_minutes, p.visibility, p.status,
           p.created_at, p.updated_at,
           (SELECT COUNT(*) FROM FeedPostLikes fl WHERE fl.post_id = p.post_id) AS like_count,
           (SELECT COUNT(*) FROM FeedPostComments fc
             WHERE fc.post_id = p.post_id AND fc.is_deleted = 0) AS comment_count,
           0 AS liked_by_viewer,
           0 AS bookmarked_by_viewer,
           0 AS recipe_saved_by_viewer,
           (SELECT fi.storage_key FROM FeedPostImages fi
             WHERE fi.post_id = p.post_id
             ORDER BY fi.is_cover DESC, fi.display_order ASC
             LIMIT 1) AS cover_storage_key
    FROM FeedPosts p
    JOIN Users u ON u.user_id = p.author_id
    LEFT JOIN Recipes r ON r.recipe_id = p.recipe_id
         AND r.status = 'published'
"""

_VISIBLE_TO_VIEWER = "(p.author_id = %s OR (p.status = 'active' AND p.visibility = 'public'))"
_VISIBLE_TO_GUEST = "(p.status = 'active' AND p.visibility = 'public')"


def _uuid(value) -> uuid.UUID:
    return value if isinstance(value, uuid.UUID) else uuid_from_db(value)


def _post_from_row(row) -> FeedPost:
    def optional_int(name):
        return None if row[name] is None else int(row[name])

    return FeedPost(
        post_id=int(row["post_id"]),
        author_id=_uuid(row["author_id"]),
        author_name=str(row["author_name"]),
        recipe_id=optional_int("recipe_id"),
        recipe_title=row["recipe_title"],
        consumption_event_id=optional_int("consumption_event_id"),
        caption=row["caption"],
        rating=optional_int("rating"),
        actual_prep_minutes=optional_int("actual_prep_minutes"),
        visibility=str(row["visibility"]),
        status=str(row["status"]),
        created_at=row["created_at"],
        updated_at=row["updated_at"],
        like_count=int(row.get("like_count") or 0),
        comment_count=int(row.get("comment_count") or 0),
        liked_by_viewer=bool(row.get("liked_by_viewer")),
        cover_storage_key=row.get("cover_storage_key"),
        bookmarked_by_viewer=bool(row.get("bookmarked_by_viewer")),
        recipe_saved_by_viewer=bool(row.get("recipe_saved_by_viewer")),
    )


def _image_from_row(row) -> FeedImage:
    return FeedImage(
        image_id=int(row["image_id"]),
        post_id=int(row["post_id"]),
        storage_key=str(row["storage_key"]),
        mime_type=str(row["mime_type"]),
        file_size_bytes=int(row["file_size_bytes"]),
        width=int(row["width"]),
        height=int(row["height"]),
        alt_text=row["alt_text"],
        display_order=int(row["display_order"]),
        is_cover=bool(row["is_cover"]),
    )


def _comment_from_row(row) -> FeedComment:
    parent = row["parent_comment_id"]
    return FeedComment(
        comment_id=int(row["comment_id"]),
        post_id=int(row["post_id"]),
        author_id=_uuid(row["author_id"]),
        author_name=str(row["author_name"]),
        parent_comment_id=None if parent is None else int(parent),
        body=str(row["body"]),
        is_deleted=bool(row["is_deleted"]),
        created_at=row["created_at"],
        replies=[],
    )


class FeedRepository:
    # ----- posts -----

    @staticmethod
    def list_visible_posts(
        connection,
        viewer_id: uuid.UUID | None,
        *,
        author_id: uuid.UUID | None = None,
        following_only: bool = False,
        bookmarked_only: bool = False,
        limit: int = 20,
        offset: int = 0,
    ) -> list[FeedPost]:
        if viewer_id is None:
            if following_only or bookmarked_only:
                return []
            sql = _GUEST_POST_SELECT + " WHERE " + _VISIBLE_TO_GUEST
            params: list[object] = []
            if author_id is not None:
                sql += " AND p.author_id = %s"
                params.append(uuid_to_db(author_id))
            sql += " ORDER BY p.created_at DESC, p.post_id DESC LIMIT %s OFFSET %s"
            params.extend([max(1, min(100, int(limit))), max(0, int(offset))])
            with connection.cursor() as cursor:
                cursor.execute(sql, tuple(params))
                return [_post_from_row(row) for row in cursor.fetchall()]

        viewer = uuid_to_db(viewer_id)
        sql = _POST_SELECT
        params = [viewer, viewer, viewer, viewer]
        if following_only:
            sql += " INNER JOIN UserFollows uf ON uf.followee_id = p.author_id AND uf.follower_id = %s"
            params.append(viewer)
        if bookmarked_only:
            sql += " INNER JOIN FeedPostBookmarks fbf ON fbf.post_id = p.post_id AND fbf.user_id = %s"
            params.append(viewer)
        sql += " WHERE " + _VISIBLE_TO_VIEWER
        params.append(viewer)
        if author_id is not None:
            sql += " AND p.author_id = %s"
            params.append(uuid_to_db(author_id))
        sql += " ORDER BY p.created_at DESC, p.post_id DESC LIMIT %s OFFSET %s"
        params.extend([max(1, min(100, int(limit))), max(0, int(offset))])
        with connection.cursor() as cursor:
            cursor.execute(sql, tuple(params))
            return [_post_from_row(row) for row in cursor.fetchall()]

    @staticmethod
    def get_visible_post(
        connection, viewer_id: uuid.UUID, post_id: int, *, lock: bool = False
    ) -> FeedPost | None:
        viewer = uuid_to_db(viewer_id)
        sql = _POST_SELECT + " WHERE p.post_id = %s AND " + _VISIBLE_TO_VIEWER
        if lock:
            sql += " FOR UPDATE OF p"
        with connection.cursor() as cursor:
            cursor.execute(sql, (viewer, viewer, viewer, viewer, post_id, viewer))
            row = cursor.fetchone()
        return None if row is None else _post_from_row(row)

    @staticmethod
    def get_post_for_moderation(connection, post_id: int) -> FeedPost | None:
        """Admin view: any post regardless of visibility, locked for the update."""
        zero = b"\0" * 16
        with connection.cursor() as cursor:
            cursor.execute(
                _POST_SELECT + " WHERE p.post_id = %s FOR UPDATE OF p",
                (zero, zero, zero, zero, post_id),
            )
            row = cursor.fetchone()
        return None if row is None else _post_from_row(row)

    @staticmethod
    def pantry_readiness_for_recipes(
        connection, viewer_id: uuid.UUID, recipe_ids: list[int] | tuple[int, ...]
    ) -> dict[int, tuple[bool, int]]:
        """Batch-compute (ready_to_cook, missing_line_count) per recipe_id for base servings."""
        unique_ids = sorted({int(rid) for rid in recipe_ids if rid})
        if not unique_ids:
            return {}
        placeholders = ", ".join(["%s"] * len(unique_ids))
        raw_viewer = uuid_to_db(viewer_id)
        with connection.cursor() as cursor:
            cursor.execute(
                f"""
                WITH usable AS (
                    SELECT pi.ingredient_id, u.measurement_type,
                           SUM(pi.remaining_quantity * u.base_multiplier) AS available_base
                    FROM PantryItems pi
                    JOIN Units u ON u.unit_id = pi.unit_id
                    WHERE pi.user_id = %s
                      AND pi.remaining_quantity > 0
                      AND (pi.expiration_date IS NULL OR pi.expiration_date >= CURDATE())
                    GROUP BY pi.ingredient_id, u.measurement_type
                )
                SELECT ri.recipe_id,
                       COUNT(*) AS line_count,
                       SUM(
                           CASE
                               WHEN COALESCE(st.available_base, 0)
                                    >= ri.required_quantity * ru.base_multiplier
                               THEN 0 ELSE 1
                           END
                       ) AS missing_count
                FROM RecipeIngredients ri
                JOIN Units ru ON ru.unit_id = ri.unit_id
                LEFT JOIN usable st
                  ON st.ingredient_id = ri.ingredient_id
                 AND st.measurement_type = ru.measurement_type
                WHERE ri.recipe_id IN ({placeholders})
                GROUP BY ri.recipe_id
                """,
                tuple([raw_viewer, *unique_ids]),
            )
            rows = cursor.fetchall()
        result: dict[int, tuple[bool, int]] = {}
        for row in rows:
            missing = int(row.get("missing_count") or 0)
            lines = int(row.get("line_count") or 0)
            if lines > 0:
                result[int(row["recipe_id"])] = (missing == 0, missing)
        return result

    @staticmethod
    def insert_post(connection, author_id: uuid.UUID, post: NewPost) -> int:
        try:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    INSERT INTO FeedPosts (
                        author_id, recipe_id, consumption_event_id, caption,
                        rating, actual_prep_minutes, visibility
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s)
                    """,
                    (
                        uuid_to_db(author_id),
                        post.recipe_id,
                        post.consumption_event_id,
                        post.caption,
                        post.rating,
                        post.actual_prep_minutes,
                        post.visibility,
                    ),
                )
                return int(cursor.lastrowid)
        except Exception as exc:
            if getattr(exc, "args", None) and exc.args[0] == _DUPLICATE_KEY:
                raise ConflictError("This cooking session has already been shared.") from exc
            raise

    @staticmethod
    def update_post(
        connection,
        author_id: uuid.UUID,
        post_id: int,
        *,
        caption: str | None,
        rating: int | None,
        actual_prep_minutes: int | None,
        visibility: str,
    ) -> None:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                UPDATE FeedPosts
                SET caption = %s, rating = %s, actual_prep_minutes = %s, visibility = %s
                WHERE post_id = %s AND author_id = %s
                """,
                (caption, rating, actual_prep_minutes, visibility, post_id, uuid_to_db(author_id)),
            )

    @staticmethod
    def set_moderation(
        connection,
        post_id: int,
        *,
        status: str,
        moderator_id: uuid.UUID | None,
        reason: str | None,
    ) -> None:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                UPDATE FeedPosts
                SET status = %s, moderated_by = %s, moderation_reason = %s
                WHERE post_id = %s
                """,
                (
                    status,
                    None if moderator_id is None else uuid_to_db(moderator_id),
                    reason,
                    post_id,
                ),
            )

    @staticmethod
    def delete_post(connection, author_id: uuid.UUID, post_id: int) -> bool:
        """Images, likes and comments go with the post through ON DELETE CASCADE."""
        with connection.cursor() as cursor:
            cursor.execute(
                "DELETE FROM FeedPosts WHERE post_id = %s AND author_id = %s",
                (post_id, uuid_to_db(author_id)),
            )
            return cursor.rowcount == 1

    # ----- links checked when a post is created -----

    @staticmethod
    def recipe_visible_to(connection, viewer_id: uuid.UUID, recipe_id: int) -> bool:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT 1 FROM Recipes
                WHERE recipe_id = %s AND (status = 'published' OR author_id = %s)
                """,
                (recipe_id, uuid_to_db(viewer_id)),
            )
            return cursor.fetchone() is not None

    @staticmethod
    def postable_recipes(connection, viewer_id: uuid.UUID, limit: int = 500):
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT recipe_id, title FROM Recipes
                WHERE status = 'published' OR author_id = %s
                ORDER BY title, recipe_id
                LIMIT %s
                """,
                (uuid_to_db(viewer_id), int(limit)),
            )
            return cursor.fetchall()

    @staticmethod
    def cooking_event_for(connection, user_id: uuid.UUID, event_id: int):
        """The member's own cooking event, with the recipe it cooked."""
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT event_id, recipe_id, event_type
                FROM ConsumptionEvents
                WHERE event_id = %s AND user_id = %s
                """,
                (event_id, uuid_to_db(user_id)),
            )
            return cursor.fetchone()

    @staticmethod
    def shareable_cooking_events(connection, user_id: uuid.UUID, limit: int = 20):
        """Recent cooking events that have a recipe and are not shared yet."""
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT e.event_id, e.recipe_id, r.title AS recipe_title, e.consumed_at
                FROM ConsumptionEvents e
                JOIN Recipes r ON r.recipe_id = e.recipe_id
                LEFT JOIN FeedPosts p ON p.consumption_event_id = e.event_id
                WHERE e.user_id = %s AND e.event_type = 'cooking' AND p.post_id IS NULL
                ORDER BY e.consumed_at DESC, e.event_id DESC
                LIMIT %s
                """,
                (uuid_to_db(user_id), int(limit)),
            )
            return cursor.fetchall()

    # ----- images (FeedPostImages) -----

    @staticmethod
    def images_for_post(connection, post_id: int) -> list[FeedImage]:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT image_id, post_id, storage_key, mime_type, file_size_bytes,
                       width, height, alt_text, display_order, is_cover
                FROM FeedPostImages
                WHERE post_id = %s
                ORDER BY display_order, image_id
                """,
                (post_id,),
            )
            return [_image_from_row(row) for row in cursor.fetchall()]

    @staticmethod
    def lock_storage_keys_for_author(connection, author_id: uuid.UUID) -> list[str]:
        """Storage keys of every photo on the author's posts, for account deletion.

        Locking the Users row first makes a concurrent post or photo insert for
        this author wait (its foreign-key check needs that row) and then fail,
        so no file can be added after the keys are read.
        """
        raw_id = uuid_to_db(author_id)
        with connection.cursor() as cursor:
            cursor.execute("SELECT user_id FROM Users WHERE user_id = %s FOR UPDATE", (raw_id,))
            cursor.execute(
                """
                SELECT fi.storage_key
                FROM FeedPostImages fi
                JOIN FeedPosts p ON p.post_id = fi.post_id
                WHERE p.author_id = %s
                FOR UPDATE
                """,
                (raw_id,),
            )
            return [str(row["storage_key"]) for row in cursor.fetchall()]

    @staticmethod
    def storage_keys_for_post(connection, post_id: int) -> list[str]:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT storage_key FROM FeedPostImages WHERE post_id = %s", (post_id,)
            )
            return [str(row["storage_key"]) for row in cursor.fetchall()]

    @staticmethod
    def insert_image(
        connection,
        post_id: int,
        *,
        storage_key: str,
        mime_type: str,
        file_size_bytes: int,
        width: int,
        height: int,
        alt_text: str | None,
        display_order: int,
        is_cover: bool,
    ) -> int:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO FeedPostImages (
                    post_id, storage_key, mime_type, file_size_bytes,
                    width, height, alt_text, display_order, is_cover
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    post_id,
                    storage_key,
                    mime_type,
                    file_size_bytes,
                    width,
                    height,
                    alt_text,
                    display_order,
                    int(is_cover),
                ),
            )
            return int(cursor.lastrowid)

    @staticmethod
    def delete_image(connection, post_id: int, image_id: int) -> None:
        with connection.cursor() as cursor:
            cursor.execute(
                "DELETE FROM FeedPostImages WHERE image_id = %s AND post_id = %s",
                (image_id, post_id),
            )

    @staticmethod
    def set_cover(connection, post_id: int, image_id: int) -> None:
        """Two statements: one UPDATE could briefly hold two covers and hit the UNIQUE key."""
        with connection.cursor() as cursor:
            cursor.execute(
                "UPDATE FeedPostImages SET is_cover = 0 WHERE post_id = %s AND is_cover = 1",
                (post_id,),
            )
            cursor.execute(
                "UPDATE FeedPostImages SET is_cover = 1 WHERE post_id = %s AND image_id = %s",
                (post_id, image_id),
            )

    @staticmethod
    def visible_image_by_key(connection, viewer_id: uuid.UUID, storage_key: str):
        """Return the image row only if the viewer may see its post."""
        viewer = uuid_to_db(viewer_id)
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT i.storage_key, i.mime_type
                FROM FeedPostImages i
                JOIN FeedPosts p ON p.post_id = i.post_id
                WHERE i.storage_key = %s AND """
                + _VISIBLE_TO_VIEWER,
                (storage_key, viewer),
            )
            return cursor.fetchone()

    # ----- likes (FeedPostLikes) -----

    @staticmethod
    def add_like(connection, post_id: int, user_id: uuid.UUID) -> None:
        """Idempotent: liking twice keeps one row and its first timestamp."""
        with connection.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO FeedPostLikes (post_id, user_id) VALUES (%s, %s)
                ON DUPLICATE KEY UPDATE post_id = post_id
                """,
                (post_id, uuid_to_db(user_id)),
            )

    @staticmethod
    def remove_like(connection, post_id: int, user_id: uuid.UUID) -> None:
        with connection.cursor() as cursor:
            cursor.execute(
                "DELETE FROM FeedPostLikes WHERE post_id = %s AND user_id = %s",
                (post_id, uuid_to_db(user_id)),
            )

    @staticmethod
    def like_count(connection, post_id: int) -> int:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT COUNT(*) AS total FROM FeedPostLikes WHERE post_id = %s", (post_id,)
            )
            return int((cursor.fetchone() or {}).get("total") or 0)

    # ----- comments (FeedPostComments) -----

    @staticmethod
    def comments_for_post(connection, post_id: int) -> list[FeedComment]:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT c.comment_id, c.post_id, c.author_id, u.full_name AS author_name,
                       c.parent_comment_id, c.body, c.is_deleted, c.created_at
                FROM FeedPostComments c
                JOIN Users u ON u.user_id = c.author_id
                WHERE c.post_id = %s
                ORDER BY c.created_at, c.comment_id
                """,
                (post_id,),
            )
            return [_comment_from_row(row) for row in cursor.fetchall()]

    @staticmethod
    def get_comment(connection, post_id: int, comment_id: int, *, lock: bool = False):
        sql = """
            SELECT comment_id, post_id, author_id, parent_comment_id, is_deleted
            FROM FeedPostComments
            WHERE comment_id = %s AND post_id = %s
        """
        if lock:
            sql += " FOR UPDATE"
        with connection.cursor() as cursor:
            cursor.execute(sql, (comment_id, post_id))
            return cursor.fetchone()

    @staticmethod
    def insert_comment(
        connection,
        post_id: int,
        author_id: uuid.UUID,
        body: str,
        parent_comment_id: int | None,
    ) -> int:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO FeedPostComments (post_id, author_id, parent_comment_id, body)
                VALUES (%s, %s, %s, %s)
                """,
                (post_id, uuid_to_db(author_id), parent_comment_id, body),
            )
            return int(cursor.lastrowid)

    @staticmethod
    def soft_delete_comment(connection, post_id: int, comment_id: int) -> None:
        """Keep the row so replies stay in place, but drop the text."""
        with connection.cursor() as cursor:
            cursor.execute(
                """
                UPDATE FeedPostComments
                SET is_deleted = 1, body = %s
                WHERE comment_id = %s AND post_id = %s
                """,
                (DELETED_COMMENT_BODY, comment_id, post_id),
            )
