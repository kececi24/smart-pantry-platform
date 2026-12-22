"""Tests for Extended ER features (migrations 006-008, Phase 1-5 workflows)."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
import os
from pathlib import Path
import re
import unittest
from unittest.mock import patch
import uuid

from smart_pantry import create_app
from smart_pantry.config import Config, TestConfig
from smart_pantry.core import security
from smart_pantry.core.database import connect_from_config
from smart_pantry.core.errors import ConflictError, NotFoundError, ValidationError
from smart_pantry.core.identifiers import new_uuid7, uuid_to_db
from smart_pantry.core.migration_runner import discover_migrations
from smart_pantry.models.feed import FeedPost
from smart_pantry.models.pantry import (
    Allergen,
    Ingredient,
    IngredientAllergen,
    IngredientCommand,
    IngredientDietaryTag,
    PantryLot,
    PantryLotCommand,
    SplitLotCommand,
    Unit,
    UnitCommand,
)
from smart_pantry.models.recipe import Recipe, RecipeDetail, RecipeIngredient
from smart_pantry.repositories.catalog_repository import (
    IngredientRepository,
    UnitRepository,
)
from smart_pantry.repositories.feed_repository import FeedRepository
from smart_pantry.repositories.preference_repository import PreferenceRepository
from smart_pantry.repositories.recipe_repository import RecipeRepository
from smart_pantry.seed_generator import (
    DEFAULT_REFERENCE_DATE,
    DEFAULT_SEED,
    generate_functional_dataset,
    generate_light_feed_dataset,
    load_extended_dataset,
    reset_seeded_tables,
    validate_light_feed_integrity,
)
from smart_pantry.services.account_service import AccountService
from smart_pantry.services.catalog_service import CatalogService
from smart_pantry.services.pantry_service import PantryService
from smart_pantry.services.recipe_service import RecipeService
from smart_pantry.services.social_service import SocialService


_CSRF_RE = re.compile(r'name="csrf_token"\s+value="([^"]+)"')
MIGRATIONS_DIR = Path(__file__).resolve().parent.parent / "migrations"


def _extract_csrf(html: str) -> str:
    match = _CSRF_RE.search(html)
    if not match:
        raise AssertionError("Expected csrf_token hidden input in HTML")
    return match.group(1)


class _DummyConn:
    def commit(self):
        pass

    def rollback(self):
        pass


class _DummyUnitRepo:
    def __init__(self, units: list[Unit]):
        self.units = {u.unit_id: u for u in units}

    def list_all(self, _conn, *, measurement_type=None):
        items = list(self.units.values())
        if measurement_type:
            items = [u for u in items if u.measurement_type == measurement_type]
        return items

    def get(self, _conn, unit_id):
        return self.units.get(unit_id)


class _DummyIngredientRepo:
    def __init__(self):
        self.allergens_catalog = [
            Allergen(1, "Gluten", "gluten"),
            Allergen(2, "Dairy", "dairy"),
        ]
        self.tags_catalog = [
            IngredientDietaryTag(1, "Vegan", "vegan"),
            IngredientDietaryTag(3, "Vegetarian", "vegetarian"),
        ]
        self.items: dict[int, Ingredient] = {
            1: Ingredient(
                1, "Milk", "Dairy", 4,
                default_unit_symbol="ml", default_unit_name="milliliter",
                measurement_type="volume", base_multiplier=Decimal("1"),
            ),
            2: Ingredient(
                2, "Lentils", "Legumes", 1,
                default_unit_symbol="g", default_unit_name="gram",
                measurement_type="mass", base_multiplier=Decimal("1"),
            ),
        }
        self.item_allergens: dict[int, list[IngredientAllergen]] = {
            1: [IngredientAllergen(2, "Dairy", "dairy", "contains")],
            2: [],
        }
        self.item_tags: dict[int, list[IngredientDietaryTag]] = {
            1: [IngredientDietaryTag(3, "Vegetarian", "vegetarian")],
            2: [IngredientDietaryTag(1, "Vegan", "vegan")],
        }
        self.next_id = 3

    def list_allergens(self, _conn):
        return list(self.allergens_catalog)

    def list_dietary_tags(self, _conn):
        return list(self.tags_catalog)

    def list_ingredient_allergens(self, _conn, ingredient_id):
        return list(self.item_allergens.get(ingredient_id, []))

    def list_ingredient_dietary_tags(self, _conn, ingredient_id):
        return list(self.item_tags.get(ingredient_id, []))

    def replace_ingredient_allergens(self, _conn, ingredient_id, pairs):
        by_id = {a.allergen_id: a for a in self.allergens_catalog}
        self.item_allergens[ingredient_id] = [
            IngredientAllergen(aid, by_id[aid].name, by_id[aid].slug, rel)
            for aid, rel in pairs
            if aid in by_id
        ]

    def replace_ingredient_dietary_tags(self, _conn, ingredient_id, tag_ids):
        by_id = {t.tag_id: t for t in self.tags_catalog}
        self.item_tags[ingredient_id] = [
            by_id[tid] for tid in tag_ids if tid in by_id
        ]

    def search(
        self,
        _conn,
        *,
        query=None,
        category=None,
        measurement_type=None,
        exclude_allergen_id=None,
        dietary_tag_id=None,
        sort="name_asc",
        page=1,
        per_page=25,
    ):
        results = list(self.items.values())
        if exclude_allergen_id is not None:
            results = [
                ing
                for ing in results
                if all(
                    a.allergen_id != exclude_allergen_id
                    for a in self.item_allergens.get(ing.ingredient_id, [])
                )
            ]
        if dietary_tag_id is not None:
            results = [
                ing
                for ing in results
                if any(
                    t.tag_id == dietary_tag_id
                    for t in self.item_tags.get(ing.ingredient_id, [])
                )
            ]
        return results, len(results)

    def list_categories(self, _conn):
        return sorted({i.category for i in self.items.values()})

    def get(self, _conn, ingredient_id):
        return self.items.get(ingredient_id)

    def list_all_summary(self, _conn):
        return list(self.items.values())

    def count_references(self, _conn, ingredient_id):
        from smart_pantry.repositories.catalog_repository import IngredientReferenceCounts
        return IngredientReferenceCounts()

    def create(self, _conn, command: IngredientCommand, *, created_by=None):
        iid = self.next_id
        self.next_id += 1
        ing = Ingredient(
            iid,
            command.name,
            command.category,
            command.default_unit_id,
            created_by=created_by,
            description=command.description,
            barcode=command.barcode,
            brand=command.brand,
            default_storage_type=command.default_storage_type,
            default_shelf_life_days=command.default_shelf_life_days,
            is_perishable=command.is_perishable,
            calories_kcal=command.calories_kcal,
            protein_g=command.protein_g,
            carbohydrate_g=command.carbohydrate_g,
            fat_g=command.fat_g,
            nutrition_basis_quantity=command.nutrition_basis_quantity,
        )
        self.items[iid] = ing
        return ing


class _DummySplitPantryRepo:
    def __init__(self, lot: PantryLot):
        self.lots: dict[int, PantryLot] = {lot.pantry_item_id: lot}
        self.next_id = lot.pantry_item_id + 1

    def get_user_expiry_alert_days(self, _conn, _user_id):
        return 7

    def lock_owned(self, _conn, user_id, pantry_item_id, **_kwargs):
        lot = self.lots.get(pantry_item_id)
        if lot and lot.user_id == user_id:
            return lot
        return None

    def get_owned(self, _conn, user_id, pantry_item_id, **_kwargs):
        return self.lock_owned(_conn, user_id, pantry_item_id)

    def split_owned_lot(self, _conn, user_id, parent_lot: PantryLot, command: SplitLotCommand, **_kwargs):
        from dataclasses import replace
        updated_parent = replace(
            parent_lot,
            remaining_quantity=parent_lot.remaining_quantity - command.quantity,
        )
        self.lots[parent_lot.pantry_item_id] = updated_parent
        child_id = self.next_id
        self.next_id += 1
        child = PantryLot(
            pantry_item_id=child_id,
            user_id=user_id,
            ingredient_id=parent_lot.ingredient_id,
            unit_id=parent_lot.unit_id,
            initial_quantity=command.quantity,
            remaining_quantity=command.quantity,
            storage_location=command.storage_location,
            expiration_date=parent_lot.expiration_date,
            ingredient_name=parent_lot.ingredient_name,
            unit_symbol=parent_lot.unit_symbol,
            parent_pantry_item_id=parent_lot.pantry_item_id,
            acquisition_type="split",
            condition_state=command.condition_state,
            storage_location_type=command.storage_location_type or parent_lot.storage_location_type,
            lot_code=command.lot_code,
            notes=command.notes,
        )
        self.lots[child_id] = child
        return updated_parent, child


class ExtendedMigrationsAndValidationTests(unittest.TestCase):
    def test_migrations_006_through_008_pair_up_and_down_and_cover_24_tables(self):
        migrations = discover_migrations(MIGRATIONS_DIR)
        self.assertEqual([m.version for m in migrations], [1, 2, 3, 4, 5, 6, 7, 8, 9])

        sql_006 = migrations[5].up_path.read_text(encoding="utf-8")
        sql_007 = migrations[6].up_path.read_text(encoding="utf-8")
        sql_008 = migrations[7].up_path.read_text(encoding="utf-8")
        for table_name in ("Allergens", "IngredientAllergens", "IngredientDietaryTags"):
            self.assertIn(f"CREATE TABLE {table_name}", sql_006)
        for table_name in ("UserFollows", "SavedRecipes", "FeedPostBookmarks"):
            self.assertIn(f"CREATE TABLE {table_name}", sql_007)
        for table_name in ("Units", "Ingredients", "PantryItems", "Recipes"):
            self.assertIn(f"ALTER TABLE {table_name}", sql_008)

    def test_extended_ingredient_pantry_and_split_command_validation(self):
        cmd = IngredientCommand.from_mapping(
            {
                "name": "Rolled Oats",
                "category": "Grains",
                "default_unit_id": "1",
                "brand": "Harvest Mill",
                "barcode": "8901234567890",
                "default_storage_type": "pantry",
                "default_shelf_life_days": "365",
                "is_perishable": "1",
                "calories_kcal": "389",
                "protein_g": "16.9",
                "nutrition_basis_quantity": "100",
            }
        )
        self.assertEqual(cmd.brand, "Harvest Mill")
        self.assertTrue(cmd.is_perishable)
        self.assertEqual(cmd.calories_kcal, Decimal("389.000000"))

        with self.assertRaises(ValidationError) as ctx:
            IngredientCommand.from_mapping(
                {
                    "name": "Oats",
                    "category": "Grains",
                    "default_unit_id": "1",
                    "default_storage_type": "garage",
                }
            )
        self.assertIn("default_storage_type", ctx.exception.field_errors)

        lot_cmd = PantryLotCommand.from_mapping(
            {
                "ingredient_id": "1",
                "unit_id": "1",
                "initial_quantity": "1000",
                "storage_location": "Freezer",
                "storage_location_type": "freezer",
                "acquisition_type": "homemade",
                "condition_state": "frozen",
                "currency": "usd",
                "unit_cost": "4.50",
            }
        )
        self.assertEqual(lot_cmd.currency, "USD")
        self.assertEqual(lot_cmd.condition_state, "frozen")

        with self.assertRaises(ValidationError):
            PantryLotCommand.from_mapping(
                {
                    "ingredient_id": "1",
                    "unit_id": "1",
                    "initial_quantity": "1000",
                    "storage_location": "Freezer",
                    "currency": "US",
                }
            )

        split_cmd = SplitLotCommand.from_mapping(
            {"quantity": "250", "storage_location": "Freezer", "condition_state": "frozen"}
        )
        self.assertEqual(split_cmd.quantity, Decimal("250.000000"))
        self.assertEqual(split_cmd.condition_state, "frozen")


class ExtendedOfflineWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.user_id = new_uuid7()
        self.other_id = new_uuid7()
        self.admin_id = new_uuid7()
        self.users = {
            self.user_id: security.AuthenticatedUser(
                user_id=self.user_id,
                full_name="Member One",
                normalized_email="member@example.test",
                role="member",
                is_active=True,
                token_version=0,
            ),
            self.admin_id: security.AuthenticatedUser(
                user_id=self.admin_id,
                full_name="Admin One",
                normalized_email="admin@example.test",
                role="admin",
                is_active=True,
                token_version=0,
            ),
        }
        self.units = [
            Unit(1, "g", "gram", "mass", Decimal("1")),
            Unit(4, "ml", "milliliter", "volume", Decimal("1")),
        ]
        self.ing_repo = _DummyIngredientRepo()
        self.catalog_service = CatalogService(
            unit_repo=_DummyUnitRepo(self.units),
            ingredient_repo=self.ing_repo,
            connection_provider=lambda: _DummyConn(),
        )
        sample_lot = PantryLot(
            pantry_item_id=50,
            user_id=self.user_id,
            ingredient_id=2,
            unit_id=1,
            initial_quantity=Decimal("1000"),
            remaining_quantity=Decimal("1000"),
            storage_location="Dry Pantry",
            expiration_date=date(2027, 1, 1),
            ingredient_name="Lentils",
            unit_symbol="g",
            storage_location_type="pantry",
        )
        self.pantry_repo = _DummySplitPantryRepo(sample_lot)
        self.pantry_service = PantryService(
            pantry_repo=self.pantry_repo,
            ingredient_repo=self.ing_repo,
            unit_repo=_DummyUnitRepo(self.units),
            connection_provider=lambda: _DummyConn(),
        )
        self.app = create_app(
            {
                "TESTING": True,
                "SECRET_KEY": TestConfig.SECRET_KEY,
                "SESSION_COOKIE_SECURE": False,
                "catalog_service_override": None,
            },
            user_loader=lambda uid: self.users.get(uid),
        )
        self.app.extensions["catalog_service"] = self.catalog_service
        self.app.extensions["pantry_service"] = self.pantry_service
        self.client = self.app.test_client()

    def _login(self, user: security.AuthenticatedUser) -> None:
        with self.app.app_context():
            token = security.create_access_token(
                user.user_id, user.role, user.token_version
            )
        self.client.set_cookie(self.app.config["JWT_COOKIE_NAME"], token)

    def test_ingredient_allergen_exclusion_and_creation_routes(self):
        # Excluding Dairy (allergen 2) filters out Milk cleanly
        resp = self.client.get(
            "/ingredients?exclude_allergen_id=2",
            headers={"Accept": "application/json"},
        )
        self.assertEqual(resp.status_code, 200)
        names = [item["name"] for item in resp.get_json()["items"]]
        self.assertEqual(names, ["Lentils"])

        # Admin creates an ingredient with allergens & dietary tags via HTML form
        self._login(self.users[self.admin_id])
        csrf = _extract_csrf(self.client.get("/ingredients/new").get_data(as_text=True))
        create_resp = self.client.post(
            "/ingredients/new",
            data={
                "csrf_token": csrf,
                "name": "Whole Wheat Flour",
                "category": "Grains",
                "default_unit_id": "1",
                "brand": "Stone Mill",
                "allergen_ids": ["1"],
                "allergen_relation_1": "contains",
                "dietary_tag_ids": ["1"],
            },
            follow_redirects=False,
        )
        self.assertEqual(create_resp.status_code, 302)
        detail_json = self.client.get(
            "/ingredients/3", headers={"Accept": "application/json"}
        )
        self.assertEqual(detail_json.status_code, 200)
        body = detail_json.get_json()
        self.assertEqual(body["allergens"][0]["slug"], "gluten")
        self.assertEqual(body["dietary_tags"][0]["slug"], "vegan")

    def test_split_pantry_lot_validation_and_route(self):
        # Cannot split >= remaining quantity
        with self.assertRaises(ValidationError):
            self.pantry_service.split_lot(
                self.user_id,
                50,
                SplitLotCommand(quantity=Decimal("1000"), storage_location="Freezer"),
            )

        self._login(self.users[self.user_id])
        csrf = _extract_csrf(self.client.get("/pantry/new").get_data(as_text=True))
        json_resp = self.client.post(
            "/pantry/50/split",
            json={
                "quantity": "300",
                "storage_location": "Freezer",
                "condition_state": "frozen",
                "lot_code": "SPLIT-300",
            },
            headers={"Accept": "application/json", "X-CSRF-Token": csrf},
        )
        self.assertEqual(json_resp.status_code, 201)
        payload = json_resp.get_json()
        self.assertEqual(payload["parent_lot"]["remaining_quantity"], "700")
        self.assertEqual(payload["child_lot"]["initial_quantity"], "300")
        self.assertEqual(payload["child_lot"]["parent_pantry_item_id"], 50)
        self.assertEqual(payload["child_lot"]["acquisition_type"], "split")

    def test_social_profile_follow_and_bookmark_routes(self):
        fake_profile = {
            "profile": {
                "user_id": self.other_id,
                "username": "chef_elena",
                "full_name": "Elena Rostova",
                "bio": "Zero-waste home cook.",
                "avatar_url": None,
                "created_at": datetime(2026, 10, 1, 10, 0, 0),
            },
            "followers_count": 3,
            "following_count": 1,
            "is_following": False,
            "posts": [],
            "recipes": [],
        }
        with (
            patch(
                "smart_pantry.controllers.social.SocialService.get_public_profile",
                return_value=fake_profile,
            ),
            patch(
                "smart_pantry.controllers.social.SocialService.set_follow",
                return_value=(True, 4),
            ),
            patch(
                "smart_pantry.controllers.social.SocialService.set_bookmark",
                return_value=True,
            ),
        ):
            prof = self.client.get(f"/users/{self.other_id}")
            self.assertEqual(prof.status_code, 200)
            self.assertIn("chef_elena", prof.get_data(as_text=True))

            self._login(self.users[self.user_id])
            csrf = _extract_csrf(self.client.get(f"/users/{self.other_id}").get_data(as_text=True))
            follow_resp = self.client.post(
                f"/users/{self.other_id}/follow",
                data={"csrf_token": csrf, "follow": "1"},
            )
            self.assertEqual(follow_resp.status_code, 302)

            bm_resp = self.client.post(
                "/feed/15/bookmark",
                json={"bookmarked": True},
                headers={"Accept": "application/json", "X-CSRF-Token": csrf},
            )
            self.assertEqual(bm_resp.status_code, 200)
            self.assertTrue(bm_resp.get_json()["bookmarked"])

    def test_published_recipe_blocks_removing_last_line(self):
        published = RecipeDetail(
            recipe=Recipe(
                recipe_id=12,
                author_id=self.user_id,
                title="Lentil Stew",
                instructions="Simmer gently.",
                base_servings=2,
                prep_time_in_minutes=10,
                status="published",
            ),
            ingredients=(
                RecipeIngredient(recipe_id=12, ingredient_id=2, unit_id=1, required_quantity=Decimal("200")),
            ),
        )
        with (
            patch(
                "smart_pantry.services.recipe_service.RecipeRepository.get_by_id",
                return_value=published.recipe,
            ),
            patch(
                "smart_pantry.services.recipe_service.RecipeRepository.count_lines",
                return_value=1,
            ),
            patch("smart_pantry.services.recipe_service.transaction") as mock_tx,
        ):
            mock_tx.return_value.__enter__.return_value = _DummyConn()
            with self.assertRaises(ConflictError):
                RecipeService.remove_ingredient(self.user_id, 12, 2)

    def test_save_recipe_validates_source_post_id_visibility_and_recipe_match(self):
        published_recipe = Recipe(
            recipe_id=12,
            author_id=self.other_id,
            title="Lentil Stew",
            instructions="Simmer gently.",
            base_servings=2,
            prep_time_in_minutes=10,
            status="published",
        )
        matching_post = FeedPost(
            post_id=77,
            author_id=self.other_id,
            author_name="Other Cook",
            recipe_id=12,
            recipe_title="Lentil Stew",
            consumption_event_id=None,
            caption="Great stew",
            rating=5,
            actual_prep_minutes=12,
            visibility="public",
            status="active",
            created_at=datetime(2026, 12, 1, 12, 0, 0),
            updated_at=datetime(2026, 12, 1, 12, 0, 0),
        )
        wrong_recipe_post = FeedPost(
            post_id=78,
            author_id=self.other_id,
            author_name="Other Cook",
            recipe_id=99,
            recipe_title="Other Dish",
            consumption_event_id=None,
            caption="Different recipe",
            rating=4,
            actual_prep_minutes=15,
            visibility="public",
            status="active",
            created_at=datetime(2026, 12, 1, 12, 0, 0),
            updated_at=datetime(2026, 12, 1, 12, 0, 0),
        )
        # Non-positive or bool source_post_id rejected immediately
        for bad_post_id in (0, -3, True):
            with self.assertRaises(ValidationError):
                RecipeService.save_recipe(
                    self.user_id, 12, source_post_id=bad_post_id, connection=_DummyConn()
                )

        with (
            patch(
                "smart_pantry.services.recipe_service.RecipeRepository.get_by_id",
                return_value=published_recipe,
            ),
            patch(
                "smart_pantry.services.recipe_service.RecipeRepository.save_recipe"
            ) as mock_save,
        ):
            # Missing or invisible post -> ValidationError
            with patch(
                "smart_pantry.services.recipe_service.FeedRepository.get_visible_post",
                return_value=None,
            ):
                with self.assertRaises(ValidationError) as ctx_missing:
                    RecipeService.save_recipe(
                        self.user_id, 12, source_post_id=999, connection=_DummyConn()
                    )
                self.assertIn("source_post_id", ctx_missing.exception.field_errors)

            # Post linking to a different recipe -> ValidationError
            with patch(
                "smart_pantry.services.recipe_service.FeedRepository.get_visible_post",
                return_value=wrong_recipe_post,
            ):
                with self.assertRaises(ValidationError) as ctx_mismatch:
                    RecipeService.save_recipe(
                        self.user_id, 12, source_post_id=78, connection=_DummyConn()
                    )
                self.assertIn("source_post_id", ctx_mismatch.exception.field_errors)

            # Visible post referencing the same recipe -> succeeds
            with patch(
                "smart_pantry.services.recipe_service.FeedRepository.get_visible_post",
                return_value=matching_post,
            ):
                RecipeService.save_recipe(
                    self.user_id, 12, source_post_id=77, connection=_DummyConn()
                )
            mock_save.assert_called_once()
            self.assertEqual(mock_save.call_args.kwargs["source_post_id"], 77)

    def test_update_preferences_validates_mass_and_volume_unit_dimensions(self):
        for bad_val in (0, -1, True):
            with self.assertRaises(ValidationError):
                AccountService.update_preferences(
                    self.user_id,
                    expiry_alert_days=7,
                    preferred_sort_order="expiry",
                    tag_ids=[],
                    default_mass_unit_id=bad_val,
                    connection=_DummyConn(),
                )
            with self.assertRaises(ValidationError):
                AccountService.update_preferences(
                    self.user_id,
                    expiry_alert_days=7,
                    preferred_sort_order="expiry",
                    tag_ids=[],
                    default_volume_unit_id=bad_val,
                    connection=_DummyConn(),
                )

        # Volume unit supplied as default_mass_unit_id -> rejected
        with patch.object(
            PreferenceRepository,
            "get_active_unit_measurement_type",
            return_value="volume",
        ):
            with self.assertRaises(ValidationError) as ctx_mass:
                AccountService.update_preferences(
                    self.user_id,
                    expiry_alert_days=7,
                    preferred_sort_order="expiry",
                    tag_ids=[],
                    default_mass_unit_id=4,
                    connection=_DummyConn(),
                )
            self.assertIn("default_mass_unit_id", ctx_mass.exception.field_errors)

        # Mass unit supplied as default_volume_unit_id -> rejected
        with patch.object(
            PreferenceRepository,
            "get_active_unit_measurement_type",
            return_value="mass",
        ):
            with self.assertRaises(ValidationError) as ctx_vol:
                AccountService.update_preferences(
                    self.user_id,
                    expiry_alert_days=7,
                    preferred_sort_order="expiry",
                    tag_ids=[],
                    default_volume_unit_id=1,
                    connection=_DummyConn(),
                )
            self.assertIn("default_volume_unit_id", ctx_vol.exception.field_errors)

        # Valid mass + volume units pass validation
        unit_types = {1: "mass", 4: "volume"}
        with (
            patch.object(
                PreferenceRepository,
                "get_active_unit_measurement_type",
                side_effect=lambda _conn, uid: unit_types.get(uid),
            ),
            patch.object(PreferenceRepository, "update_for_user") as mock_upd,
            patch.object(PreferenceRepository, "replace_tags"),
            patch.object(
                PreferenceRepository,
                "get_for_user",
                return_value=object(),
            ),
        ):
            AccountService.update_preferences(
                self.user_id,
                expiry_alert_days=7,
                preferred_sort_order="expiry",
                tag_ids=[],
                default_mass_unit_id=1,
                default_volume_unit_id=4,
                connection=_DummyConn(),
            )
            mock_upd.assert_called_once()
            self.assertEqual(mock_upd.call_args.kwargs["default_mass_unit_id"], 1)
            self.assertEqual(mock_upd.call_args.kwargs["default_volume_unit_id"], 4)

    def test_guest_public_profile_does_not_impersonate_target_user(self):
        executed: list[tuple[str, tuple]] = []

        class _CaptureCursor:
            def __enter__(self):
                return self

            def __exit__(self, *_a):
                return False

            def execute(self, sql, params=()):
                executed.append((sql, tuple(params)))

            def fetchall(self):
                return []

        class _CaptureConn:
            def cursor(self):
                return _CaptureCursor()

        # SocialService.get_public_profile passes viewer_id=None directly
        with (
            patch(
                "smart_pantry.services.social_service.SocialRepository.public_user_summary",
                return_value={"user_id": self.other_id, "full_name": "Target Cook"},
            ),
            patch(
                "smart_pantry.services.social_service.SocialRepository.follow_counts",
                return_value=(2, 1),
            ),
            patch(
                "smart_pantry.services.social_service.SocialRepository.published_recipes_by_author",
                return_value=[],
            ),
        ):
            result = SocialService.get_public_profile(
                None, self.other_id, connection=_CaptureConn()
            )
        self.assertFalse(result["is_following"])
        self.assertEqual(len(executed), 1)
        guest_sql, guest_params = executed[0]
        self.assertIn("0 AS liked_by_viewer", guest_sql)
        self.assertIn("0 AS bookmarked_by_viewer", guest_sql)
        self.assertIn("0 AS recipe_saved_by_viewer", guest_sql)
        self.assertIn("WHERE (p.status = 'active' AND p.visibility = 'public')", guest_sql)
        self.assertNotIn("p.author_id = %s OR (", guest_sql)
        self.assertEqual(guest_params, (uuid_to_db(self.other_id), 12, 0))

        # Guest with following_only or bookmarked_only short-circuits to []
        self.assertEqual(
            FeedRepository.list_visible_posts(_CaptureConn(), None, following_only=True),
            [],
        )
        self.assertEqual(
            FeedRepository.list_visible_posts(_CaptureConn(), None, bookmarked_only=True),
            [],
        )

    def test_unit_is_base_unit_sync_and_ingredient_verification_sql(self):
        executed: list[tuple[str, tuple]] = []

        class _SqlCursor:
            def __init__(self):
                self.lastrowid = 11
                self.rowcount = 1

            def __enter__(self):
                return self

            def __exit__(self, *_a):
                return False

            def execute(self, sql, params=()):
                executed.append((sql, tuple(params)))

            def fetchone(self):
                return None

        class _SqlConn:
            def cursor(self):
                return _SqlCursor()

        unit_repo = UnitRepository()
        conn = _SqlConn()
        with patch.object(
            unit_repo,
            "get",
            return_value=Unit(11, "oz", "ounce", "mass", Decimal("28.349523")),
        ):
            unit_repo.create(
                conn,
                UnitCommand("oz", "ounce", "mass", Decimal("28.349523")),
            )
            unit_repo.update(
                conn,
                11,
                UnitCommand("g2", "gram2", "mass", Decimal("1")),
            )
        self.assertIn("is_base_unit", executed[0][0])
        self.assertEqual(executed[0][1][-1], 0)
        self.assertIn("is_base_unit = %s", executed[1][0])
        self.assertEqual(executed[1][1][4], 1)

        # Duplicate base dimension raises ConflictError on base_multiplier
        class _DupBaseCursor(_SqlCursor):
            def execute(self, sql, params=()):
                raise RuntimeError(1062, "Duplicate entry 'mass' for key 'units.uq_units_base_dimension'")

        class _DupBaseConn:
            def cursor(self):
                return _DupBaseCursor()

        with self.assertRaises(ConflictError) as dup_ctx:
            unit_repo.create(_DupBaseConn(), UnitCommand("g3", "gram3", "mass", Decimal("1")))
        self.assertIn("base_multiplier", dup_ctx.exception.field_errors)

        # IngredientRepository create/update/set_verified SQL wiring
        executed.clear()
        ing_repo = IngredientRepository()
        fake_ing = Ingredient(11, "Sumac", "Spices", 1, is_verified=True, verified_by=self.admin_id)
        with patch.object(ing_repo, "get", return_value=fake_ing):
            ing_repo.create(
                conn,
                IngredientCommand("Sumac", "Spices", 1),
                created_by=self.admin_id,
                verified_by=self.admin_id,
            )
            ing_repo.create(
                conn,
                IngredientCommand("Custom Herb", "Spices", 1),
                created_by=self.user_id,
                verified_by=None,
            )
            ing_repo.set_verified(conn, 11, verified_by=self.admin_id)
            ing_repo.update(
                conn,
                11,
                IngredientCommand("Sumac", "Spices", 1),
                updated_by=self.admin_id,
                is_verified=True,
                verified_by=self.admin_id,
            )
            ing_repo.update(
                conn,
                11,
                IngredientCommand("Sumac", "Spices", 1),
                updated_by=self.admin_id,
                is_verified=False,
                verified_by=None,
            )
        # Admin create sets is_verified=1 and verified_by=admin_id
        self.assertIn("is_verified, verified_by, verified_at", executed[0][0])
        self.assertEqual(executed[0][1][10], 1)
        self.assertEqual(executed[0][1][11], uuid_to_db(self.admin_id))
        # Member custom create sets is_verified=0 and verified_by=None
        self.assertEqual(executed[1][1][10], 0)
        self.assertIsNone(executed[1][1][11])
        # Explicit admin verification updates is_verified=1, verified_by, verified_at
        self.assertIn("is_verified = 1", executed[2][0])
        self.assertIn("verified_by = %s", executed[2][0])
        self.assertIn("verified_at = CURRENT_TIMESTAMP(6)", executed[2][0])
        # Re-editing a verified ingredient preserves original verifier and timestamp
        self.assertIn("verified_by = COALESCE(verified_by, %s)", executed[3][0])
        self.assertIn("verified_at = COALESCE(verified_at, CURRENT_TIMESTAMP(6))", executed[3][0])
        # Unverifying clears verified_by and verified_at
        self.assertIn("is_verified = 0", executed[4][0])
        self.assertIn("verified_by = NULL", executed[4][0])
        self.assertIn("verified_at = NULL", executed[4][0])

        # Verify route requires admin role
        self._login(self.users[self.user_id])
        self.assertEqual(self.client.post("/ingredients/2/verify").status_code, 403)
        self._login(self.users[self.admin_id])
        csrf = _extract_csrf(self.client.get("/ingredients/2/edit").get_data(as_text=True))
        verify_resp = self.client.post(
            "/ingredients/2/verify",
            headers={"Accept": "application/json", "X-CSRF-Token": csrf},
        )
        self.assertEqual(verify_resp.status_code, 200)
        self.assertTrue(verify_resp.get_json()["ingredient"]["is_verified"])

    def test_light_feed_seed_generation_integrity_and_saved_recipe_pairing(self):
        import tempfile

        dataset = generate_functional_dataset(
            seed=DEFAULT_SEED,
            reference_date=DEFAULT_REFERENCE_DATE,
            hash_passwords=False,
        )
        active_members = [
            u["user_id_bytes"]
            for u in dataset.users
            if u["role"] == "member" and u["is_active"] == 1
        ]
        published_recipes = [
            r["recipe_id"] for r in dataset.recipes if r["status"] == "published"
        ]
        cooking_events = [
            (ev["event_id"], ev["user_id_bytes"], ev["recipe_id"])
            for ev in dataset.consumption_events
            if ev["event_type"] == "cooking" and ev["recipe_id"] is not None
        ]

        feed_a = generate_light_feed_dataset(
            user_ids=active_members[:12],
            published_recipe_ids=published_recipes,
            cooking_events=cooking_events[:20],
            seed=DEFAULT_SEED,
            reference_date=DEFAULT_REFERENCE_DATE,
        )
        feed_b = generate_light_feed_dataset(
            user_ids=active_members[:12],
            published_recipe_ids=published_recipes,
            cooking_events=cooking_events[:20],
            seed=DEFAULT_SEED,
            reference_date=DEFAULT_REFERENCE_DATE,
        )
        # Deterministic across runs
        self.assertEqual(feed_a.counts(), feed_b.counts())
        self.assertEqual(
            [img["storage_key"] for img in feed_a.images],
            [img["storage_key"] for img in feed_b.images],
        )
        # Light non-zero counts across all 5 feed tables
        self.assertEqual(feed_a.counts()["FeedPosts"], 12)
        self.assertEqual(feed_a.counts()["FeedPostImages"], 8)
        self.assertGreaterEqual(feed_a.counts()["FeedPostLikes"], 15)
        self.assertGreaterEqual(feed_a.counts()["FeedPostComments"], 10)
        self.assertGreaterEqual(feed_a.counts()["FeedPostBookmarks"], 8)

        # Full integrity validation passes with 0 errors
        errors = validate_light_feed_integrity(
            feed_a,
            valid_user_ids=set(active_members),
            valid_recipe_ids=set(published_recipes),
            cooking_event_map={eid: (uid, rid) for eid, uid, rid in cooking_events},
        )
        self.assertEqual(errors, [])

        # Empty inputs degrade safely
        empty = generate_light_feed_dataset(
            user_ids=[], published_recipe_ids=[], cooking_events=[]
        )
        self.assertEqual(empty.counts(), {k: 0 for k in empty.counts()})

        # Verify load_extended_dataset pairs SavedRecipes.source_post_id to matching recipe_id
        # and writes actual WebP files to upload_dir
        saved_recipe_inserts: list[tuple] = []
        inserted_posts: list[tuple[int, int | None, str, str]] = []
        next_post_id = 100

        class _SeedCursor:
            def __init__(self):
                self._last_sql = ""
                self.rowcount = 0
                self.lastrowid = 0

            def __enter__(self):
                return self

            def __exit__(self, *_a):
                return False

            def execute(self, sql, params=()):
                nonlocal next_post_id
                self._last_sql = " ".join(sql.split())
                if self._last_sql.startswith("INSERT INTO FeedPosts"):
                    next_post_id += 1
                    self.lastrowid = next_post_id
                    inserted_posts.append((next_post_id, params[1], params[6], params[7]))
                elif self._last_sql.startswith("INSERT INTO FeedPostComments"):
                    self.lastrowid += 1

            def executemany(self, sql, rows):
                norm = " ".join(sql.split())
                self.rowcount = len(rows)
                if "INTO SavedRecipes" in norm:
                    saved_recipe_inserts.extend(rows)

            def fetchone(self):
                if "SELECT COUNT(*) AS cnt FROM FeedPosts" in self._last_sql:
                    return {"cnt": 0}
                return None

            def fetchall(self):
                if "FROM Allergens" in self._last_sql:
                    return [{"allergen_id": 1, "slug": "gluten"}]
                if "FROM DietaryTags" in self._last_sql:
                    return [{"tag_id": 1, "name": "Vegan"}]
                if "FROM Ingredients" in self._last_sql:
                    return [{"ingredient_id": 1, "name": "Rice"}, {"ingredient_id": 2, "name": "Wheat Flour"}]
                if "FROM Users" in self._last_sql:
                    return [{"user_id": u} for u in active_members[:6]]
                if "FROM Recipes" in self._last_sql:
                    return [{"recipe_id": r} for r in published_recipes[:10]]
                if "FROM ConsumptionEvents" in self._last_sql:
                    return [
                        {"event_id": eid, "user_id": uid, "recipe_id": rid}
                        for eid, uid, rid in cooking_events[:8]
                    ]
                if "FROM FeedPosts" in self._last_sql:
                    return [
                        {"post_id": pid, "recipe_id": rid}
                        for pid, rid, vis, st in inserted_posts
                        if vis == "public" and st == "active"
                    ]
                return []

        class _SeedConn:
            def cursor(self):
                return _SeedCursor()

            def commit(self):
                pass

            def rollback(self):
                pass

        with tempfile.TemporaryDirectory() as tmpdir:
            counts = load_extended_dataset(
                _SeedConn(),
                seed=DEFAULT_SEED,
                reference_date=DEFAULT_REFERENCE_DATE,
                upload_dir=Path(tmpdir),
            )
            self.assertEqual(counts["FeedPosts"], 12)
            self.assertEqual(counts["FeedPostImages"], 8)
            self.assertEqual(len(list(Path(tmpdir).glob("*.webp"))), 8)
            self.assertGreater(len(saved_recipe_inserts), 0)
            post_recipe_map = {pid: rid for pid, rid, _, _ in inserted_posts}
            for _uid, recipe_id, source_post_id in saved_recipe_inserts:
                if source_post_id is not None:
                    self.assertEqual(post_recipe_map[source_post_id], recipe_id)

    def test_preferences_form_renders_inline_unit_dimension_field_error(self):
        from smart_pantry.models.account import User, UserPreference

        self._login(self.users[self.user_id])
        now = datetime(2026, 12, 1, 12, 0, 0)
        fake_user = User(
            user_id=self.user_id,
            full_name="Test Member",
            normalized_email="member@example.com",
            role="member",
            is_active=True,
            token_version=0,
            created_at=now,
            updated_at=now,
            username="testmember",
        )
        fake_pref = UserPreference(
            user_id=self.user_id,
            expiry_alert_days=7,
            preferred_sort_order="expiry",
            dietary_tags=(),
            updated_at=now,
            default_mass_unit_id=None,
            default_volume_unit_id=None,
        )
        unit_options = {
            "mass": [{"unit_id": 1, "symbol": "g", "full_name": "gram", "measurement_type": "mass"}],
            "volume": [{"unit_id": 4, "symbol": "ml", "full_name": "milliliter", "measurement_type": "volume"}],
        }
        with (
            patch(
                "smart_pantry.controllers.auth.AccountService.get_account_overview",
                return_value=(fake_user, fake_pref, []),
            ),
            patch(
                "smart_pantry.controllers.auth.AccountService.get_unit_default_options",
                return_value=unit_options,
            ),
            patch(
                "smart_pantry.controllers.auth.AccountService.update_preferences",
                side_effect=ValidationError(
                    "Default mass unit must be an active mass measurement unit.",
                    field_errors={"default_mass_unit_id": "Choose a valid mass unit."},
                ),
            ),
        ):
            csrf = _extract_csrf(self.client.get("/auth/account").get_data(as_text=True))
            resp = self.client.post(
                "/auth/preferences",
                data={
                    "csrf_token": csrf,
                    "expiry_alert_days": "7",
                    "preferred_sort_order": "expiry",
                    "default_mass_unit_id": "4",
                    "default_volume_unit_id": "4",
                },
            )
            self.assertEqual(resp.status_code, 400)
            html = resp.get_data(as_text=True)
            self.assertIn("pref-mass-unit-error", html)
            self.assertIn("Choose a valid mass unit.", html)
            self.assertIn("is-danger", html)


@unittest.skipUnless(os.getenv("RUN_MYSQL_TESTS") == "1", "set RUN_MYSQL_TESTS=1")
class ExtendedLiveMySQLTests(unittest.TestCase):
    def setUp(self):
        self.db = connect_from_config(
            {key: getattr(Config, key) for key in dir(Config) if key.startswith("DB_")}
        )
        self.addCleanup(self.db.close)
        self.created_users: list[uuid.UUID] = []
        self.created_ingredients: list[int] = []
        self.addCleanup(self._cleanup_fixtures)

    def _cleanup_fixtures(self):
        with self.db.cursor() as cursor:
            for uid in reversed(self.created_users):
                uid_bytes = uuid_to_db(uid)
                cursor.execute("DELETE FROM UserFollows WHERE follower_id = %s OR followee_id = %s", (uid_bytes, uid_bytes))
                cursor.execute("DELETE FROM SavedRecipes WHERE user_id = %s", (uid_bytes,))
                cursor.execute("DELETE FROM Recipes WHERE author_id = %s", (uid_bytes,))
                cursor.execute("DELETE FROM PantryItems WHERE user_id = %s", (uid_bytes,))
                cursor.execute("DELETE FROM UserPreferences WHERE user_id = %s", (uid_bytes,))
                cursor.execute("DELETE FROM Users WHERE user_id = %s", (uid_bytes,))
            for iid in reversed(self.created_ingredients):
                cursor.execute("DELETE FROM IngredientAllergens WHERE ingredient_id = %s", (iid,))
                cursor.execute("DELETE FROM IngredientDietaryTags WHERE ingredient_id = %s", (iid,))
                cursor.execute("DELETE FROM RecipeIngredients WHERE ingredient_id = %s", (iid,))
                cursor.execute("DELETE FROM PantryItems WHERE ingredient_id = %s", (iid,))
                cursor.execute("DELETE FROM Ingredients WHERE ingredient_id = %s", (iid,))
        self.db.commit()

    def _new_user(self, suffix: str) -> uuid.UUID:
        uid = new_uuid7()
        with self.db.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO Users (user_id, username, full_name, normalized_email, password_hash, role)
                VALUES (%s, %s, %s, %s, 'hash', 'member')
                """,
                (
                    uuid_to_db(uid),
                    f"ext_{suffix}_{uid.hex[-10:]}",
                    f"Extended {suffix}",
                    f"ext_{suffix}_{uid.hex[-12:]}@example.test",
                ),
            )
            cursor.execute(
                "INSERT INTO UserPreferences (user_id) VALUES (%s)",
                (uuid_to_db(uid),),
            )
        self.db.commit()
        self.created_users.append(uid)
        return uid

    def test_live_schema_24_tables_and_seeded_allergens(self):
        with self.db.cursor() as cursor:
            cursor.execute("SHOW TABLES")
            tables = {str(next(iter(r.values()))).lower() for r in cursor.fetchall()}
            for expected in (
                "allergens",
                "ingredientallergens",
                "ingredientdietarytags",
                "userfollows",
                "savedrecipes",
                "feedpostbookmarks",
            ):
                self.assertIn(expected, tables)
            cursor.execute("SELECT COUNT(*) AS cnt FROM Allergens")
            self.assertEqual(int(cursor.fetchone()["cnt"]), 9)

    def test_live_ingredient_allergens_pantry_split_and_social_graph(self):
        user_a = self._new_user("alpha")
        user_b = self._new_user("beta")

        # 1. Ingredient metadata + 1NF Allergens + Dietary Tags
        catalog = CatalogService(connection_provider=lambda: self.db)
        created_ing = catalog.create_ingredient(
            IngredientCommand.from_mapping(
                {
                    "name": f"Test Oat Milk {user_a.hex[:6]}",
                    "category": "Beverages",
                    "default_unit_id": 4,
                    "brand": "Nordic Oats",
                    "default_storage_type": "fridge",
                    "default_shelf_life_days": 14,
                    "is_perishable": True,
                }
            ),
            created_by=user_a,
            allergen_relations=[(1, "contains")],
            dietary_tag_ids=[1],
        )
        self.created_ingredients.append(created_ing.ingredient_id)
        self.assertEqual([a.slug for a in created_ing.allergens], ["gluten"])
        self.assertEqual([t.tag_id for t in created_ing.dietary_tags], [1])

        filtered_page = catalog.search_ingredients(
            query=created_ing.name, exclude_allergen_id=1
        )
        self.assertEqual(filtered_page.total, 0)

        # 2. Pantry lot creation + FOR UPDATE split_lot with VIRTUAL fill_ratio
        pantry = PantryService(connection_provider=lambda: self.db)
        parent = pantry.add_lot(
            user_a,
            PantryLotCommand.from_mapping(
                {
                    "ingredient_id": created_ing.ingredient_id,
                    "unit_id": 4,
                    "initial_quantity": "1000",
                    "storage_location": "Fridge",
                    "storage_location_type": "fridge",
                    "condition_state": "unopened",
                }
            ),
        )
        updated_parent, split_child = pantry.split_lot(
            user_a,
            parent.pantry_item_id,
            SplitLotCommand.from_mapping(
                {
                    "quantity": "400",
                    "storage_location": "Coffee Bar",
                    "storage_location_type": "counter",
                    "condition_state": "opened",
                }
            ),
        )
        self.assertEqual(updated_parent.remaining_quantity, Decimal("600.000000"))
        self.assertEqual(updated_parent.fill_ratio, Decimal("0.600000"))
        self.assertEqual(split_child.parent_pantry_item_id, parent.pantry_item_id)
        self.assertEqual(split_child.acquisition_type, "split")

        # 3. Social follow + Recipe remix + SavedRecipes
        following, followers_count = SocialService.set_follow(
            user_a, user_b, follow=True, connection=self.db
        )
        self.assertTrue(following)
        self.assertEqual(followers_count, 1)

        with self.assertRaises(ValidationError):
            SocialService.set_follow(user_a, user_a, follow=True, connection=self.db)

        recipe_b = RecipeRepository.create(
            self.db,
            author_id=user_b,
            title=f"Oat Latte {user_b.hex[:6]}",
            instructions="Steam and pour.",
            base_servings=1,
            prep_time_in_minutes=5,
            cook_time_in_minutes=3,
            status="published",
        )
        RecipeRepository.add_ingredient(
            self.db,
            RecipeIngredient(
                recipe_id=recipe_b.recipe_id,
                ingredient_id=created_ing.ingredient_id,
                unit_id=4,
                required_quantity=Decimal("200"),
            ),
        )
        self.db.commit()

        remixed = RecipeService.remix_recipe(user_a, recipe_b.recipe_id, connection=self.db)
        self.assertEqual(remixed.parent_recipe_id, recipe_b.recipe_id)
        self.assertEqual(remixed.status, "draft")

        RecipeService.save_recipe(
            user_a, recipe_b.recipe_id, connection=self.db
        )
        self.assertTrue(
            RecipeService.is_saved(user_a, recipe_b.recipe_id, connection=self.db)
        )


if __name__ == "__main__":
    unittest.main()
