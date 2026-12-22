"""Validation, service-unit and live MySQL tests for the recipe module (Steps 2–3).

Offline tests always run. Live tests run with RUN_MYSQL_TESTS=1 and exercise the
handwritten SQL in recipe_repository.py against a migrated MySQL database.
"""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
import json
import os
from pathlib import Path
import unittest
from unittest.mock import ANY, patch
import uuid

from smart_pantry.config import Config
from smart_pantry.core.database import connect_from_config
from smart_pantry.core.errors import (
    AuthorizationError,
    ConflictError,
    NotFoundError,
    ValidationError,
)
from smart_pantry.core.identifiers import new_uuid7, uuid_to_db
from smart_pantry.core.security import hash_password, normalize_email
from smart_pantry.models.account import DietaryTag, UserPreference
from smart_pantry.models.recipe import (
    Recipe,
    RecipeDetail,
    validate_instructions,
    validate_moderation_reason,
    validate_pagination,
    validate_prep_time,
    validate_preparation_note,
    validate_quantity,
    validate_servings,
    validate_sort_order,
    validate_tag_ids,
    validate_title,
)
from smart_pantry.repositories.preference_repository import PreferenceRepository
from smart_pantry.repositories.recipe_repository import RecipeRepository
from smart_pantry.repositories.user_repository import UserRepository
from smart_pantry.services.recipe_service import RecipeService


MATCHING_FIXTURE = json.loads(
    (Path(__file__).parent / "fixtures" / "matching_cases.json").read_text(encoding="utf-8")
)
GRAM = 1  # Unit identifier from migrations/002_reference_data.up.sql


class _FakeConnection:
    def __init__(self) -> None:
        self.committed = 0
        self.rolled_back = 0

    def commit(self) -> None:
        self.committed += 1

    def rollback(self) -> None:
        self.rolled_back += 1


def _recipe(*, author_id: uuid.UUID, status: str = "draft") -> Recipe:
    return Recipe(
        recipe_id=7,
        author_id=author_id,
        title="Soup",
        instructions="Cook it.",
        base_servings=2,
        prep_time_in_minutes=None,
        status=status,
    )


class RecipeValidationTests(unittest.TestCase):
    def test_title_and_instructions(self):
        self.assertEqual(validate_title("  Tomato Soup  "), "Tomato Soup")
        for bad in ["", "   ", "x" * 161]:
            with self.subTest(bad=bad):
                with self.assertRaises(ValidationError):
                    validate_title(bad)
        self.assertIsNone(validate_instructions("  "))
        self.assertEqual(validate_instructions("  Cook  "), "Cook")

    def test_servings_prep_time_and_pagination(self):
        self.assertEqual(validate_servings(4), 4)
        for bad in [0, -1, True, "4", 65_536]:
            with self.subTest(bad=bad):
                with self.assertRaises(ValidationError):
                    validate_servings(bad)
        self.assertIsNone(validate_prep_time(""))
        self.assertEqual(validate_prep_time(12), 12)
        with self.assertRaises(ValidationError):
            validate_prep_time(-2)
        self.assertEqual(validate_pagination(20, 0), (20, 0))
        with self.assertRaises(ValidationError):
            validate_pagination(101, 0)
        with self.assertRaises(ValidationError):
            validate_pagination(20, -1)

    def test_quantity_note_tags_sort_and_reason(self):
        self.assertEqual(validate_quantity("250.1234567"), Decimal("250.123457"))
        for bad in ["0", "-1", "abc", None, True, "100000000"]:
            with self.subTest(bad=bad):
                with self.assertRaises(ValidationError):
                    validate_quantity(bad)
        self.assertEqual(validate_preparation_note("  chopped  "), "chopped")
        self.assertEqual(validate_tag_ids([3, 1, 3, 2]), (1, 2, 3))
        with self.assertRaises(ValidationError):
            validate_tag_ids([1, 0])
        self.assertEqual(validate_sort_order(None), "title")
        with self.assertRaises(ValidationError):
            validate_sort_order("DROP TABLE Recipes")
        self.assertEqual(validate_moderation_reason("  Needs sources  "), "Needs sources")
        with self.assertRaises(ValidationError):
            validate_moderation_reason("   ")


