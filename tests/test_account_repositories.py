"""Domain validation and live MySQL tests for UserRepository & PreferenceRepository.

Offline tests always run. Live MySQL tests run when RUN_MYSQL_TESTS=1 and verify
every handwritten SQL query in user_repository.py and preference_repository.py.
"""

from __future__ import annotations

import os
import unittest
import uuid

from smart_pantry.config import Config
from smart_pantry.core.database import connect_from_config
from smart_pantry.core.errors import ConflictError, ValidationError
from smart_pantry.core.identifiers import new_uuid7
from smart_pantry.core.security import hash_password, normalize_email, verify_password
from smart_pantry.models.account import (
    DEFAULT_EXPIRY_ALERT_DAYS,
    DEFAULT_SORT_ORDER,
    validate_email_format,
    validate_full_name,
    validate_preferences,
)
from smart_pantry.repositories.preference_repository import PreferenceRepository
from smart_pantry.repositories.user_repository import UserRepository


class AccountModelValidationTests(unittest.TestCase):
    def test_validate_full_name(self):
        self.assertEqual(validate_full_name("  Can Kececi  "), "Can Kececi")
        with self.assertRaises(ValidationError):
            validate_full_name("   ")
        with self.assertRaises(ValidationError):
            validate_full_name("A" * 61)

    def test_validate_email_format(self):
        self.assertEqual(validate_email_format("can@itu.edu.tr"), "can@itu.edu.tr")
        for bad in ["", "not-an-email", "a@localhost", "@itu.edu.tr", "a@.com"]:
            with self.subTest(bad=bad):
                with self.assertRaises(ValidationError):
                    validate_email_format(bad)

    def test_validate_preferences(self):
        self.assertEqual(validate_preferences(7, "expiry"), (7, "expiry"))
        with self.assertRaises(ValidationError):
            validate_preferences(-1, "expiry")
        with self.assertRaises(ValidationError):
            validate_preferences(366, "title")
        with self.assertRaises(ValidationError):
            validate_preferences(7, "invalid_sort")


