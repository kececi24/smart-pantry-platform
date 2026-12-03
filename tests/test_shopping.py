"""Shopping tests: validation, shortages (NFR-07), purchase reliability (NFR-08).

The live tests commit small fixtures and remove them afterwards. Use a test database.
"""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
import json
import os
from pathlib import Path
import re
import threading
import unittest
from unittest.mock import patch
import uuid

from smart_pantry import create_app
from smart_pantry.config import Config, TestConfig
from smart_pantry.core.database import connect_from_config
from smart_pantry.core.errors import ConflictError, NotFoundError, ValidationError
from smart_pantry.core.identifiers import new_uuid7, uuid_to_db
from smart_pantry.core.security import create_access_token
from smart_pantry.models import shopping as model
from smart_pantry.repositories.shopping_repository import ShoppingRepository
from smart_pantry.services.pantry_service import PantryService
from smart_pantry.services.shopping_service import ShoppingService as Service

FIXTURE = json.loads(
    (Path(__file__).parent / "fixtures" / "matching_cases.json").read_text(encoding="utf-8")
)
TODAY = date(2026, 12, 3)
# Identifiers from migrations/002_reference_data.up.sql
G, KG, ML, CUP, PC, DOZEN = 1, 2, 4, 8, 9, 10
RICE, PASTA, FLOUR, MILK, EGG = 1, 2, 3, 7, 9


class ShoppingValidationTests(unittest.TestCase):
    def test_other_bad_input(self):
        cases = [
            (model.validate_title, "  "),
            (model.validate_title, "x" * 121),
            (model.validate_title, 5),
            (model.validate_status, "deleted"),
            (model.validate_servings, "0"),
            (model.validate_servings, "1.5"),
            (model.validate_purchased_flag, "maybe"),
        ]
        for check, value in cases:
            with self.subTest(check=check.__name__, value=value):
                with self.assertRaises(ValidationError):
                    check(value)
        with self.assertRaises(ValidationError):
            model.validate_id("1 OR 1=1", "unit_id")

    def test_conversion_rounds_up(self):
        self.assertEqual(model.convert_up(Decimal(500), Decimal(1), Decimal(1000)), Decimal("0.5"))
        self.assertEqual(
            model.convert_up(Decimal(1), Decimal(1), Decimal(3)), Decimal("0.333334")
        )


@unittest.skipUnless(os.getenv("RUN_MYSQL_TESTS") == "1", "set RUN_MYSQL_TESTS=1")
class LiveCase(unittest.TestCase):
    def connect(self):
        connection = connect_from_config(
            {key: getattr(Config, key) for key in dir(Config) if key.startswith("DB_")}
        )
        self.addCleanup(connection.close)
        return connection

    def setUp(self):
        self.db = self.connect()
        self.users = []
        self.addCleanup(self.remove_fixtures)
        self.user = self.new_user()

    def run_sql(self, sql, params=()):
        with self.db.cursor() as cursor:
            cursor.execute(sql, params)
            last, rows = cursor.lastrowid, cursor.fetchall()
        self.db.commit()
        return rows if rows else last

    def count(self, table, user=None):
        return self.run_sql(
            f"SELECT COUNT(*) AS n FROM {table} WHERE user_id = %s",
            (uuid_to_db(user or self.user),),
        )[0]["n"]

    def new_user(self):
        user = new_uuid7()
        self.run_sql(
            "INSERT INTO Users (user_id, full_name, normalized_email, password_hash)"
            " VALUES (%s, 'Shopping Test', %s, 'test-only')",
            (uuid_to_db(user), f"shop-{uuid.uuid4()}@example.test"),
        )
        self.users.append(user)
        return user

    def remove_fixtures(self):
        self.db.rollback()
        for user in self.users:
            raw = (uuid_to_db(user),)
            self.run_sql("DELETE FROM ShoppingLists WHERE user_id = %s", raw)
            self.run_sql("DELETE FROM PantryItems WHERE user_id = %s", raw)
            self.run_sql("DELETE FROM Recipes WHERE author_id = %s", raw)
            self.run_sql("DELETE FROM Users WHERE user_id = %s", raw)

    def lot(self, ingredient, unit, remaining, expires=None, user=None):
        return self.run_sql(
            "INSERT INTO PantryItems (user_id, ingredient_id, unit_id, initial_quantity,"
            " remaining_quantity, storage_location, expiration_date)"
            " VALUES (%s, %s, %s, 9999, %s, 'Pantry', %s)",
            (uuid_to_db(user or self.user), ingredient, unit, remaining, expires),
        )

    def recipe(self, lines, servings=2, status="published", author=None):
        recipe_id = self.run_sql(
            "INSERT INTO Recipes (author_id, title, instructions, base_servings, status)"
            " VALUES (%s, 'Test dish', 'Cook.', %s, %s)",
            (uuid_to_db(author or self.user), servings, status),
        )
        for ingredient, unit, quantity in lines:
            self.run_sql(
                "INSERT INTO RecipeIngredients (recipe_id, ingredient_id, unit_id,"
                " required_quantity) VALUES (%s, %s, %s, %s)",
                (recipe_id, ingredient, unit, quantity),
            )
        return recipe_id

    def make_list(self, *items, user=None):
        user = user or self.user
        list_id = Service.create_list(user, "Weekly", connection=self.db)
        for ingredient, unit, quantity in items:
            Service.add_item(
                user, list_id, ingredient_id=ingredient, unit_id=unit,
                quantity=quantity, connection=self.db,
            )
        return list_id

    def items(self, list_id):
        rows = Service.get_list(self.user, list_id, connection=self.db)[1]
        return {row.ingredient_id: row for row in rows}

    def confirm(self, list_id, ingredient=RICE, user=None, connection=None, **kwargs):
        return Service.confirm_purchase(
            user or self.user, list_id, ingredient,
            storage_location=kwargs.pop("storage_location", "Shelf"),
            connection=connection or self.db, **kwargs,
        )


