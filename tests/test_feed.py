"""Cooking feed tests: FeedPosts (004) and FeedPostImages/Likes/Comments (005).

Offline tests cover validation, image processing, routes and templates.
Live tests need RUN_MYSQL_TESTS=1 and a database with migrations 001-005 applied;
they commit small fixtures and remove them afterwards. Use a test database.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from io import BytesIO
import os
from pathlib import Path
import re
import shutil
import tempfile
import unittest
from unittest.mock import patch
import uuid

from PIL import Image

from smart_pantry import create_app
from smart_pantry.config import Config, TestConfig
from smart_pantry.core import security
from smart_pantry.core.database import connect_from_config
from smart_pantry.core.errors import (
    AuthorizationError,
    ConflictError,
    NotFoundError,
    ValidationError,
)
from smart_pantry.core.identifiers import new_uuid7, uuid_to_db
from smart_pantry.core.images import (
    MAX_IMAGE_SIDE,
    feed_upload_dir,
    is_valid_storage_key,
    process_image,
    read_limited,
    remove_images,
)
from smart_pantry.core.migration_runner import discover_migrations, split_sql_statements
from smart_pantry.models import feed as model
from smart_pantry.models.feed import FeedComment, FeedImage, FeedPost, FeedPostDetail
from smart_pantry.models.shopping import ShoppingList, ShoppingListItem
from smart_pantry.seed_generator import reset_seeded_tables
from smart_pantry.services.account_service import AccountService
from smart_pantry.services.feed_service import FeedService
from smart_pantry.services.shopping_service import ShoppingService


ROOT = Path(__file__).resolve().parents[1]
_CSRF_INPUT_RE = re.compile(r'name="csrf_token"\s+value="([^"]+)"')
NOW = datetime(2026, 12, 10, 12, 0)
RICE, MILK = 1, 7
G, KG = 1, 2


def _picture(fmt="JPEG", size=(40, 20), exif_orientation=None) -> bytes:
    image = Image.new("RGB", size, (200, 80, 40))
    out = BytesIO()
    kwargs = {}
    if exif_orientation is not None:
        exif = Image.Exif()
        exif[0x0112] = exif_orientation  # Orientation
        exif[0x010F] = "SecretCam"  # Make
        kwargs["exif"] = exif.tobytes()
    image.save(out, format=fmt, **kwargs)
    return out.getvalue()


def _post(author_id, **overrides) -> FeedPost:
    values = dict(
        post_id=5,
        author_id=author_id,
        author_name="Member One",
        recipe_id=7,
        recipe_title="Tomato Soup",
        consumption_event_id=None,
        caption="Tasty & quick <b>",
        rating=4,
        actual_prep_minutes=25,
        visibility="public",
        status="active",
        created_at=NOW,
        updated_at=NOW,
        like_count=3,
        comment_count=2,
        liked_by_viewer=False,
        cover_storage_key=None,
    )
    values.update(overrides)
    return FeedPost(**values)


# ---------------------------------------------------------------- offline


class FeedValidationTests(unittest.TestCase):
    def test_new_post_needs_caption_or_recipe(self):
        with self.assertRaises(ValidationError):
            model.validate_new_post({"caption": "  "})
        post = model.validate_new_post({"caption": " Hello ", "visibility": ""})
        self.assertEqual((post.caption, post.visibility, post.recipe_id), ("Hello", "public", None))

    def test_rating_and_verified_cook_need_recipe(self):
        with self.assertRaises(ValidationError):
            model.validate_new_post({"caption": "x", "rating": "5"})
        with self.assertRaises(ValidationError):
            model.validate_new_post({"caption": "x", "consumption_event_id": "3"})
        post = model.validate_new_post(
            {"recipe_id": "7", "rating": "5", "consumption_event_id": "3", "actual_prep_minutes": "40"}
        )
        self.assertEqual((post.recipe_id, post.rating, post.consumption_event_id), (7, 5, 3))

    def test_bad_values(self):
        cases = [
            (model.validate_rating, "6"),
            (model.validate_rating, "4.5"),
            (model.validate_rating, True),
            (model.validate_prep_minutes, "0"),
            (model.validate_visibility, "followers"),
            (model.validate_caption, "x" * 2001),
            (model.validate_comment_body, "   "),
            (model.validate_comment_body, "x" * 1001),
            (model.validate_alt_text, "x" * 256),
            (model.validate_id, "1 OR 1=1"),
            (model.validate_id, "0"),
        ]
        for check, value in cases:
            with self.subTest(check=check.__name__, value=value):
                with self.assertRaises(ValidationError):
                    if check is model.validate_id:
                        check(value, "post_id")
                    else:
                        check(value)

    def test_comment_tree_groups_replies(self):
        author = new_uuid7()

        def comment(cid, parent=None):
            return FeedComment(cid, 1, author, "A", parent, f"c{cid}", False, NOW, [])

        tree = model.build_comment_tree([comment(1), comment(2, 1), comment(3), comment(4, 1)])
        self.assertEqual([c.comment_id for c in tree], [1, 3])
        self.assertEqual([r.comment_id for r in tree[0].replies], [2, 4])


class ImageProcessingTests(unittest.TestCase):
    def test_reencodes_as_webp_without_metadata(self):
        result = process_image(_picture("JPEG", (40, 20), exif_orientation=6))
        self.assertEqual(result.mime_type, "image/webp")
        self.assertTrue(is_valid_storage_key(result.storage_key))
        with Image.open(BytesIO(result.data)) as stored:
            self.assertEqual(stored.format, "WEBP")
            self.assertEqual(len(stored.getexif()), 0)
            # Orientation 6 means "rotate 90°", so the stored picture is upright.
            self.assertEqual(stored.size, (20, 40))
        self.assertEqual((result.width, result.height), (20, 40))
        self.assertNotIn(b"SecretCam", result.data)

    def test_large_pictures_are_shrunk(self):
        result = process_image(_picture("PNG", (MAX_IMAGE_SIDE * 2, 100)))
        self.assertEqual(result.width, MAX_IMAGE_SIDE)
        self.assertLessEqual(result.height, 100)

    def test_rejects_non_images_and_other_formats(self):
        for raw in (b"not an image", b"GIF89a" + b"\0" * 30, _picture("GIF")):
            with self.subTest(raw=raw[:6]):
                with self.assertRaises(ValidationError):
                    process_image(raw)

    def test_rejects_oversized_and_empty_uploads(self):
        with self.assertRaises(ValidationError):
            read_limited(BytesIO(b"x" * 11), limit=10)
        with self.assertRaises(ValidationError):
            read_limited(BytesIO(b""))
        self.assertEqual(read_limited(BytesIO(b"abc"), limit=10), b"abc")

    def test_storage_key_guard(self):
        self.assertFalse(is_valid_storage_key("../../.env"))
        self.assertFalse(is_valid_storage_key("0" * 32 + ".png"))
        self.assertTrue(is_valid_storage_key("0123456789abcdef" * 2 + ".webp"))


class FeedMigrationTests(unittest.TestCase):
    def test_new_migrations_are_discovered_in_order(self):
        versions = [m.version for m in discover_migrations(ROOT / "migrations")]
        self.assertEqual(versions[:5], [1, 2, 3, 4, 5])

    def test_feed_tables_cascade_and_constrain(self):
        sql = (ROOT / "migrations" / "005_feed_post_interactions.up.sql").read_text(encoding="utf-8")
        statements = split_sql_statements(sql)
        self.assertEqual(len(statements), 3)
        for name in ("FeedPostImages", "FeedPostLikes", "FeedPostComments"):
            self.assertIn(f"CREATE TABLE {name}", sql)
        self.assertIn("PRIMARY KEY (post_id, user_id)", sql)
        self.assertIn("UNIQUE (cover_post_id)", sql)
        self.assertIn("VIRTUAL", sql)
        self.assertEqual(sql.count("ON UPDATE RESTRICT ON DELETE CASCADE"), 6)

    def test_shopping_migration_adds_deferred_columns(self):
        sql = (ROOT / "migrations" / "003_shopping_audit_columns.up.sql").read_text(encoding="utf-8")
        for fragment in (
            "ALTER TABLE ShoppingLists",
            "ADD COLUMN updated_at",
            "ADD COLUMN source_recipe_id INT UNSIGNED NULL",
            "REFERENCES Recipes (recipe_id) ON UPDATE RESTRICT ON DELETE SET NULL",
        ):
            self.assertIn(fragment, sql)
        down = (ROOT / "migrations" / "003_shopping_audit_columns.down.sql").read_text(encoding="utf-8")
        self.assertIn("DROP FOREIGN KEY fk_shopping_items_source_recipe", down)


class FeedControllerOfflineTests(unittest.TestCase):
    def setUp(self):
        self.member_id = new_uuid7()
        self.other_id = new_uuid7()
        self.users = {
            uid: security.AuthenticatedUser(
                user_id=uid,
                full_name=name,
                normalized_email=f"{name.lower().replace(' ', '')}@example.test",
                role="member",
                is_active=True,
                token_version=0,
            )
            for uid, name in ((self.member_id, "Member One"), (self.other_id, "Other Two"))
        }
        self.app = create_app(
            {"TESTING": True, "SECRET_KEY": TestConfig.SECRET_KEY, "SESSION_COOKIE_SECURE": False},
            user_loader=lambda uid: self.users.get(uid),
        )
        self.client = self.app.test_client()

    def login(self, user_id):
        user = self.users[user_id]
        with self.app.app_context():
            token = security.create_access_token(user.user_id, user.role, user.token_version)
        self.client.set_cookie(self.app.config["JWT_COOKIE_NAME"], token)

    def render_index(self, posts=()):
        with patch.object(FeedService, "list_feed", return_value=list(posts)), patch.object(
            FeedService, "form_choices", return_value={"recipes": [{"recipe_id": 7, "title": "Tomato Soup"}], "events": []}
        ):
            return self.client.get("/feed")

    def csrf(self):
        html = self.render_index().get_data(as_text=True)
        return _CSRF_INPUT_RE.search(html).group(1)

    def test_routes_require_login(self):
        for method, path in [
            ("GET", "/feed"),
            ("POST", "/feed"),
            ("GET", "/feed/5"),
            ("POST", "/feed/5/like"),
            ("POST", "/feed/5/comments"),
            ("POST", "/feed/5/images"),
            ("GET", "/feed/media/" + "0" * 32 + ".webp"),
        ]:
            with self.subTest(path=path):
                self.assertEqual(self.client.open(path, method=method).status_code, 401)

    def test_home_routes_guest_to_landing_and_member_to_feed_with_single_home_tab(self):
        guest_resp = self.client.get("/")
        self.assertEqual(guest_resp.status_code, 200)
        guest_html = guest_resp.get_data(as_text=True)
        self.assertNotIn("Cooking feed", guest_html)
        self.assertIn(">Home<", guest_html)
        self.assertNotIn(">Feed<", guest_html)

        self.login(self.member_id)
        with patch.object(
            FeedService, "list_feed", return_value=[_post(self.other_id)]
        ), patch.object(
            FeedService,
            "form_choices",
            return_value={"recipes": [{"recipe_id": 7, "title": "Tomato Soup"}], "events": []},
        ):
            member_resp = self.client.get("/")
            feed_resp = self.client.get("/feed")

        self.assertEqual(member_resp.status_code, 200)
        member_html = member_resp.get_data(as_text=True)
        self.assertIn("Cooking feed", member_html)
        self.assertIn(">Home<", member_html)
        self.assertNotIn(">Feed<", member_html)
        self.assertRegex(
            member_html,
            r'class="navbar-item\s+is-active"[^>]*href="/"[^>]*>Home<',
        )

        self.assertEqual(feed_resp.status_code, 200)
        self.assertNotIn(">Feed<", feed_resp.get_data(as_text=True))

    def test_index_escapes_content_and_shows_like_state(self):
        self.login(self.member_id)
        response = self.render_index(
            [_post(self.other_id, liked_by_viewer=True, consumption_event_id=9)]
        )
        body = response.get_data(as_text=True)
        self.assertEqual(response.status_code, 200)
        self.assertIn("Tasty &amp; quick &lt;b&gt;", body)
        self.assertIn("♥ Liked", body)
        self.assertIn("Verified cook", body)
        self.assertIn('enctype="multipart/form-data"', body)

    def test_show_renders_images_comments_and_author_tools(self):
        self.login(self.member_id)
        reply = FeedComment(2, 5, self.member_id, "Member One", 1, "Thanks!", False, NOW, [])
        top = FeedComment(1, 5, self.other_id, "Other Two", None, "Looks great", False, NOW, [reply])
        gone = FeedComment(3, 5, self.other_id, "Other Two", None, "[deleted]", True, NOW, [])
        image = FeedImage(4, 5, "0123456789abcdef" * 2 + ".webp", "image/webp", 100, 20, 10, "Bowl", 1, True)
        detail = FeedPostDetail(_post(self.member_id), [image], [top, gone])
        with patch.object(FeedService, "get_post", return_value=detail):
            body = self.client.get("/feed/5").get_data(as_text=True)
        self.assertIn("Looks great", body)
        self.assertIn("Thanks!", body)
        self.assertIn("[deleted]", body)
        self.assertIn('alt="Bowl"', body)
        self.assertIn("Manage post", body)
        self.assertIn('name="parent_comment_id" value="1"', body)
        self.assertNotIn("Moderation", body)

    def test_other_members_do_not_get_author_tools(self):
        self.login(self.other_id)
        detail = FeedPostDetail(_post(self.member_id), [], [])
        with patch.object(FeedService, "get_post", return_value=detail):
            body = self.client.get("/feed/5").get_data(as_text=True)
        self.assertNotIn("Manage post", body)

    def test_mutations_need_csrf(self):
        self.login(self.member_id)
        with patch.object(FeedService, "set_like") as like:
            response = self.client.post("/feed/5/like", data={"liked": "1"})
        self.assertEqual(response.status_code, 403)
        like.assert_not_called()

    def test_like_redirect_stays_on_site(self):
        self.login(self.member_id)
        token = self.csrf()
        with patch.object(FeedService, "set_like", return_value=4) as like:
            response = self.client.post(
                "/feed/5/like",
                data={"csrf_token": token, "liked": "1", "next": "https://evil.example/x"},
            )
        like.assert_called_once_with(self.member_id, 5, True)
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.headers["Location"].endswith("/feed/5"))

    def test_create_post_with_photo(self):
        self.login(self.member_id)
        token = self.csrf()
        with patch.object(FeedService, "create_post", return_value=12) as create:
            response = self.client.post(
                "/feed",
                data={
                    "csrf_token": token,
                    "caption": "Dinner",
                    "alt_text": "Plate",
                    "images": (BytesIO(_picture()), "photo.jpg"),
                },
                content_type="multipart/form-data",
            )
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.headers["Location"].endswith("/feed/12"))
        images = create.call_args.kwargs["images"]
        self.assertEqual(len(images), 1)
        self.assertEqual(images[0][1], "Plate")
        self.assertEqual(images[0][0].mime_type, "image/webp")

    def test_bad_upload_is_reported_not_saved(self):
        self.login(self.member_id)
        token = self.csrf()
        with patch.object(FeedService, "create_post") as create:
            response = self.client.post(
                "/feed",
                data={"csrf_token": token, "caption": "x", "images": (BytesIO(b"nope"), "a.jpg")},
                content_type="multipart/form-data",
                headers={"Accept": "application/json"},
            )
        self.assertEqual(response.status_code, 400)
        create.assert_not_called()

    def test_media_rejects_path_tricks_before_database(self):
        self.login(self.member_id)
        response = self.client.get("/feed/media/..%2F..%2F.env")
        self.assertEqual(response.status_code, 404)

    def test_service_permission_errors_are_not_swallowed(self):
        self.login(self.member_id)
        token = self.csrf()
        with patch.object(FeedService, "delete_post", side_effect=AuthorizationError()):
            response = self.client.post("/feed/5/delete", data={"csrf_token": token})
        self.assertEqual(response.status_code, 403)


class ShoppingSourceRecipeTemplateTests(unittest.TestCase):
    def test_list_page_names_the_source_recipe(self):
        user_id = new_uuid7()
        user = security.AuthenticatedUser(user_id, "Shopper", "s@example.test", "member", True, 0)
        app = create_app(
            {"TESTING": True, "SECRET_KEY": TestConfig.SECRET_KEY, "SESSION_COOKIE_SECURE": False},
            user_loader=lambda uid: user if uid == user_id else None,
        )
        client = app.test_client()
        with app.app_context():
            token = security.create_access_token(user_id, "member", 0)
        client.set_cookie(app.config["JWT_COOKIE_NAME"], token)
        shopping_list = ShoppingList(3, "Weekly", "open", NOW, updated_at=NOW)
        item = ShoppingListItem(
            3, RICE, "Rice", G, "g", Decimal(1), Decimal("250"), False, None,
            source_recipe_id=7, source_recipe_title="Pilaf", created_at=NOW, updated_at=NOW,
        )
        with patch.object(ShoppingService, "get_list", return_value=(shopping_list, [item])), patch.object(
            ShoppingService,
            "form_choices",
            return_value={
                "recipes": [],
                "ingredients": [
                    {"ingredient_id": RICE, "name": "Rice", "measurement_type": "mass", "default_unit_id": G}
                ],
                "units": [{"unit_id": G, "symbol": "g", "measurement_type": "mass"}],
            },
        ):
            html = client.get("/shopping-lists/3").get_data(as_text=True)
            data = client.get("/shopping-lists/3", headers={"Accept": "application/json"}).get_json()
        self.assertIn("Pilaf", html)
        self.assertIn("/recipes/7", html)
        self.assertIn("Last changed 2026-12-10 12:00", html)
        self.assertEqual(data["items"][0]["source_recipe_id"], 7)
        self.assertEqual(data["updated_at"], NOW.isoformat())


# ---------------------------------------------------------------- photo file cleanup


class FeedFileCleanupTests(unittest.TestCase):
    def setUp(self):
        self.upload_dir = Path(tempfile.mkdtemp(prefix="feed-clean-"))
        self.addCleanup(shutil.rmtree, self.upload_dir, ignore_errors=True)

    def test_upload_dir_resolution(self):
        self.assertEqual(feed_upload_dir(self.upload_dir), self.upload_dir)
        self.assertEqual(feed_upload_dir(), Path(Config.FEED_UPLOAD_DIR))
        app = create_app({"TESTING": True, "FEED_UPLOAD_DIR": self.upload_dir})
        with app.app_context():
            self.assertEqual(feed_upload_dir(), self.upload_dir)

    def test_remove_images_never_raises(self):
        key = f"{new_uuid7().hex}.webp"
        (self.upload_dir / key).write_bytes(b"x")
        with patch.object(Path, "unlink", side_effect=PermissionError("locked")):
            remove_images(self.upload_dir, [key, "missing.webp"])
        remove_images(self.upload_dir, [key, f"{new_uuid7().hex}.webp", "../secret.txt"])
        self.assertEqual(list(self.upload_dir.iterdir()), [])

    def test_seed_reset_clears_feed_rows_then_files(self):
        key = f"{new_uuid7().hex}.webp"
        keep = f"{new_uuid7().hex}.webp"
        (self.upload_dir / key).write_bytes(b"x")
        (self.upload_dir / keep).write_bytes(b"x")
        log = []

        class Cursor:
            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

            def execute(self, sql, params=None):
                log.append(sql)

            def fetchall(self):
                return [{"storage_key": key}]

        class Connection:
            def cursor(self):
                return Cursor()

            def commit(self):
                log.append("COMMIT")
                # Files must still be there until the deletion is committed.
                assert (self_dir / key).exists()

        self_dir = self.upload_dir
        reset_seeded_tables(Connection(), upload_dir=self.upload_dir)
        deletes = [sql for sql in log if sql.startswith("DELETE")]
        self.assertEqual(deletes[0], "DELETE FROM FeedPosts")
        self.assertEqual(log[-1], "COMMIT")
        self.assertFalse((self.upload_dir / key).exists())
        self.assertTrue((self.upload_dir / keep).exists())  # not ours: left alone


# ---------------------------------------------------------------- live MySQL


@unittest.skipUnless(os.getenv("RUN_MYSQL_TESTS") == "1", "set RUN_MYSQL_TESTS=1")
class FeedLiveCase(unittest.TestCase):
    def setUp(self):
        self.db = connect_from_config(
            {key: getattr(Config, key) for key in dir(Config) if key.startswith("DB_")}
        )
        self.addCleanup(self.db.close)
        self.users: list[uuid.UUID] = []
        self.addCleanup(self.remove_fixtures)
        self.upload_dir = Path(tempfile.mkdtemp(prefix="feed-test-"))
        self.author = self.new_user()
        self.viewer = self.new_user()

    def run_sql(self, sql, params=()):
        with self.db.cursor() as cursor:
            cursor.execute(sql, params)
            last, rows = cursor.lastrowid, cursor.fetchall()
        self.db.commit()
        return rows if rows else last

    def new_user(self):
        user = new_uuid7()
        self.run_sql(
            "INSERT INTO Users (user_id, full_name, normalized_email, password_hash)"
            " VALUES (%s, 'Feed Test', %s, 'test-only')",
            (uuid_to_db(user), f"feed-{uuid.uuid4()}@example.test"),
        )
        self.users.append(user)
        return user

    def remove_fixtures(self):
        self.db.rollback()
        for user in self.users:
            raw = (uuid_to_db(user),)
            self.run_sql("DELETE FROM ConsumptionEvents WHERE user_id = %s", raw)
            self.run_sql("DELETE FROM ShoppingLists WHERE user_id = %s", raw)
            self.run_sql("DELETE FROM Recipes WHERE author_id = %s", raw)
            self.run_sql("DELETE FROM Users WHERE user_id = %s", raw)  # cascades feed rows
        for path in self.upload_dir.glob("*"):
            path.unlink()
        self.upload_dir.rmdir()

    def recipe(self, status="published", author=None):
        return self.run_sql(
            "INSERT INTO Recipes (author_id, title, instructions, base_servings, status)"
            " VALUES (%s, 'Feed dish', 'Cook.', 2, %s)",
            (uuid_to_db(author or self.author), status),
        )

    def post(self, author=None, **data):
        data.setdefault("caption", "Made this")
        return FeedService.create_post(
            author or self.author, data, upload_dir=self.upload_dir, connection=self.db
        )


class FeedPostLiveTests(FeedLiveCase):
    def test_visibility_rules(self):
        public = self.post()
        private = self.post(visibility="private")
        seen = [p.post_id for p in FeedService.list_feed(self.viewer, connection=self.db)]
        self.assertIn(public, seen)
        self.assertNotIn(private, seen)
        with self.assertRaises(NotFoundError):
            FeedService.get_post(self.viewer, private, connection=self.db)
        self.assertEqual(FeedService.get_post(self.author, private, connection=self.db).post.post_id, private)

    def test_recipe_link_must_be_visible(self):
        draft = self.recipe(status="draft", author=self.viewer)
        with self.assertRaises(ValidationError):
            self.post(recipe_id=draft)
        own_draft = self.recipe(status="draft")
        self.assertTrue(self.post(recipe_id=own_draft, rating=5))

    def test_verified_cook_rules(self):
        recipe = self.recipe()
        other_recipe = self.recipe()
        event = self.run_sql(
            "INSERT INTO ConsumptionEvents (user_id, recipe_id, event_type, servings_cooked)"
            " VALUES (%s, %s, 'cooking', 2)",
            (uuid_to_db(self.author), recipe),
        )
        with self.assertRaises(ValidationError):
            self.post(recipe_id=other_recipe, consumption_event_id=event)
        with self.assertRaises(ValidationError):
            self.post(author=self.viewer, recipe_id=recipe, consumption_event_id=event)
        post_id = self.post(recipe_id=recipe, consumption_event_id=event)
        self.assertTrue(FeedService.get_post(self.author, post_id, connection=self.db).post.is_verified_cook)
        with self.assertRaises(ConflictError):
            self.post(recipe_id=recipe, consumption_event_id=event)

    def test_only_author_edits_and_recipe_delete_keeps_post(self):
        recipe = self.recipe()
        post_id = self.post(recipe_id=recipe)
        with self.assertRaises(AuthorizationError):
            FeedService.update_post(self.viewer, post_id, {"caption": "hijack"}, connection=self.db)
        self.run_sql("DELETE FROM Recipes WHERE recipe_id = %s", (recipe,))
        post = FeedService.get_post(self.author, post_id, connection=self.db).post
        self.assertIsNone(post.recipe_id)  # ON DELETE SET NULL


class FeedInteractionLiveTests(FeedLiveCase):
    def test_likes_are_idempotent_per_member(self):
        post_id = self.post()
        for _ in range(2):
            self.assertEqual(FeedService.set_like(self.viewer, post_id, True, connection=self.db), 1)
        self.assertEqual(FeedService.set_like(self.author, post_id, True, connection=self.db), 2)
        self.assertEqual(FeedService.set_like(self.viewer, post_id, False, connection=self.db), 1)
        self.assertEqual(FeedService.set_like(self.viewer, post_id, False, connection=self.db), 1)

    def test_cannot_like_or_comment_on_hidden_posts(self):
        post_id = self.post(visibility="private")
        with self.assertRaises(NotFoundError):
            FeedService.set_like(self.viewer, post_id, True, connection=self.db)
        with self.assertRaises(NotFoundError):
            FeedService.add_comment(self.viewer, post_id, "hi", connection=self.db)

    def test_comment_threads_and_soft_delete(self):
        post_id = self.post()
        top = FeedService.add_comment(self.viewer, post_id, " Nice ", connection=self.db)
        reply = FeedService.add_comment(
            self.author, post_id, "Thanks", parent_comment_id=top, connection=self.db
        )
        with self.assertRaises(ValidationError):
            FeedService.add_comment(self.viewer, post_id, "deep", parent_comment_id=reply, connection=self.db)
        other_post = self.post()
        with self.assertRaises(NotFoundError):
            FeedService.add_comment(self.viewer, other_post, "x", parent_comment_id=top, connection=self.db)
        stranger = self.new_user()
        with self.assertRaises(AuthorizationError):
            FeedService.delete_comment(stranger, post_id, top, connection=self.db)
        FeedService.delete_comment(self.author, post_id, top, connection=self.db)  # post author
        tree = FeedService.get_post(self.viewer, post_id, connection=self.db).comments
        self.assertTrue(tree[0].is_deleted)
        self.assertEqual(tree[0].body, model.DELETED_COMMENT_BODY)
        self.assertEqual([r.body for r in tree[0].replies], ["Thanks"])
        self.assertEqual(FeedService.get_post(self.viewer, post_id, connection=self.db).post.comment_count, 1)

    def test_images_cover_and_files(self):
        first = process_image(_picture())
        post_id = FeedService.create_post(
            self.author, {"caption": "pics"}, images=[(first, "One")],
            upload_dir=self.upload_dir, connection=self.db,
        )
        second_id = FeedService.add_image(
            self.author, post_id, process_image(_picture("PNG")),
            upload_dir=self.upload_dir, connection=self.db,
        )
        with self.assertRaises(AuthorizationError):
            FeedService.add_image(
                self.viewer, post_id, process_image(_picture()),
                upload_dir=self.upload_dir, connection=self.db,
            )
        FeedService.set_cover(self.author, post_id, second_id, connection=self.db)
        images = FeedService.get_post(self.author, post_id, connection=self.db).images
        self.assertEqual([img.is_cover for img in images], [False, True])
        self.assertEqual(len(list(self.upload_dir.glob("*.webp"))), 2)
        # The database itself refuses a second cover on the same post.
        with self.assertRaises(Exception):
            self.run_sql("UPDATE FeedPostImages SET is_cover = 1 WHERE post_id = %s", (post_id,))
        self.db.rollback()
        FeedService.remove_image(
            self.author, post_id, second_id, upload_dir=self.upload_dir, connection=self.db
        )
        images = FeedService.get_post(self.author, post_id, connection=self.db).images
        self.assertEqual([img.is_cover for img in images], [True])
        FeedService.delete_post(self.author, post_id, upload_dir=self.upload_dir, connection=self.db)
        self.assertEqual(list(self.upload_dir.glob("*.webp")), [])

    def test_account_deletion_cascades_feed_rows(self):
        post_id = self.post()
        FeedService.set_like(self.viewer, post_id, True, connection=self.db)
        FeedService.add_comment(self.viewer, post_id, "hello", connection=self.db)
        other = self.post(author=self.viewer)
        FeedService.set_like(self.author, other, True, connection=self.db)
        self.run_sql("DELETE FROM Users WHERE user_id = %s", (uuid_to_db(self.author),))
        self.users.remove(self.author)
        counts = self.run_sql(
            "SELECT (SELECT COUNT(*) FROM FeedPosts WHERE post_id = %s) AS posts,"
            " (SELECT COUNT(*) FROM FeedPostLikes WHERE post_id = %s) AS likes",
            (post_id, other),
        )[0]
        self.assertEqual((counts["posts"], counts["likes"]), (0, 0))

    def test_account_deletion_removes_photo_files(self):
        password = "StrongPass123!"
        self.run_sql(
            "UPDATE Users SET password_hash = %s WHERE user_id = %s",
            (security.hash_password(password), uuid_to_db(self.author)),
        )
        own = FeedService.create_post(
            self.author, {"caption": "pics"}, images=[(process_image(_picture()), None)],
            upload_dir=self.upload_dir, connection=self.db,
        )
        FeedService.add_image(
            self.author, own, process_image(_picture("PNG")),
            upload_dir=self.upload_dir, connection=self.db,
        )
        FeedService.create_post(
            self.viewer, {"caption": "theirs"}, images=[(process_image(_picture()), None)],
            upload_dir=self.upload_dir, connection=self.db,
        )
        self.assertEqual(len(list(self.upload_dir.glob("*.webp"))), 3)

        with self.assertRaises(ValidationError):  # wrong password keeps everything
            AccountService.delete_account(
                self.author, password="WrongPassword", upload_dir=self.upload_dir,
                connection=self.db,
            )
        self.assertEqual(len(list(self.upload_dir.glob("*.webp"))), 3)

        self.assertTrue(
            AccountService.delete_account(
                self.author, password=password, upload_dir=self.upload_dir,
                connection=self.db,
            )
        )
        self.users.remove(self.author)
        remaining = list(self.upload_dir.glob("*.webp"))
        self.assertEqual(len(remaining), 1)  # only the other member's photo
        rows = self.run_sql("SELECT storage_key FROM FeedPostImages WHERE storage_key = %s",
                            (remaining[0].name,))
        self.assertEqual(len(rows), 1)


class ShoppingSourceRecipeLiveTests(FeedLiveCase):
    def test_shortage_lines_remember_their_recipe(self):
        recipe = self.recipe()
        self.run_sql(
            "INSERT INTO RecipeIngredients (recipe_id, ingredient_id, unit_id, required_quantity)"
            " VALUES (%s, %s, %s, 500)",
            (recipe, RICE, G),
        )
        list_id = ShoppingService.create_list(self.author, "Weekly", connection=self.db)
        ShoppingService.add_item(
            self.author, list_id, ingredient_id=MILK, unit_id=4, quantity="1", connection=self.db
        )
        ShoppingService.add_recipe_shortages(
            self.author, recipe_id=recipe, servings=2, list_id=list_id, connection=self.db
        )
        shopping_list, items = ShoppingService.get_list(self.author, list_id, connection=self.db)
        by_id = {item.ingredient_id: item for item in items}
        self.assertEqual(by_id[RICE].source_recipe_id, recipe)
        self.assertEqual(by_id[RICE].source_recipe_title, "Feed dish")
        self.assertIsNone(by_id[MILK].source_recipe_id)
        self.assertIsNotNone(shopping_list.updated_at)
        self.assertIsNotNone(by_id[RICE].created_at)
        self.run_sql("DELETE FROM Recipes WHERE recipe_id = %s", (recipe,))
        items = ShoppingService.get_list(self.author, list_id, connection=self.db)[1]
        self.assertIsNone({i.ingredient_id: i for i in items}[RICE].source_recipe_id)


if __name__ == "__main__":
    unittest.main()
