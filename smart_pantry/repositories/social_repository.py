"""Handwritten MySQL queries for user follows, bookmarks, and public profiles."""

from __future__ import annotations

import uuid

from smart_pantry.core.identifiers import uuid_from_db, uuid_to_db
from smart_pantry.models.account import coerce_uuid


class SocialRepository:
    """Parameterized SQL for UserFollows, FeedPostBookmarks, and member profiles."""

    @staticmethod
    def follow(connection, follower_id: uuid.UUID, followee_id: uuid.UUID) -> None:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO UserFollows (follower_id, followee_id)
                VALUES (%s, %s)
                ON DUPLICATE KEY UPDATE follower_id = follower_id
                """,
                (uuid_to_db(follower_id), uuid_to_db(followee_id)),
            )

    @staticmethod
    def unfollow(connection, follower_id: uuid.UUID, followee_id: uuid.UUID) -> None:
        with connection.cursor() as cursor:
            cursor.execute(
                "DELETE FROM UserFollows WHERE follower_id = %s AND followee_id = %s",
                (uuid_to_db(follower_id), uuid_to_db(followee_id)),
            )

    @staticmethod
    def is_following(
        connection, follower_id: uuid.UUID, followee_id: uuid.UUID
    ) -> bool:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT 1 FROM UserFollows WHERE follower_id = %s AND followee_id = %s LIMIT 1",
                (uuid_to_db(follower_id), uuid_to_db(followee_id)),
            )
            return cursor.fetchone() is not None

    @staticmethod
    def follow_counts(connection, user_id: uuid.UUID) -> tuple[int, int]:
        raw_id = uuid_to_db(user_id)
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT
                    (SELECT COUNT(*) FROM UserFollows WHERE followee_id = %s) AS followers,
                    (SELECT COUNT(*) FROM UserFollows WHERE follower_id = %s) AS following
                """,
                (raw_id, raw_id),
            )
            row = cursor.fetchone() or {}
        return int(row.get("followers", 0)), int(row.get("following", 0))

    @staticmethod
    def bookmark_post(connection, user_id: uuid.UUID, post_id: int) -> None:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO FeedPostBookmarks (user_id, post_id)
                VALUES (%s, %s)
                ON DUPLICATE KEY UPDATE post_id = post_id
                """,
                (uuid_to_db(user_id), post_id),
            )

    @staticmethod
    def unbookmark_post(connection, user_id: uuid.UUID, post_id: int) -> None:
        with connection.cursor() as cursor:
            cursor.execute(
                "DELETE FROM FeedPostBookmarks WHERE user_id = %s AND post_id = %s",
                (uuid_to_db(user_id), post_id),
            )

    @staticmethod
    def public_user_summary(connection, user_id: uuid.UUID) -> dict | None:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT user_id, username, full_name, avatar_url, bio, role, created_at
                FROM Users
                WHERE user_id = %s AND is_active = 1
                LIMIT 1
                """,
                (uuid_to_db(user_id),),
            )
            row = cursor.fetchone()
        if row is None:
            return None
        return {
            "user_id": coerce_uuid(bytes(row["user_id"])),
            "username": row.get("username"),
            "full_name": str(row["full_name"]),
            "avatar_url": row.get("avatar_url"),
            "bio": row.get("bio"),
            "role": str(row["role"]),
            "created_at": row.get("created_at"),
        }

    @staticmethod
    def published_recipes_by_author(
        connection, author_id: uuid.UUID, *, limit: int = 12
    ) -> list[dict]:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT recipe_id, title, base_servings, prep_time_in_minutes, cook_time_in_minutes
                FROM Recipes
                WHERE author_id = %s AND status = 'published'
                ORDER BY updated_at DESC, recipe_id DESC
                LIMIT %s
                """,
                (uuid_to_db(author_id), int(limit)),
            )
            return list(cursor.fetchall())