class ListTests(LiveCase):
    def test_list_lifecycle(self):
        list_id = self.make_list((RICE, G, "500"))
        Service.rename_list(self.user, list_id, "  Party ", connection=self.db)
        Service.set_status(self.user, list_id, "archived", connection=self.db)
        self.assertEqual(Service.list_lists(self.user, connection=self.db), [])
        archived = Service.list_lists(self.user, "archived", connection=self.db)
        self.assertEqual((archived[0].title, archived[0].item_count), ("Party", 1))
        with self.assertRaises(ConflictError):
            Service.add_item(self.user, list_id, ingredient_id=PASTA, unit_id=G,
                             quantity="1", connection=self.db)
        Service.set_status(self.user, list_id, "open", connection=self.db)
        Service.delete_list(self.user, list_id, connection=self.db)
        with self.assertRaises(NotFoundError):
            Service.get_list(self.user, list_id, connection=self.db)

    def test_deleting_list_keeps_confirmed_food(self):
        list_id = self.make_list((RICE, G, "500"))
        self.confirm(list_id)
        Service.delete_list(self.user, list_id, connection=self.db)
        self.assertEqual(self.count("PantryItems"), 1)

    def test_item_rules(self):
        list_id = self.make_list((RICE, G, "500"))
        Service.add_item(self.user, list_id, ingredient_id=RICE, unit_id=KG,
                         quantity="1", connection=self.db)
        merged = self.items(list_id)[RICE]
        self.assertEqual((merged.quantity, merged.unit_id), (Decimal(1500), G))
        with self.assertRaises(ValidationError):  # incompatible unit, row unchanged
            Service.add_item(self.user, list_id, ingredient_id=RICE, unit_id=ML,
                             quantity="1", connection=self.db)
        with self.assertRaises(ValidationError):  # sum does not fit the column
            Service.add_item(self.user, list_id, ingredient_id=RICE, unit_id=G,
                             quantity="99999999", connection=self.db)
        self.assertEqual(self.items(list_id)[RICE].quantity, Decimal(1500))
        with self.assertRaises(ValidationError):
            Service.add_item(self.user, list_id, ingredient_id=PASTA, unit_id=ML,
                             quantity="1", connection=self.db)
        with self.assertRaises(ValidationError):
            Service.add_item(self.user, list_id, ingredient_id=999999, unit_id=G,
                             quantity="1", connection=self.db)
        Service.edit_item(self.user, list_id, RICE, unit_id=KG, quantity="2", connection=self.db)
        self.assertEqual((self.items(list_id)[RICE].unit_id, self.items(list_id)[RICE].quantity),
                         (KG, Decimal(2)))
        Service.remove_item(self.user, list_id, RICE, connection=self.db)
        self.assertEqual(self.items(list_id), {})

    def test_adding_to_purchased_row_is_rejected(self):
        list_id = self.make_list((RICE, G, "5"))
        Service.mark_item(self.user, list_id, RICE, True, connection=self.db)
        with self.assertRaises(ConflictError):
            self.make_list_add(list_id)
        self.confirm(list_id)
        with self.assertRaises(ConflictError):
            self.make_list_add(list_id)
        self.assertEqual(self.items(list_id)[RICE].quantity, Decimal(5))

    def make_list_add(self, list_id):
        Service.add_item(self.user, list_id, ingredient_id=RICE, unit_id=G,
                         quantity="1", connection=self.db)

    def test_repository_writes_check_owner(self):
        """NFR-02: the SQL itself refuses another owner, even without the service."""
        list_id = self.make_list((RICE, G, "5"))
        other, repo = self.new_user(), ShoppingRepository
        repo.update_item(self.db, other, list_id, RICE, unit_id=G, quantity=Decimal(9))
        repo.set_purchased(self.db, other, list_id, RICE, True)
        repo.delete_item(self.db, other, list_id, RICE)
        repo.update_list(self.db, other, list_id, title="x", status="archived")
        repo.delete_list(self.db, other, list_id)
        with self.assertRaises(ConflictError):
            repo.link_lot(self.db, other, list_id, RICE, self.lot(RICE, G, "1"))
        self.db.commit()
        row = self.items(list_id)[RICE]
        self.assertEqual((row.quantity, row.state), (Decimal(5), "pending"))

    def test_marking_creates_no_stock(self):
        list_id = self.make_list((RICE, G, "500"))
        Service.mark_item(self.user, list_id, RICE, "1", connection=self.db)
        self.assertEqual(self.items(list_id)[RICE].state, "purchased")
        self.assertEqual(self.count("PantryItems"), 0)

    def test_other_user_cannot_reach_list(self):
        list_id = self.make_list((RICE, G, "500"))
        other = self.new_user()
        calls = [
            lambda: Service.get_list(other, list_id, connection=self.db),
            lambda: Service.rename_list(other, list_id, "x", connection=self.db),
            lambda: Service.set_status(other, list_id, "archived", connection=self.db),
            lambda: Service.delete_list(other, list_id, connection=self.db),
            lambda: Service.add_item(other, list_id, ingredient_id=PASTA, unit_id=G,
                                     quantity="1", connection=self.db),
            lambda: Service.edit_item(other, list_id, RICE, unit_id=G, quantity="1",
                                      connection=self.db),
            lambda: Service.mark_item(other, list_id, RICE, "1", connection=self.db),
            lambda: Service.remove_item(other, list_id, RICE, connection=self.db),
            lambda: self.confirm(list_id, user=other),
        ]
        for call in calls:
            with self.assertRaises(NotFoundError):
                call()
        self.assertEqual(self.items(list_id)[RICE].quantity, Decimal(500))
        self.assertEqual(self.count("PantryItems", other), 0)


