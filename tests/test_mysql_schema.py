"""Live MySQL integration checks.

Set RUN_MYSQL_TESTS=1 and the DB_* environment values after applying migrations.
The tests only insert transaction-scoped data and roll it back.
"""

import os
import unittest
import uuid

from smart_pantry.config import Config
from smart_pantry.core.database import connect_from_config
from smart_pantry.core.identifiers import new_uuid7, uuid_to_db


@unittest.skipUnless(
    os.getenv("RUN_MYSQL_TESTS") == "1",
    "set RUN_MYSQL_TESTS=1 to run live MySQL checks",
)
class LiveMySQLSchemaTests(unittest.TestCase):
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
        self.user_id = uuid_to_db(new_uuid7())
        with self.connection.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO Users (user_id, full_name, normalized_email, password_hash)
                VALUES (%s, %s, %s, %s)
                """,
                (
                    self.user_id,
                    "Schema Test User",
                    f"schema-{uuid.uuid4()}@example.test",
                    "test-only",
                ),
            )

    def tearDown(self):
        self.connection.rollback()
        self.connection.close()

    def assert_constraint_rejects(self, sql, parameters):
        with self.assertRaises(Exception) as caught:
            with self.connection.cursor() as cursor:
                cursor.execute(sql, parameters)
        self.assertIn(caught.exception.args[0], {3819, 4025})

    def test_reference_data_counts(self):
        with self.connection.cursor() as cursor:
            cursor.execute("SELECT COUNT(*) AS count FROM Units")
            self.assertEqual(cursor.fetchone()["count"], 10)
            cursor.execute("SELECT COUNT(*) AS count FROM DietaryTags")
            self.assertEqual(cursor.fetchone()["count"], 6)
            cursor.execute("SELECT COUNT(*) AS count FROM Ingredients")
            self.assertEqual(cursor.fetchone()["count"], 25)

    def test_pantry_balance_cannot_exceed_initial_quantity(self):
        self.assert_constraint_rejects(
            """
            INSERT INTO PantryItems (
                user_id, ingredient_id, unit_id, initial_quantity,
                remaining_quantity, storage_location
            ) VALUES (%s, 1, 1, 1, 2, 'Pantry')
            """,
            (self.user_id,),
        )

    def test_published_recipe_requires_instructions(self):
        self.assert_constraint_rejects(
            """
            INSERT INTO Recipes (
                author_id, title, instructions, base_servings, status
            ) VALUES (%s, 'Invalid Published Recipe', NULL, 2, 'published')
            """,
            (self.user_id,),
        )

    def test_direct_event_cannot_have_servings(self):
        self.assert_constraint_rejects(
            """
            INSERT INTO ConsumptionEvents (
                user_id, recipe_id, event_type, servings_cooked
            ) VALUES (%s, NULL, 'direct', 1)
            """,
            (self.user_id,),
        )


if __name__ == "__main__":
    unittest.main()

