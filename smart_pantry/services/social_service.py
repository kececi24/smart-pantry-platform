"""Transactional social graph, bookmark, and public member profile workflows."""

from __future__ import annotations

import uuid

from smart_pantry.core.database import get_db, transaction
from smart_pantry.core.errors import NotFoundError, ValidationError
from smart_pantry.repositories.feed_repository import FeedRepository
from smart_pantry.repositories.social_repository import SocialRepository
from smart_pantry.repositories.user_repository import UserRepository


class SocialService:
    """Use cases for UserFollows, FeedPostBookmarks, and public member profiles."""

    @staticmethod
    def set_follow(
        follower_id: uuid.UUID,
        followee_id: uuid.UUID,
        *,
        follow: bool,
        connection=None,
    ) -> tuple[bool, int]:
        if follower_id == followee_id:
            raise ValidationError("You cannot follow your own account.")
        with transaction(connection) as conn:
            target = UserRepository.get_active_by_id(conn, followee_id)
            if target is None:
                raise NotFoundError("Member account not found.")
            if follow:
                SocialRepository.follow(conn, follower_id, followee_id)
            else:
                SocialRepository.unfollow(conn, follower_id, followee_id)
            followers_count, _ = SocialRepository.follow_counts(conn, followee_id)
        return follow, followers_count

    @staticmethod
    def set_bookmark(
        user_id: uuid.UUID,
        post_id: int,
        *,
        bookmarked: bool,
        connection=None,
    ) -> bool:
        with transaction(connection) as conn:
            post = FeedRepository.get_visible_post(conn, user_id, post_id)
            if post is None:
                raise NotFoundError("Post not found.")
            if bookmarked:
                SocialRepository.bookmark_post(conn, user_id, post_id)
            else:
                SocialRepository.unbookmark_post(conn, user_id, post_id)
        return bookmarked

    @staticmethod
    def get_public_profile(
        viewer_id: uuid.UUID | None,
        target_user_id: uuid.UUID,
        *,
        connection=None,
    ) -> dict:
        conn = connection or get_db()
        profile = SocialRepository.public_user_summary(conn, target_user_id)
        if profile is None:
            raise NotFoundError("Member profile not found.")
        followers, following = SocialRepository.follow_counts(conn, target_user_id)
        is_following = (
            SocialRepository.is_following(conn, viewer_id, target_user_id)
            if viewer_id is not None and viewer_id != target_user_id
            else False
        )
        effective_viewer = viewer_id or target_user_id
        posts = FeedRepository.list_visible_posts(
            conn,
            effective_viewer,
            author_id=target_user_id,
            limit=12,
        )
        if viewer_id is None:
            posts = [p for p in posts if p.status == "active" and p.visibility == "public"]
        recipes = SocialRepository.published_recipes_by_author(conn, target_user_id)
        return {
            "profile": profile,
            "followers_count": followers,
            "following_count": following,
            "is_following": is_following,
            "posts": posts,
            "recipes": recipes,
        }
