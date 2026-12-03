"""Unit tests for reference data and deterministic seed/benchmark generators (WBS-2.2 & WBS-2.3)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from pathlib import Path
import re
import unittest

from smart_pantry.core.security import verify_password
from smart_pantry.seed_data import (
    CURATED_INGREDIENTS,
    INGREDIENTS_BY_ID,
    REFERENCE_UNITS,
    SEED_DIETARY_TAGS,
    UNITS_BY_ID,
)
from smart_pantry.seed_generator import (
    DEFAULT_REFERENCE_DATE,
    DEFAULT_SEED,
    DEMO_ADMIN_PASSWORD,
    DEMO_MEMBER_PASSWORD,
    generate_functional_dataset,
    iter_pantry_benchmark_batches,
    iter_recipe_benchmark_batches,
    validate_dataset_integrity,
)


ROOT = Path(__file__).resolve().parents[1]


class ReferenceDataTests(unittest.TestCase):
    def test_reference_units_and_base_multipliers_are_valid_and_unique(self):
        self.assertEqual(len(REFERENCE_UNITS), 10)
        self.assertEqual(len({u.unit_id for u in REFERENCE_UNITS}), 10)
        self.assertEqual(len({u.symbol for u in REFERENCE_UNITS}), 10)
        self.assertEqual(len({u.full_name for u in REFERENCE_UNITS}), 10)

        # Each dimension has a canonical base unit with multiplier 1
        by_dim: dict[str, list] = {"mass": [], "volume": [], "count": []}
        for u in REFERENCE_UNITS:
            self.assertGreater(u.base_multiplier, Decimal("0"))
            by_dim[u.measurement_type].append(u)
        for dim, units in by_dim.items():
            with self.subTest(dimension=dim):
                bases = [u for u in units if u.base_multiplier == Decimal("1")]
                self.assertEqual(len(bases), 1)

    def test_reference_migration_aligns_with_seed_specs(self):
        sql = (ROOT / "migrations" / "002_reference_data.up.sql").read_text(encoding="utf-8")
        for unit in REFERENCE_UNITS:
            pattern = rf"\({unit.unit_id},\s*'{re.escape(unit.symbol)}',\s*'{re.escape(unit.full_name)}',\s*'{unit.measurement_type}'"
            self.assertRegex(sql, pattern)
        for tag in SEED_DIETARY_TAGS[:6]:
            self.assertIn(f"({tag.tag_id}, '{tag.name}')", sql)
        for ing in CURATED_INGREDIENTS[:25]:
            self.assertIn(
                f"({ing.ingredient_id}, '{ing.name}', '{ing.category}', {ing.default_unit_id}, NULL)",
                sql,
            )

    def test_curated_ingredients_and_tags_satisfy_uniqueness_and_unit_defaults(self):
        self.assertEqual(len(SEED_DIETARY_TAGS), 8)
        self.assertEqual(len({t.name for t in SEED_DIETARY_TAGS}), 8)

        self.assertEqual(len(CURATED_INGREDIENTS), 120)
        self.assertEqual(len({i.ingredient_id for i in CURATED_INGREDIENTS}), 120)
        self.assertEqual(len({i.name.lower() for i in CURATED_INGREDIENTS}), 120)
        for ing in CURATED_INGREDIENTS:
            self.assertTrue(ing.name.strip())
            self.assertTrue(ing.category.strip())
            self.assertIn(ing.default_unit_id, UNITS_BY_ID)


class FunctionalSeedGeneratorTests(unittest.TestCase):
    def test_functional_dataset_counts_and_integrity(self):
        dataset = generate_functional_dataset(
            seed=DEFAULT_SEED,
            reference_date=DEFAULT_REFERENCE_DATE,
            hash_passwords=False,
        )
        self.assertEqual(
            dataset.counts(),
            {
                "Units": 10,
                "DietaryTags": 8,
                "Users": 102,
                "UserPreferences": 102,
                "Ingredients": 120,
                "PantryItems": 3000,
                "Recipes": 200,
                "RecipeIngredients": 1600,
                "UserDietaryTags": 80,
                "RecipeDietaryTags": 260,
                "ShoppingLists": 180,
                "ShoppingListItems": 1200,
                "ConsumptionEvents": 600,
                "ConsumptionItems": 1800,
            },
        )
        self.assertEqual(validate_dataset_integrity(dataset), [])

        # Verify expected domain mixes exist (admins, disabled, moderated, unknown expiry, confirmed purchases)
        self.assertEqual(sum(1 for u in dataset.users if u["role"] == "admin"), 2)
        self.assertEqual(sum(1 for u in dataset.users if u["is_active"] == 0), 4)
        self.assertGreater(sum(1 for p in dataset.pantry_items if p["expiration_date"] is None), 0)
        self.assertGreater(
            sum(1 for p in dataset.pantry_items if p["remaining_quantity"] == Decimal("0")), 0
        )
        self.assertGreater(
            sum(1 for r in dataset.recipes if r["moderation_reason"] is not None), 0
        )
        self.assertGreater(
            sum(
                1
                for item in dataset.shopping_list_items
                if item["purchased_pantry_item_id"] is not None
            ),
            0,
        )

    def test_functional_dataset_is_deterministic_for_fixed_seed(self):
        first = generate_functional_dataset(
            seed=99991,
            reference_date=date(2026, 12, 1),
            hash_passwords=False,
        )
        second = generate_functional_dataset(
            seed=99991,
            reference_date=date(2026, 12, 1),
            hash_passwords=False,
        )
        self.assertEqual(first.users, second.users)
        self.assertEqual(first.pantry_items, second.pantry_items)
        self.assertEqual(first.recipes, second.recipes)
        self.assertEqual(first.recipe_ingredients, second.recipe_ingredients)
        self.assertEqual(first.shopping_list_items, second.shopping_list_items)
        self.assertEqual(first.consumption_items, second.consumption_items)

    def test_functional_dataset_produces_real_argon2id_hashes(self):
        dataset = generate_functional_dataset(
            seed=DEFAULT_SEED,
            reference_date=DEFAULT_REFERENCE_DATE,
            hash_passwords=True,
        )
        admin = next(u for u in dataset.users if u["role"] == "admin")
        member = next(u for u in dataset.users if u["role"] == "member")
        self.assertTrue(admin["password_hash"].startswith("$argon2id$"))
        self.assertTrue(member["password_hash"].startswith("$argon2id$"))
        self.assertTrue(verify_password(admin["password_hash"], DEMO_ADMIN_PASSWORD))
        self.assertTrue(verify_password(member["password_hash"], DEMO_MEMBER_PASSWORD))


class BenchmarkSeedGeneratorTests(unittest.TestCase):
    def test_pantry_benchmark_generates_100k_valid_deterministic_rows(self):
        dataset = generate_functional_dataset(hash_passwords=False)
        member_ids = [u["user_id"] for u in dataset.users if u["role"] == "member" and u["is_active"] == 1]

        batches_a = list(
            iter_pantry_benchmark_batches(
                member_ids, seed=DEFAULT_SEED, total_rows=100_000, batch_size=20_000
            )
        )
        self.assertEqual(len(batches_a), 5)
        self.assertEqual(sum(len(b) for b in batches_a), 100_000)

        # Spot-check invariants across first and last batch
        for row in batches_a[0][:250] + batches_a[-1][-250:]:
            owner_bytes, iid, unit_id, init_q, rem_q, location, _exp, _c, _u = row
            self.assertEqual(len(owner_bytes), 16)
            ing = INGREDIENTS_BY_ID[iid]
            self.assertEqual(
                UNITS_BY_ID[unit_id].measurement_type,
                UNITS_BY_ID[ing.default_unit_id].measurement_type,
            )
            self.assertGreater(init_q, Decimal("0"))
            self.assertGreaterEqual(rem_q, Decimal("0"))
            self.assertLessEqual(rem_q, init_q)
            self.assertTrue(location.strip())

        # Determinism check on first batch
        first_batch_b = next(
            iter_pantry_benchmark_batches(
                member_ids, seed=DEFAULT_SEED, total_rows=100_000, batch_size=20_000
            )
        )
        self.assertEqual(batches_a[0][:100], first_batch_b[:100])

    def test_recipe_benchmark_generates_50k_unique_valid_lines(self):
        dataset = generate_functional_dataset(hash_passwords=False)
        member_ids = [u["user_id"] for u in dataset.users if u["role"] == "member" and u["is_active"] == 1]

        recipe_count = 0
        line_count = 0
        seen_keys: set[tuple[int, int]] = set()
        for recipe_rows, line_rows in iter_recipe_benchmark_batches(
            member_ids,
            seed=DEFAULT_SEED,
            total_lines=50_000,
            lines_per_recipe=10,
            batch_recipes=1000,
        ):
            recipe_count += len(recipe_rows)
            line_count += len(line_rows)
            for recipe_id, iid, unit_id, qty, _note in line_rows:
                key = (recipe_id, iid)
                self.assertNotIn(key, seen_keys)
                seen_keys.add(key)
                ing = INGREDIENTS_BY_ID[iid]
                self.assertEqual(
                    UNITS_BY_ID[unit_id].measurement_type,
                    UNITS_BY_ID[ing.default_unit_id].measurement_type,
                )
                self.assertGreater(qty, Decimal("0"))

        self.assertEqual(recipe_count, 5_000)
        self.assertEqual(line_count, 50_000)


if __name__ == "__main__":
    unittest.main()