@unittest.skipUnless(
    os.getenv("RUN_MYSQL_TESTS") == "1",
    "set RUN_MYSQL_TESTS=1 to run live MySQL repository checks",
)
class LiveAccountRepositoryTests(unittest.TestCase):
    def setUp(self):
        config = {
            "DB_HOST": Config.DB_HOST,
            "DB_PORT": Config.DB_PORT,
            "DB_NAME": Config.DB_NAME,
            "DB_USER": Config.DB_USER,
            "DB_PASSWORD": Config.DB_PASSWORD,
            "DB_CONNECT_TIMEOUT": Config.DB_CONNECT_TIMEOUT,
        }
        self.connection = connect_from_config(config)

    def tearDown(self):
        self.connection.rollback()
        self.connection.close()

    def _create_sample_user(self, *, role="member"):
        uid = new_uuid7()
        email = normalize_email(f"RepoTest-{uuid.uuid4()}@example.test")
        pw_hash = hash_password("SecurePass123!")
        return UserRepository.create_with_preferences(
            self.connection,
            user_id=uid,
            full_name="Can Test",
            normalized_email=email,
            password_hash=pw_hash,
            role=role,
        )

    def test_create_with_preferences_and_duplicate_email_rejection(self):
        created = self._create_sample_user()
        self.assertEqual(created.role, "member")
        self.assertTrue(created.is_active)
        self.assertEqual(created.token_version, 0)

        prefs = PreferenceRepository.get_for_user(self.connection, created.user_id)
        self.assertIsNotNone(prefs)
        self.assertEqual(prefs.expiry_alert_days, DEFAULT_EXPIRY_ALERT_DAYS)
        self.assertEqual(prefs.preferred_sort_order, DEFAULT_SORT_ORDER)
        self.assertEqual(prefs.dietary_tags, ())

        with self.assertRaises(ConflictError):
            UserRepository.create_with_preferences(
                self.connection,
                user_id=new_uuid7(),
                full_name="Duplicate",
                normalized_email=created.normalized_email,
                password_hash=hash_password("AnotherPass123!"),
            )

    def test_find_by_email_and_active_lookup_and_token_version(self):
        created = self._create_sample_user()
        auth_rec = UserRepository.find_by_email(self.connection, created.normalized_email)
        self.assertIsNotNone(auth_rec)
        self.assertTrue(verify_password(auth_rec.password_hash, "SecurePass123!"))

        active = UserRepository.get_active_by_id(self.connection, created.user_id)
        self.assertIsNotNone(active)
        self.assertEqual(active.token_version, 0)

        new_tv = UserRepository.increment_token_version(self.connection, created.user_id)
        self.assertEqual(new_tv, 1)

        new_tv = UserRepository.update_password(
            self.connection, created.user_id, hash_password("NewPass456!")
        )
        self.assertEqual(new_tv, 2)

        disabled = UserRepository.set_status(
            self.connection, created.user_id, is_active=False, role="admin"
        )
        self.assertFalse(disabled.is_active)
        self.assertEqual(disabled.role, "admin")
        self.assertEqual(disabled.token_version, 3)
        self.assertIsNone(UserRepository.get_active_by_id(self.connection, created.user_id))

    def test_preferences_update_tags_and_reset(self):
        created = self._create_sample_user()
        all_tags = PreferenceRepository.list_all_dietary_tags(self.connection)
        self.assertGreaterEqual(len(all_tags), 2)

        updated = PreferenceRepository.update_for_user(
            self.connection,
            created.user_id,
            expiry_alert_days=14,
            preferred_sort_order="prep_time",
        )
        self.assertEqual(updated.expiry_alert_days, 14)
        self.assertEqual(updated.preferred_sort_order, "prep_time")

        chosen_ids = [all_tags[0].tag_id, all_tags[1].tag_id]
        tags = PreferenceRepository.replace_tags(self.connection, created.user_id, chosen_ids)
        self.assertEqual({t.tag_id for t in tags}, set(chosen_ids))

        with self.assertRaises(ValidationError):
            PreferenceRepository.replace_tags(self.connection, created.user_id, [99999999])

        reset = PreferenceRepository.reset_for_user(self.connection, created.user_id)
        self.assertEqual(reset.expiry_alert_days, DEFAULT_EXPIRY_ALERT_DAYS)
        self.assertEqual(reset.preferred_sort_order, DEFAULT_SORT_ORDER)
        self.assertEqual(reset.dietary_tags, ())

    def test_delete_account_cascade_removes_owned_records_safely(self):
        created = self._create_sample_user()
        raw_id = created.user_id.bytes
        with self.connection.cursor() as cursor:
            cursor.execute("SELECT ingredient_id, default_unit_id FROM Ingredients LIMIT 1")
            ing = cursor.fetchone()
            cursor.execute(
                """
                INSERT INTO PantryItems
                    (user_id, ingredient_id, unit_id, initial_quantity, remaining_quantity, storage_location)
                VALUES (%s, %s, %s, 10.000000, 5.000000, 'Fridge')
                """,
                (raw_id, ing["ingredient_id"], ing["default_unit_id"]),
            )
            pantry_id = cursor.lastrowid
            cursor.execute(
                "INSERT INTO ShoppingLists (user_id, title) VALUES (%s, 'Groceries')",
                (raw_id,),
            )
            list_id = cursor.lastrowid
            cursor.execute(
                """
                INSERT INTO ShoppingListItems
                    (list_id, ingredient_id, unit_id, quantity, is_purchased, purchased_pantry_item_id)
                VALUES (%s, %s, %s, 5.000000, 1, %s)
                """,
                (list_id, ing["ingredient_id"], ing["default_unit_id"], pantry_id),
            )
            cursor.execute(
                "INSERT INTO ConsumptionEvents (user_id, event_type) VALUES (%s, 'direct')",
                (raw_id,),
            )
            event_id = cursor.lastrowid
            cursor.execute(
                """
                INSERT INTO ConsumptionItems (event_id, pantry_item_id, quantity_deducted)
                VALUES (%s, %s, 5.000000)
                """,
                (event_id, pantry_id),
            )
            cursor.execute(
                "INSERT INTO Recipes (author_id, title, base_servings) VALUES (%s, 'Draft Toast', 1)",
                (raw_id,),
            )

        deleted = UserRepository.delete_account_cascade(self.connection, created.user_id)
        self.assertTrue(deleted)
        self.assertIsNone(UserRepository.get_by_id(self.connection, created.user_id))


if __name__ == "__main__":
    unittest.main()
