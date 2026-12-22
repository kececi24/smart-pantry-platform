from pathlib import Path
import unittest

from smart_pantry import create_app
from smart_pantry.core.identifiers import new_uuid7, uuid_from_db, uuid_to_db
from smart_pantry.core.migration_runner import discover_migrations, split_sql_statements


ROOT = Path(__file__).resolve().parents[1]


class MigrationContractTests(unittest.TestCase):
    def test_both_numbered_migrations_have_up_and_down_scripts(self):
        migrations = discover_migrations(ROOT / "migrations")
        self.assertEqual(
            [migration.version for migration in migrations],
            [1, 2, 3, 4, 5, 6, 7, 8, 9],
        )
        self.assertTrue(all(migration.up_path.exists() for migration in migrations))
        self.assertTrue(all(migration.down_path.exists() for migration in migrations))

    def test_initial_schema_defines_exactly_fourteen_domain_tables(self):
        path = ROOT / "migrations" / "001_initial_schema.up.sql"
        statements = split_sql_statements(path.read_text(encoding="utf-8"))
        creates = [statement for statement in statements if statement.upper().startswith("CREATE TABLE")]
        self.assertEqual(len(creates), 14)
        actual_names = {
            statement.split(None, 3)[2].strip("`").lower() for statement in creates
        }
        expected_names = {
            "users",
            "userpreferences",
            "units",
            "ingredients",
            "pantryitems",
            "recipes",
            "dietarytags",
            "shoppinglists",
            "consumptionevents",
            "recipeingredients",
            "shoppinglistitems",
            "consumptionitems",
            "userdietarytags",
            "recipedietarytags",
        }
        self.assertEqual(actual_names, expected_names)

    def test_initial_schema_contains_required_integrity_features(self):
        sql = (ROOT / "migrations" / "001_initial_schema.up.sql").read_text(
            encoding="utf-8"
        )
        required_fragments = [
            "ENGINE=InnoDB",
            "CHECK (",
            "FOREIGN KEY",
            "ON DELETE CASCADE",
            "ON DELETE SET NULL",
            "idx_pantry_user_expiration",
            "idx_pantry_user_ingredient",
            "idx_recipes_status_prep_time",
            "idx_consumption_user_date",
            "user_id BINARY(16)",
            "full_name VARCHAR(60)",
            "password_hash VARCHAR(255)",
        ]
        for fragment in required_fragments:
            with self.subTest(fragment=fragment):
                self.assertIn(fragment, sql)

    def test_uuid7_binary_round_trip(self):
        identifier = new_uuid7()
        self.assertEqual(identifier.version, 7)
        self.assertEqual(identifier.variant, "specified in RFC 4122")
        self.assertEqual(len(uuid_to_db(identifier)), 16)
        self.assertEqual(uuid_from_db(uuid_to_db(identifier)), identifier)

    def test_sql_splitter_ignores_comments_and_quoted_semicolons(self):
        sql = "-- comment;\nINSERT INTO T VALUES ('a;b'); /* c; */ SELECT 1;"
        self.assertEqual(
            split_sql_statements(sql),
            ["INSERT INTO T VALUES ('a;b')", "SELECT 1"],
        )


class ApplicationFactoryTests(unittest.TestCase):
    def test_factory_accepts_test_mapping_without_connecting_to_mysql(self):
        app = create_app({"TESTING": True, "SECRET_KEY": "test"})
        client = app.test_client()
        response = client.get("/")
        self.assertEqual(response.status_code, 200)


if __name__ == "__main__":
    unittest.main()