class ShortageTests(LiveCase):
    def needs(self, recipe_id, servings):
        rows = Service.recipe_needs(
            self.user, recipe_id, servings, current_date=TODAY, connection=self.db
        )[1]
        self.db.rollback()
        return {row.ingredient_id: row for row in rows}

    def missing(self, recipe_id, servings):
        rows = self.needs(recipe_id, servings).values()
        return {r.ingredient_id: (r.missing, r.unit_id) for r in rows if r.missing > 0}

    def test_hand_worked_fixture(self):
        for case in FIXTURE["cases"]:
            with self.subTest(case["name"]):
                self.user = self.new_user()
                for ingredient, unit, amount, days in case["lots"]:
                    expires = None if days is None else TODAY + timedelta(days=days)
                    self.lot(ingredient, unit, amount, expires)
                recipe = self.recipe(case["lines"], servings=case["base_servings"])
                expected = {
                    int(key): tuple(Decimal(v) for v in values)
                    for key, values in case["expected"].items()
                }
                found = self.needs(recipe, case["servings"])
                self.assertEqual(
                    {k: (n.required, n.available, n.missing) for k, n in found.items()}, expected
                )
                # The saved list must agree with the calculation (FR-13).
                list_id, _ = self.merge(recipe, case["servings"])
                saved = {} if list_id is None else {
                    k: row.quantity for k, row in self.items(list_id).items()
                }
                self.assertEqual(saved, {k: v[2] for k, v in expected.items() if v[2] > 0})

    def test_dietary_filter(self):
        author = self.new_user()
        ids = {}
        for name, tags in FIXTURE["dietary"]["recipes"].items():
            ids[self.recipe([(RICE, G, "1")], author=author)] = name
            for tag in tags:
                self.run_sql("INSERT INTO RecipeDietaryTags (recipe_id, tag_id) VALUES (%s, %s)",
                             (list(ids)[-1], tag))
        for case in FIXTURE["dietary"]["expected"]:
            member = self.new_user()
            for tag in case["member_tags"]:
                self.run_sql("INSERT INTO UserDietaryTags (user_id, tag_id) VALUES (%s, %s)",
                             (uuid_to_db(member), tag))
            rows = ShoppingRepository.visible_recipes(self.db, member)
            found = {ids[r["recipe_id"]] for r in rows if r["recipe_id"] in ids}
            self.db.rollback()
            self.assertEqual(found, set(case["recipes"]), case)

    def test_incompatible_units(self):
        bad = self.recipe([(RICE, ML, "100")])
        with self.assertRaises(ValidationError):
            self.merge(bad)
        good = self.recipe([(RICE, G, "100")])
        self.lot(RICE, ML, "60")  # never added to grams
        self.assertEqual(self.missing(good, 2), {RICE: (Decimal(100), G)})

    def merge(self, recipe_id, servings=2, list_id=None, user=None):
        return Service.add_recipe_shortages(
            user or self.user, recipe_id=recipe_id, servings=servings, list_id=list_id,
            current_date=TODAY, connection=self.db,
        )

    def test_scales_servings_and_converts_units(self):
        recipe = self.recipe([(RICE, KG, "0.4"), (MILK, CUP, "1"), (EGG, DOZEN, "0.5")])
        self.assertEqual(
            self.missing(recipe, 3),
            {RICE: (Decimal(600), G), MILK: (Decimal(375), ML), EGG: (Decimal(9), PC)},
        )

    def test_adds_lots_in_different_units(self):
        recipe = self.recipe([(RICE, G, "1000")])
        self.lot(RICE, G, "150")
        self.lot(RICE, KG, "0.25")
        self.assertEqual(self.missing(recipe, 2), {RICE: (Decimal(600), G)})

    def test_date_boundaries(self):
        recipe = self.recipe([(RICE, G, "100")])
        self.lot(RICE, G, "10", TODAY - timedelta(days=1))  # expired: ignored
        self.lot(RICE, G, "20", TODAY)  # last day: counts
        self.lot(RICE, G, "30", None)  # unknown: counts
        self.assertEqual(self.missing(recipe, 2), {RICE: (Decimal(50), G)})

    def test_ignores_empty_lots_and_other_users(self):
        recipe = self.recipe([(RICE, G, "100")])
        self.lot(RICE, G, "0")
        self.lot(RICE, G, "500", user=self.new_user())
        self.assertEqual(self.missing(recipe, 2), {RICE: (Decimal(100), G)})

    def test_exact_stock_is_not_a_shortage(self):
        recipe = self.recipe([(RICE, G, "100")])
        self.lot(RICE, G, "100")
        self.assertEqual(self.missing(recipe, 2), {})
        self.assertEqual(self.merge(recipe), (None, []))
        self.assertEqual(self.count("ShoppingLists"), 0)

    def test_thirds_match_cooking_rounding(self):
        recipe = self.recipe([(RICE, G, "100")], servings=3)
        self.assertEqual(self.missing(recipe, 1), {RICE: (Decimal("33.333333"), G)})
        self.lot(RICE, G, "33.333333")
        self.assertEqual(self.missing(recipe, 1), {})

    def test_new_list(self):
        list_id, missing = self.merge(self.recipe([(RICE, G, "100"), (PASTA, G, "50")]))
        self.assertEqual(len(missing), 2)
        self.assertEqual(set(self.items(list_id)), {RICE, PASTA})

    def test_merge_keeps_existing_unit(self):
        list_id = self.make_list((RICE, KG, "1"))
        self.merge(self.recipe([(RICE, G, "500")]), list_id=list_id)
        row = self.items(list_id)[RICE]
        self.assertEqual((row.quantity, row.unit_id), (Decimal("1.5"), KG))

    def test_purchased_row_blocks_whole_merge(self):
        list_id = self.make_list((RICE, G, "1"))
        Service.mark_item(self.user, list_id, RICE, True, connection=self.db)
        with self.assertRaisesRegex(ConflictError, "Rice"):
            self.merge(self.recipe([(RICE, G, "5"), (PASTA, G, "5")]), list_id=list_id)
        self.assertEqual(set(self.items(list_id)), {RICE})

    def test_archived_list_is_rejected(self):
        list_id = self.make_list()
        Service.set_status(self.user, list_id, "archived", connection=self.db)
        with self.assertRaises(ConflictError):
            self.merge(self.recipe([(RICE, G, "5")]), list_id=list_id)

    def test_other_users_draft_is_hidden(self):
        draft = self.recipe([(RICE, G, "5")], status="draft", author=self.new_user())
        with self.assertRaises(NotFoundError):
            self.merge(draft)

    def test_two_merges_at_once_both_count(self):
        list_id = self.make_list((RICE, G, "1"))
        recipe = self.recipe([(RICE, G, "100")])
        run_together(
            [self.connect(), self.connect()],
            lambda conn: Service.add_recipe_shortages(
                self.user, recipe_id=recipe, servings=2, list_id=list_id,
                current_date=TODAY, connection=conn,
            ),
        )
        self.assertEqual(self.items(list_id)[RICE].quantity, Decimal(201))