class RecipeServiceUnitTests(unittest.TestCase):
    def setUp(self) -> None:
        self.author = new_uuid7()
        self.conn = _FakeConnection()

    def test_publish_requires_instructions_and_a_line(self):
        recipe = _recipe(author_id=self.author)
        with patch.object(RecipeRepository, "get_by_id", return_value=recipe), patch.object(
            RecipeRepository, "count_lines", return_value=0
        ):
            with self.assertRaises(ValidationError):
                RecipeService.publish_recipe(self.author, 7, connection=self.conn)
        self.assertEqual(self.conn.rolled_back, 1)
        self.assertEqual(self.conn.committed, 0)

        no_instructions = Recipe(
            recipe_id=7,
            author_id=self.author,
            title="Soup",
            instructions=None,
            base_servings=2,
            prep_time_in_minutes=None,
            status="draft",
        )
        with patch.object(RecipeRepository, "get_by_id", return_value=no_instructions):
            with self.assertRaises(ValidationError):
                RecipeService.publish_recipe(self.author, 7, connection=self.conn)

    def test_publish_sets_status_and_clears_moderation_reason(self):
        with patch.object(
            RecipeRepository, "get_by_id", return_value=_recipe(author_id=self.author)
        ), patch.object(RecipeRepository, "count_lines", return_value=2), patch.object(
            RecipeRepository, "set_status", return_value=_recipe(author_id=self.author, status="published")
        ) as set_status:
            RecipeService.publish_recipe(self.author, 7, connection=self.conn)
        set_status.assert_called_once_with(
            ANY,
            7,
            status="published",
            moderation_reason=None,
        )
        self.assertEqual(self.conn.committed, 1)

    def test_owner_only_and_no_deletion_of_published_recipes(self):
        other = _recipe(author_id=new_uuid7())
        with patch.object(RecipeRepository, "get_by_id", return_value=other):
            with self.assertRaises(AuthorizationError):
                RecipeService.update_recipe(
                    self.author,
                    7,
                    title="Soup",
                    base_servings=2,
                    connection=self.conn,
                )
        self.assertEqual(self.conn.rolled_back, 1)

        own = _recipe(author_id=self.author, status="published")
        with patch.object(RecipeRepository, "get_by_id", return_value=own):
            with self.assertRaises(ConflictError):
                RecipeService.delete_recipe(self.author, 7, connection=self.conn)
        self.assertEqual(self.conn.rolled_back, 2)

    def test_add_ingredient_rejects_incompatible_unit(self):
        with patch.object(
            RecipeRepository, "get_by_id", return_value=_recipe(author_id=self.author)
        ), patch.object(
            RecipeRepository, "ingredient_unit_is_compatible", return_value=False
        ):
            with self.assertRaises(ValidationError):
                RecipeService.add_ingredient(
                    self.author,
                    7,
                    ingredient_id=14,
                    unit_id=5,
                    required_quantity="250",
                    connection=self.conn,
                )
        self.assertEqual(self.conn.rolled_back, 1)
        self.assertEqual(self.conn.committed, 0)

    def test_search_uses_member_tags_and_allowlisted_sort(self):
        preferences = UserPreference(
            user_id=self.author,
            expiry_alert_days=7,
            preferred_sort_order="title",
            dietary_tags=(DietaryTag(tag_id=1, name="Vegan"),),
        )

        with patch.object(
            PreferenceRepository, "get_for_user", return_value=preferences
        ), patch.object(RecipeRepository, "search", return_value=([], 0)) as search:
            RecipeService.search_recipes(
                self.author, tag_ids=None, sort_order="title", connection=self.conn
            )
        self.assertEqual(search.call_args.kwargs["required_tag_ids"], (1,))
        self.assertEqual(search.call_args.kwargs["sort_order"], "title")

        with self.assertRaises(ValidationError):
            RecipeService.search_recipes(
                self.author, sort_order="1; DROP TABLE Recipes", connection=self.conn
            )

    def test_match_and_shortages_use_preferences_and_ownership(self):
        preferences = UserPreference(
            user_id=self.author,
            expiry_alert_days=14,
            preferred_sort_order="expiry",
            dietary_tags=(DietaryTag(tag_id=3, name="Gluten-Free"),),
        )
        with patch.object(
            PreferenceRepository, "get_for_user", return_value=preferences
        ), patch.object(
            RecipeRepository, "match_pantry", return_value=([], 0)
        ) as match:
            RecipeService.match_pantry(
                self.author, servings=3, tag_ids=(1, 3), title="  soup ",
                connection=self.conn,
            )
        self.assertEqual(match.call_args.kwargs["required_tag_ids"], (1, 3))
        self.assertEqual(match.call_args.kwargs["title"], "soup")
        self.assertEqual(match.call_args.kwargs["servings"], 3)
        self.assertEqual(match.call_args.kwargs["expiry_alert_days"], 14)

        detail = RecipeDetail(recipe=_recipe(author_id=self.author, status="published"))
        with patch.object(
            RecipeRepository, "get_detail", return_value=detail
        ), patch.object(
            RecipeRepository, "shopping_list_is_owned", return_value=False
        ):
            with self.assertRaises(AuthorizationError):
                RecipeService.missing_items(
                    self.author, 7, servings=2, list_id=99, connection=self.conn
                )

    def test_repository_failure_rolls_back_transaction(self):
        with patch.object(
            RecipeRepository, "get_by_id", return_value=_recipe(author_id=self.author)
        ), patch.object(RecipeRepository, "count_lines", return_value=1), patch.object(
            RecipeRepository, "set_status", side_effect=RuntimeError("simulated failure")
        ):
            with self.assertRaises(RuntimeError):
                RecipeService.publish_recipe(self.author, 7, connection=self.conn)
        self.assertEqual(self.conn.committed, 0)
        self.assertEqual(self.conn.rolled_back, 1)


@unittest.skipUnless(
    os.getenv("RUN_MYSQL_TESTS") == "1",
    "set RUN_MYSQL_TESTS=1 to run live MySQL recipe checks",
)
class LiveRecipeRepositoryTests(unittest.TestCase):
    def setUp(self) -> None:
        config = {
            "DB_HOST": Config.DB_HOST,
            "DB_PORT": Config.DB_PORT,
            "DB_NAME": Config.DB_NAME,
            "DB_USER": Config.DB_USER,
            "DB_PASSWORD": Config.DB_PASSWORD,
            "DB_CONNECT_TIMEOUT": Config.DB_CONNECT_TIMEOUT,
        }
        self.connection = connect_from_config(config)
        self.member = UserRepository.create_with_preferences(
            self.connection,
            user_id=new_uuid7(),
            full_name="Recipe Tester",
            normalized_email=normalize_email(f"recipe-{uuid.uuid4()}@example.test"),
            password_hash=hash_password("StrongPass123!"),
            role="member",
        ).user_id

    def tearDown(self) -> None:
        self.connection.rollback()
        raw_id = uuid_to_db(self.member)
        with self.connection.cursor() as cursor:
            cursor.execute("DELETE FROM PantryItems WHERE user_id = %s", (raw_id,))
            cursor.execute("DELETE FROM Recipes WHERE author_id = %s", (raw_id,))
            cursor.execute("DELETE FROM Users WHERE user_id = %s", (raw_id,))
        self.connection.commit()
        self.connection.close()

    def test_authoring_publication_search_and_shortages(self):
        conn = self.connection
        created = RecipeService.create_recipe(
            self.member,
            title="  Tomato Soup  ",
            base_servings=2,
            instructions="Cook the tomatoes.",
            prep_time_in_minutes=15,
            connection=conn,
        )
        self.assertEqual(created.title, "Tomato Soup")
        self.assertEqual(created.status, "draft")

        with self.assertRaises(ValidationError):
            RecipeService.publish_recipe(self.member, created.recipe_id, connection=conn)

        RecipeService.add_ingredient(
            self.member,
            created.recipe_id,
            ingredient_id=14,
            unit_id=1,
            required_quantity="500",
            connection=conn,
        )
        RecipeService.replace_dietary_tags(
            self.member, created.recipe_id, tag_ids=(1,), connection=conn
        )
        published = RecipeService.publish_recipe(
            self.member, created.recipe_id, connection=conn
        )
        self.assertTrue(published.is_published)

        detail = RecipeService.get_recipe(
            created.recipe_id, viewer_id=self.member, connection=conn
        )
        self.assertEqual(detail.ingredients[0].ingredient_id, 14)
        self.assertEqual(tuple(tag.tag_id for tag in detail.dietary_tags), (1,))

        found, total = RecipeService.search_recipes(
            None, tag_ids=(1,), connection=conn
        )
        self.assertGreaterEqual(total, 1)
        self.assertTrue(any(r.recipe_id == created.recipe_id for r in found))

        with self.connection.cursor() as cursor:
            cursor.execute(
                """INSERT INTO PantryItems
                   (user_id, ingredient_id, unit_id, initial_quantity,
                    remaining_quantity, storage_location, expiration_date)
                   VALUES (%s, 14, 1, 1000, 1000, 'Fridge', %s)""",
                (uuid_to_db(self.member), date.today() + timedelta(days=2)),
            )
        matches, _ = RecipeService.match_pantry(
            self.member, servings=2, title="Tomato Soup", connection=conn
        )
        match = next(m for m in matches if m.recipe.recipe_id == created.recipe_id)
        self.assertTrue(match.full_match)

        shortages = RecipeService.missing_items(
            self.member, created.recipe_id, servings=6, connection=conn
        )
        self.assertEqual(shortages[0].ingredient_id, 14)
        self.assertEqual(shortages[0].quantity, Decimal("500.000000"))

    def test_edit_ingredient_line(self):
        """FR-08: owners change a line; bad units, strangers, and missing lines fail."""
        conn = self.connection
        recipe_id = self._published("Editable", ((1, GRAM, 100),))

        def edit(user=self.member, ingredient=1, unit=2, quantity="0.5"):
            return RecipeService.update_ingredient(
                user, recipe_id, ingredient, unit_id=unit,
                required_quantity=quantity, preparation_note="rinsed", connection=conn,
            )

        edit()
        edit()  # Saving unchanged values is not an error.
        for error, changes in (
            (ValidationError, {"unit": 4}),
            (ValidationError, {"quantity": "0"}),
            (NotFoundError, {"ingredient": 2}),
            (AuthorizationError, {"user": new_uuid7()}),
        ):
            with self.subTest(changes), self.assertRaises(error):
                edit(**changes)
        (line,) = RecipeRepository.list_ingredients(conn, recipe_id)
        self.assertEqual(
            (line.unit_id, line.required_quantity, line.preparation_note),
            (2, Decimal("0.5"), "rinsed"),
        )

    def _published(self, title, lines, *, prep=10, servings=2):
        """Insert a published recipe with (ingredient, unit, quantity) lines."""
        with self.connection.cursor() as cursor:
            cursor.execute(
                """INSERT INTO Recipes (author_id, title, instructions, base_servings,
                                        prep_time_in_minutes, status)
                   VALUES (%s, %s, 'Cook.', %s, %s, 'published')""",
                (uuid_to_db(self.member), title, servings, prep),
            )
            recipe_id = cursor.lastrowid
            for ingredient_id, unit_id, quantity in lines:
                cursor.execute(
                    """INSERT INTO RecipeIngredients
                       (recipe_id, ingredient_id, unit_id, required_quantity)
                       VALUES (%s, %s, %s, %s)""",
                    (recipe_id, ingredient_id, unit_id, quantity),
                )
        return recipe_id

    def _lot(self, ingredient_id, unit_id, remaining, days, *, user=None):
        """Insert a pantry lot expiring ``days`` from MySQL's current date."""
        with self.connection.cursor() as cursor:
            cursor.execute(
                """INSERT INTO PantryItems
                   (user_id, ingredient_id, unit_id, initial_quantity,
                    remaining_quantity, storage_location, expiration_date)
                   VALUES (%s, %s, %s, 9999, %s, 'Pantry',
                           DATE_ADD(CURDATE(), INTERVAL %s DAY))""",
                (uuid_to_db(user or self.member), ingredient_id, unit_id, remaining, days),
            )

    def _clear_pantry(self):
        with self.connection.cursor() as cursor:
            cursor.execute(
                "DELETE FROM PantryItems WHERE user_id = %s", (uuid_to_db(self.member),)
            )

    def test_match_agrees_with_hand_worked_fixture(self):
        """NFR-07: Q-03 and Q-04 both reproduce the independently worked amounts."""
        for case in MATCHING_FIXTURE["cases"]:
            with self.subTest(case["name"]):
                self._clear_pantry()
                for lot in case["lots"]:
                    self._lot(*lot)
                recipe_id = self._published(
                    "Fixture", case["lines"], servings=case["base_servings"]
                )
                expected = {
                    int(key): tuple(Decimal(value) for value in values)
                    for key, values in case["expected"].items()
                }
                missing = {key: row[2] for key, row in expected.items() if row[2] > 0}

                match = RecipeService.match_recipe(
                    self.member, recipe_id, servings=case["servings"],
                    connection=self.connection,
                )
                self.assertEqual(
                    {
                        line.ingredient_id: (
                            line.required_quantity,
                            line.available_quantity,
                            line.shortage_quantity,
                        )
                        for line in match.lines
                    },
                    expected,
                )
                self.assertEqual(
                    (match.full_match, match.shortage_line_count),
                    (not missing, len(missing)),
                )
                shortages = RecipeService.missing_items(
                    self.member, recipe_id, servings=case["servings"],
                    connection=self.connection,
                )
                self.assertEqual({s.ingredient_id: s.quantity for s in shortages}, missing)

    def test_match_ranking_fixture(self):
        """FR-10/NFR-07: order, expired stock, and expiring use match the hand-worked cases."""
        with self.connection.cursor() as cursor:
            cursor.execute(
                "UPDATE UserPreferences SET expiry_alert_days = 7 WHERE user_id = %s",
                (uuid_to_db(self.member),),
            )
        for case in MATCHING_FIXTURE["ranking"]["cases"]:
            with self.subTest(case["name"]):
                self._clear_pantry()
                for lot in case["lots"]:
                    self._lot(*lot)
                key = f"rank{uuid.uuid4().hex}"
                expected = []
                for position, recipe in enumerate(case["recipes"]):
                    # Reverse titles so the alphabetical tie-break cannot hide a bug.
                    recipe_id = self._published(
                        f"{key} {chr(ord('Z') - position)}", recipe["lines"], servings=1
                    )
                    expected.append((recipe_id, *recipe["expected"]))
                found, _ = RecipeService.match_pantry(
                    self.member, servings=1, title=key, connection=self.connection
                )
                self.assertEqual(
                    [
                        (m.recipe.recipe_id, m.full_match, m.shortage_line_count,
                         m.expiring_line_count)
                        for m in found
                    ],
                    expected,
                )

    def test_match_applies_dietary_fixture(self):
        """FR-10/NFR-07: a recipe must carry every tag saved by the member."""
        key = f"diet{uuid.uuid4().hex}"
        names = {}
        with self.connection.cursor() as cursor:
            for name, tags in MATCHING_FIXTURE["dietary"]["recipes"].items():
                recipe_id = self._published(f"{key} {name}", ((1, GRAM, 1),))
                names[recipe_id] = name
                for tag_id in tags:
                    cursor.execute(
                        "INSERT INTO RecipeDietaryTags (recipe_id, tag_id) VALUES (%s, %s)",
                        (recipe_id, tag_id),
                    )
            for case in MATCHING_FIXTURE["dietary"]["expected"]:
                with self.subTest(case["member_tags"]):
                    raw_id = uuid_to_db(self.member)
                    cursor.execute("DELETE FROM UserDietaryTags WHERE user_id = %s", (raw_id,))
                    for tag_id in case["member_tags"]:
                        cursor.execute(
                            "INSERT INTO UserDietaryTags (user_id, tag_id) VALUES (%s, %s)",
                            (raw_id, tag_id),
                        )
                    found, total = RecipeService.match_pantry(
                        self.member, servings=1, title=key, connection=self.connection
                    )
                    self.assertEqual(
                        {names[m.recipe.recipe_id] for m in found}, set(case["recipes"])
                    )
                    self.assertEqual(total, len(case["recipes"]))

    def test_match_ignores_other_members_stock(self):
        """FR-10: another member's pantry never makes a recipe cookable."""
        other = new_uuid7()
        with self.connection.cursor() as cursor:  # Rolled back in tearDown.
            cursor.execute(
                """INSERT INTO Users (user_id, full_name, normalized_email, password_hash)
                   VALUES (%s, 'Other', %s, 'test-only')""",
                (uuid_to_db(other), f"other-{uuid.uuid4()}@example.test"),
            )
        self._lot(1, GRAM, 1000, 2, user=other)
        recipe_id = self._published("Private stock", ((1, GRAM, 100),))
        match = RecipeService.match_recipe(
            self.member, recipe_id, servings=2, connection=self.connection
        )
        self.assertEqual(
            (match.full_match, match.expiring_line_count, match.lines[0].available_quantity),
            (False, 0, Decimal(0)),
        )

    def test_match_ranks_and_paginates_whole_recipes(self):
        """FR-10: rank by cookability, shortages, then expiry use; pages count recipes."""
        conn = self.connection
        # Rice (1) and pasta (2) keep; flour (3) expires soon.
        for ingredient_id, days in ((1, None), (2, None), (3, 2)):
            self._lot(ingredient_id, GRAM, 1000, days)
        key = f"rank{uuid.uuid4().hex}"
        # Titles run opposite to the expected ranking.
        two_missing = self._published(f"{key} A", ((1, 1, 5000), (2, 1, 5000), (3, 1, 10)))
        one_missing = self._published(f"{key} B", ((1, 1, 5000), (2, 1, 10), (3, 1, 10)))
        cookable = self._published(f"{key} C", ((1, 1, 10), (2, 1, 10)))
        cookable_expiring = self._published(
            f"{key} D", ((1, 1, 10), (2, 1, 10), (3, 1, 10))
        )
        slow = self._published(f"{key} E", ((1, 1, 10), (2, 1, 10)), prep=90)
        self._published(f"{key} F", ())

        def page(limit, offset, **filters):
            found, total = RecipeService.match_pantry(
                self.member, servings=2, title=key, limit=limit, offset=offset,
                connection=conn, **filters,
            )
            return [(m.recipe.recipe_id, len(m.lines)) for m in found], total

        self.assertEqual(
            page(2, 0), ([(cookable_expiring, 3), (cookable, 2)], 5)
        )
        self.assertEqual(page(2, 2), ([(slow, 2), (one_missing, 3)], 5))
        self.assertEqual(page(2, 4), ([(two_missing, 3)], 5))
        self.assertEqual(page(2, 6), ([], 5))
        self.assertEqual(page(20, 0, max_prep_time=30)[1], 4)
        self.assertEqual(page(20, 0, tag_ids=(1,)), ([], 0))

        single = RecipeService.match_recipe(
            self.member, two_missing, servings=2, connection=conn
        )
        self.assertEqual((single.shortage_line_count, len(single.lines)), (2, 3))


if __name__ == "__main__":
    unittest.main()