def run_together(connections, work):
    barrier, results = threading.Barrier(len(connections)), []

    def job(connection):
        # A read first, as the login check does, opens each transaction's snapshot.
        with connection.cursor() as cursor:
            cursor.execute("SELECT COUNT(*) FROM Users")
        barrier.wait()
        try:
            results.append(work(connection))
        except Exception as exc:
            results.append(exc)

    threads = [threading.Thread(target=job, args=(c,)) for c in connections]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(30)
    errors = [r for r in results if isinstance(r, Exception)]
    if errors or len(results) != len(connections):
        raise AssertionError(f"unexpected results: {results}")
    return results


class PurchaseTests(LiveCase):
    def test_confirm_creates_matching_lot(self):
        list_id = self.make_list((RICE, KG, "1.5"))
        result = self.confirm(list_id, expiration_date="2027-01-31")
        lot = self.run_sql(
            "SELECT * FROM PantryItems WHERE pantry_item_id = %s", (result.pantry_item_id,)
        )[0]
        self.assertTrue(result.created)
        self.assertEqual(
            (lot["user_id"], lot["ingredient_id"], lot["unit_id"], lot["initial_quantity"],
             lot["remaining_quantity"], lot["storage_location"], lot["expiration_date"]),
            (uuid_to_db(self.user), RICE, KG, Decimal("1.5"), Decimal("1.5"), "Shelf",
             date(2027, 1, 31)),
        )
        self.assertEqual(self.items(list_id)[RICE].state, "confirmed")

    def test_repeat_returns_same_lot(self):
        list_id = self.make_list((RICE, G, "1"))
        first, again = self.confirm(list_id), self.confirm(list_id)
        Service.set_status(self.user, list_id, "archived", connection=self.db)
        archived = self.confirm(list_id)
        self.assertFalse(again.created or archived.created)
        self.assertEqual({r.pantry_item_id for r in (first, again, archived)},
                         {first.pantry_item_id})
        self.assertEqual(self.count("PantryItems"), 1)

    def test_failure_after_stock_rolls_both_back(self):
        list_id = self.make_list((RICE, G, "1"))
        with patch.object(ShoppingRepository, "link_lot", side_effect=RuntimeError("boom")) as link:
            with self.assertRaises(RuntimeError):
                self.confirm(list_id)
        link.assert_called_once()  # the lot really was inserted before the failure
        self.assertEqual(self.count("PantryItems"), 0)
        self.assertEqual(self.items(list_id)[RICE].state, "pending")
        self.assertTrue(self.confirm(list_id).created)

    def test_failure_after_link_rolls_both_back(self):
        list_id = self.make_list((RICE, G, "1"))
        real = ShoppingRepository.link_lot

        def link_then_fail(*args):
            real(*args)
            raise RuntimeError("boom")

        with patch.object(ShoppingRepository, "link_lot", side_effect=link_then_fail):
            with self.assertRaises(RuntimeError):
                self.confirm(list_id)
        self.assertEqual(self.count("PantryItems"), 0)
        self.assertEqual(self.items(list_id)[RICE].state, "pending")

    def test_simultaneous_confirmations(self):
        for _ in range(10):
            list_id = self.make_list((RICE, G, "1"))
            before = self.count("PantryItems")
            results = run_together(
                [self.connect(), self.connect()],
                lambda conn: self.confirm(list_id, connection=conn),
            )
            self.assertEqual(sorted(r.created for r in results), [False, True])
            self.assertEqual(len({r.pantry_item_id for r in results}), 1)
            self.assertEqual(self.count("PantryItems"), before + 1)

    def test_pantry_module_sees_and_protects_the_lot(self):
        list_id = self.make_list((RICE, KG, "1.5"))
        lot_id = self.confirm(list_id).pantry_item_id
        pantry = PantryService(connection_provider=lambda: self.db)
        lot = pantry.get_lot(self.user, lot_id)
        self.assertEqual((lot.remaining_quantity, lot.purchase_ref_count), (Decimal("1.5"), 1))
        totals = pantry.inventory_summary(self.user).ingredient_totals
        self.assertEqual([(t.ingredient_id, t.usable_quantity) for t in totals],
                         [(RICE, Decimal(1500))])
        self.run_sql("UPDATE PantryItems SET remaining_quantity = 0 WHERE pantry_item_id = %s",
                     (lot_id,))
        with self.assertRaises(ConflictError):
            pantry.delete_lot(self.user, lot_id)

    def test_confirmed_item_cannot_change(self):
        list_id = self.make_list((RICE, G, "1"))
        self.confirm(list_id)
        for call in (
            lambda: Service.edit_item(self.user, list_id, RICE, unit_id=G, quantity="2",
                                      connection=self.db),
            lambda: Service.mark_item(self.user, list_id, RICE, "0", connection=self.db),
            lambda: Service.remove_item(self.user, list_id, RICE, connection=self.db),
        ):
            with self.assertRaises(ConflictError):
                call()

    def test_bad_quantities_are_rejected(self):
        list_id = self.make_list()
        for value in ("0", "-1", "abc", "", None, "NaN", "Infinity", "1e99", "0.0000001"):
            with self.subTest(value=value), self.assertRaises(ValidationError):
                Service.add_item(self.user, list_id, ingredient_id=RICE, unit_id=G,
                                 quantity=value, connection=self.db)
        self.assertEqual(self.items(list_id), {})

    def test_bad_input_changes_nothing(self):
        list_id = self.make_list((RICE, G, "1"))
        with self.assertRaises(ValidationError):
            self.confirm(list_id, expiration_date="2026-02-30")
        with self.assertRaises(ValidationError):
            self.confirm(list_id, storage_location=" ")
        with self.assertRaises(ValidationError):
            self.confirm(list_id, expiration_date="soon")
        self.assertEqual(self.count("PantryItems"), 0)


class RouteTests(LiveCase):
    def setUp(self):
        super().setUp()
        self.app = create_app(TestConfig)
        self.client = self.sign_in(self.user)

    def sign_in(self, user):
        client = self.app.test_client()
        with self.app.app_context():
            token = create_access_token(user, "member", 0)
        client.set_cookie(self.app.config["JWT_COOKIE_NAME"], token)
        return client

    def csrf(self, client):
        html = client.get("/shopping-lists").get_data(as_text=True)
        return re.search(r'name="csrf_token" value="([^"]+)"', html).group(1)

    def test_needs_login_and_csrf(self):
        self.assertEqual(self.app.test_client().get("/shopping-lists").status_code, 401)
        self.assertEqual(self.client.post("/shopping-lists", data={"title": "x"}).status_code, 403)

    def test_every_write_needs_login(self):
        for rule in self.app.url_map.iter_rules():
            if rule.endpoint.startswith(("shopping.", "shortages.")) and "POST" in rule.methods:
                url = rule.rule.replace("<int:list_id>", "1").replace("<int:ingredient_id>", "1")
                url = url.replace("<int:recipe_id>", "1")
                self.assertEqual(self.app.test_client().post(url).status_code, 401, url)

    def test_form_flow(self):
        token = self.csrf(self.client)
        title = "<b>x</b>'; DROP TABLE ShoppingLists; --"
        url = self.client.post("/shopping-lists", data={"title": title, "csrf_token": token}).location
        form = lambda **data: {**data, "csrf_token": token}
        self.client.post(url + "/items", data=form(ingredient_id=RICE, unit_id=G, quantity="5"))
        page = self.client.get(url).get_data(as_text=True)
        self.assertIn("To buy", page)
        self.assertNotIn("<b>x</b>", page)
        bad = self.client.post(url + "/items", data=form(ingredient_id=RICE, unit_id=ML, quantity="5"),
                               follow_redirects=True)
        self.assertIn("Choose a mass unit", bad.get_data(as_text=True))
        confirm = f"{url}/items/{RICE}/confirm"
        for _ in range(2):
            self.client.post(confirm, data=form(storage_location="Shelf"))
        self.assertEqual(self.count("PantryItems"), 1)
        self.assertIn("In pantry", self.client.get(url).get_data(as_text=True))

    def test_shortage_page_and_conflict_offers_new_list(self):
        token = self.csrf(self.client)
        recipe = self.recipe([(RICE, G, "100")])
        self.lot(RICE, G, "30")
        picked = self.client.get(f"/shopping-lists/recipe-shortages?recipe_id={recipe}&servings=2",
                                 follow_redirects=True).get_data(as_text=True)
        for text in ("Need 100 g", "Have 30 g", "Missing 70 g", "A new list"):
            self.assertIn(text, picked)
        list_id = self.make_list((RICE, G, "1"))
        Service.mark_item(self.user, list_id, RICE, True, connection=self.db)
        url = f"/recipes/{recipe}/shortages"
        page = self.client.post(url, data={"servings": 2, "list_id": list_id, "csrf_token": token},
                                follow_redirects=True).get_data(as_text=True)
        self.assertIn("Use a new list instead", page)
        self.assertIn("A new list", page)
        self.client.post(url, data={"servings": 2, "list_id": "", "csrf_token": token})
        self.assertEqual(self.count("ShoppingLists"), 2)
        bad = self.client.get(f"/shopping-lists/recipe-shortages/{recipe}?servings=0")
        self.assertEqual(bad.status_code, 400)

    def test_simultaneous_web_requests(self):
        """NFR-08 through the whole site: login check, CSRF, controller, database."""
        list_id = self.make_list((RICE, G, "1"))
        url = f"/shopping-lists/{list_id}/items/{RICE}/confirm"
        clients = [self.sign_in(self.user), self.sign_in(self.user)]
        tokens = [self.csrf(client) for client in clients]
        barrier, codes = threading.Barrier(2), []

        def send(client, token):
            barrier.wait()
            codes.append(client.post(url, headers={"X-CSRF-Token": token},
                                     json={"storage_location": "Shelf"}).status_code)

        threads = [threading.Thread(target=send, args=pair) for pair in zip(clients, tokens)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(30)
        self.assertEqual(sorted(codes), [200, 201])
        self.assertEqual(self.count("PantryItems"), 1)

    def test_json_flow_and_owner_check(self):
        headers = {"X-CSRF-Token": self.csrf(self.client)}
        made = self.client.post(f"/recipes/{self.recipe([(RICE, G, '100')])}/shortages", headers=headers,
            json={"servings": 4})
        self.assertEqual(made.json["shortages"][0]["quantity"], "200.000000")
        url = f"/shopping-lists/{made.json['list_id']}/items/{RICE}/confirm"
        body = {"storage_location": "Shelf"}
        codes = [self.client.post(url, headers=headers, json=body).status_code for _ in range(2)]
        self.assertEqual(codes, [201, 200])
        other = self.sign_in(self.new_user())
        guess = other.post(url, headers={"X-CSRF-Token": self.csrf(other)}, json=body)
        self.assertEqual(guess.status_code, 404)
        broken = self.client.post("/shopping-lists", headers=headers, json=[1])
        self.assertEqual(broken.status_code, 400)


if __name__ == "__main__":
    unittest.main()
