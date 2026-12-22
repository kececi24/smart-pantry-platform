"""Validation and live MySQL coverage for consumption and reporting."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
import os
import threading
import unittest
from unittest.mock import MagicMock, patch
import uuid

from smart_pantry.config import Config
from smart_pantry.core.database import connect_from_config
from smart_pantry.core.errors import (
    ConflictError,
    InsufficientStockError,
    NotFoundError,
    ValidationError,
)
from smart_pantry.core.identifiers import new_uuid7, uuid_to_db
from smart_pantry.models.consumption import (
    month_bounds,
    validate_history_filters,
    validate_positive_quantity,
    validate_positive_servings,
)
from smart_pantry.repositories.consumption_repository import ConsumptionRepository
from smart_pantry.repositories.user_repository import UserRepository
from smart_pantry.services.consumption_service import (
    ConsumptionService,
)


class ConsumptionValidationTests(unittest.TestCase):
    def test_positive_quantity_uses_decimal_and_six_places(self):
        self.assertEqual(
            validate_positive_quantity("1.2345674"), Decimal("1.234567")
        )
        self.assertEqual(validate_positive_quantity(2), Decimal("2.000000"))
        for invalid in ("", "0", "-1", "NaN", float("inf"), 1.5, True):
            with self.subTest(invalid=invalid):
                with self.assertRaises(ValidationError):
                    validate_positive_quantity(invalid)

    def test_servings_and_history_filters(self):
        self.assertEqual(validate_positive_servings(4), 4)
        for invalid in (0, -1, True, 65536, "bad"):
            with self.subTest(invalid=invalid):
                with self.assertRaises(ValidationError):
                    validate_positive_servings(invalid)

        start = datetime(2026, 1, 1)
        end = datetime(2026, 2, 1)
        checked = validate_history_filters(
            start_at=start,
            end_at=end,
            event_type="direct",
            recipe_id=None,
            limit=25,
            offset=0,
        )
        self.assertEqual(checked, (start, end, "direct", None, 25, 0))
        with self.assertRaises(ValidationError):
            validate_history_filters(
                start_at=end,
                end_at=start,
                event_type=None,
                recipe_id=None,
                limit=25,
                offset=0,
            )
        with self.assertRaises(ValidationError):
            validate_history_filters(
                start_at=None,
                end_at=None,
                event_type="invalid",
                recipe_id=None,
                limit=101,
                offset=-1,
            )

    def test_month_bounds_are_half_open(self):
        self.assertEqual(
            month_bounds(2026, 12),
            (datetime(2026, 12, 1), datetime(2027, 1, 1)),
        )
        for year, month in ((9999, 1), (2026, 0), (2026, 13)):
            with self.subTest(year=year, month=month):
                with self.assertRaises(ValidationError):
                    month_bounds(year, month)

    def test_fifo_repository_uses_parameterized_window_query(self):
        cursor = MagicMock()
        cursor.__enter__.return_value = cursor
        cursor.fetchall.return_value = [
            {"pantry_item_id": 10, "quantity": Decimal("2.500000")}
        ]
        connection = MagicMock()
        connection.cursor.return_value = cursor
        user_id = uuid.uuid4()

        allocations = ConsumptionRepository.fifo_allocations(
            connection,
            user_id,
            (10, 11),
            ((1, "mass", Decimal("2.5")),),
            current_date=datetime(2026, 1, 1).date(),
        )

        sql, params = cursor.execute.call_args.args
        self.assertIn("SUM(available_base) OVER", sql)
        self.assertIn("PARTITION BY ingredient_id", sql)
        self.assertIn("ROWS UNBOUNDED PRECEDING", sql)
        self.assertNotIn("1 PRECEDING", sql)
        self.assertIn("CEILING(allocated_base / base_multiplier * 1000000)", sql)
        self.assertNotIn("ROUND(allocated_base", sql)
        self.assertNotIn(str(user_id), sql)
        self.assertIn(uuid_to_db(user_id), params)
        self.assertEqual(allocations[0].pantry_item_id, 10)
        self.assertEqual(allocations[0].quantity, Decimal("2.500000"))

@unittest.skipUnless(
    os.getenv("RUN_MYSQL_TESTS") == "1",
    "set RUN_MYSQL_TESTS=1 to run live MySQL consumption checks",
)
class LiveConsumptionTests(unittest.TestCase):
    @staticmethod
    def _config():
        return {
            "DB_HOST": Config.DB_HOST,
            "DB_PORT": Config.DB_PORT,
            "DB_NAME": Config.DB_NAME,
            "DB_USER": Config.DB_USER,
            "DB_PASSWORD": Config.DB_PASSWORD,
            "DB_CONNECT_TIMEOUT": Config.DB_CONNECT_TIMEOUT,
        }

    def setUp(self):
        self.connection = connect_from_config(self._config())
        self.user_ids: list[uuid.UUID] = []
        self.user_id = self._create_user()

    def tearDown(self):
        self.connection.rollback()
        for user_id in reversed(self.user_ids):
            UserRepository.delete_account_cascade(self.connection, user_id)
        self.connection.commit()
        self.connection.close()

    def _create_user(self) -> uuid.UUID:
        user_id = new_uuid7()
        UserRepository.create_with_preferences(
            self.connection,
            user_id=user_id,
            full_name="Consumption Test User",
            normalized_email=f"consumption-{uuid.uuid4()}@example.test",
            password_hash="test-only",
        )
        self.connection.commit()
        self.user_ids.append(user_id)
        return user_id

    def _create_lot(
        self,
        *,
        quantity: str,
        ingredient_id: int = 1,
        unit_id: int = 1,
        created_at: str = "2026-01-01 10:00:00",
        expiration_date: str | None = "2099-01-01",
        user_id: uuid.UUID | None = None,
    ) -> int:
        with self.connection.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO PantryItems
                    (user_id, ingredient_id, unit_id, initial_quantity,
                     remaining_quantity, storage_location, expiration_date, created_at)
                VALUES (%s, %s, %s, %s, %s, 'Pantry', %s, %s)
                """,
                (
                    uuid_to_db(user_id or self.user_id),
                    ingredient_id,
                    unit_id,
                    Decimal(quantity),
                    Decimal(quantity),
                    expiration_date,
                    created_at,
                ),
            )
            lot_id = int(cursor.lastrowid)
        self.connection.commit()
        return lot_id

    def _create_recipe(
        self,
        *,
        required_quantity: str = "750",
        ingredient_id: int = 1,
        unit_id: int = 1,
        base_servings: int = 2,
        title: str = "Rice Bowl",
    ) -> int:
        with self.connection.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO Recipes
                    (author_id, title, instructions, base_servings, status)
                VALUES (%s, %s, 'Cook it.', %s, 'published')
                """,
                (uuid_to_db(self.user_id), title, base_servings),
            )
            recipe_id = int(cursor.lastrowid)
            cursor.execute(
                """
                INSERT INTO RecipeIngredients
                    (recipe_id, ingredient_id, unit_id, required_quantity)
                VALUES (%s, %s, %s, %s)
                """,
                (recipe_id, ingredient_id, unit_id, Decimal(required_quantity)),
            )
        self.connection.commit()
        return recipe_id

    def _remaining(self, lot_id: int) -> Decimal:
        with self.connection.cursor() as cursor:
            cursor.execute(
                "SELECT remaining_quantity FROM PantryItems WHERE pantry_item_id = %s",
                (lot_id,),
            )
            return Decimal(cursor.fetchone()["remaining_quantity"])

    def test_cooking_allocates_fifo_across_compatible_units(self):
        other_user = self._create_user()
        foreign_lot = self._create_lot(
            quantity="1000",
            unit_id=1,
            created_at="2024-01-01 10:00:00",
            user_id=other_user,
        )
        old_kg = self._create_lot(quantity="0.5", unit_id=2)
        newer_g = self._create_lot(
            quantity="400", unit_id=1, created_at="2026-01-02 10:00:00"
        )
        expired = self._create_lot(
            quantity="1000",
            unit_id=1,
            created_at="2025-01-01 10:00:00",
            expiration_date="2025-01-02",
        )
        recipe_id = self._create_recipe()

        event = ConsumptionService.record_cooking(
            self.user_id, recipe_id, 2, connection=self.connection
        )

        self.assertEqual(event.event_type, "cooking")
        self.assertEqual(event.servings_cooked, 2)
        self.assertEqual(
            [(line.pantry_item_id, line.quantity_deducted) for line in event.deductions],
            [(old_kg, Decimal("0.500000")), (newer_g, Decimal("250.000000"))],
        )
        self.assertEqual(self._remaining(old_kg), Decimal("0.000000"))
        self.assertEqual(self._remaining(newer_g), Decimal("150.000000"))
        self.assertEqual(self._remaining(expired), Decimal("1000.000000"))
        self.assertEqual(self._remaining(foreign_lot), Decimal("1000.000000"))

    def test_cooking_from_a_coarser_unit_rounds_up_instead_of_failing(self):
        # 1 egg (pc) from a lot kept in dozens is 0.0833... dozen; rounding to
        # nearest gave 0.083333 dozen = 0.999996 pc and a false shortage.
        dozen_lot = self._create_lot(quantity="1", ingredient_id=9, unit_id=10)
        recipe_id = self._create_recipe(
            required_quantity="1", ingredient_id=9, unit_id=9, base_servings=1
        )

        event = ConsumptionService.record_cooking(
            self.user_id, recipe_id, 1, connection=self.connection
        )

        self.assertEqual(
            [(line.pantry_item_id, line.quantity_deducted) for line in event.deductions],
            [(dozen_lot, Decimal("0.083334"))],
        )
        self.assertEqual(self._remaining(dozen_lot), Decimal("0.916666"))

    def test_failure_and_insufficient_stock_roll_back_every_change(self):
        lot_id = self._create_lot(quantity="10")
        with self.assertRaises(ValidationError):
            ConsumptionService.record_direct(
                self.user_id,
                1,
                Decimal("1"),
                4,
                connection=self.connection,
            )
        self.assertEqual(self._remaining(lot_id), Decimal("10.000000"))

        with patch.object(
            ConsumptionRepository,
            "insert_deductions",
            side_effect=RuntimeError("injected detail failure"),
        ):
            with self.assertRaises(RuntimeError):
                ConsumptionService.record_direct(
                    self.user_id,
                    1,
                    Decimal("4"),
                    1,
                    connection=self.connection,
                )
        self.assertEqual(self._remaining(lot_id), Decimal("10.000000"))

        with self.connection.cursor() as cursor:
            cursor.execute(
                "SELECT COUNT(*) AS total FROM ConsumptionEvents WHERE user_id = %s",
                (uuid_to_db(self.user_id),),
            )
            self.assertEqual(int(cursor.fetchone()["total"]), 0)

        with self.assertRaises(InsufficientStockError):
            ConsumptionService.record_direct(
                self.user_id,
                1,
                Decimal("11"),
                1,
                connection=self.connection,
            )
        self.assertEqual(self._remaining(lot_id), Decimal("10.000000"))

    def test_direct_correction_and_deletion_restore_stock(self):
        lot_id = self._create_lot(quantity="10")
        event = ConsumptionService.record_direct(
            self.user_id, 1, Decimal("4"), 1, connection=self.connection
        )
        original_time = event.consumed_at
        self.assertEqual(self._remaining(lot_id), Decimal("6.000000"))

        corrected = ConsumptionService.correct_direct(
            event.event_id,
            self.user_id,
            1,
            Decimal("7"),
            1,
            connection=self.connection,
        )
        self.assertEqual(corrected.event_id, event.event_id)
        self.assertEqual(corrected.consumed_at, original_time)
        self.assertEqual(self._remaining(lot_id), Decimal("3.000000"))

        with self.assertRaises(InsufficientStockError):
            ConsumptionService.correct_direct(
                event.event_id,
                self.user_id,
                1,
                Decimal("20"),
                1,
                connection=self.connection,
            )
        self.assertEqual(self._remaining(lot_id), Decimal("3.000000"))
        unchanged = ConsumptionRepository.get_owned_event(
            self.connection, self.user_id, event.event_id
        )
        self.assertEqual(unchanged.deductions[0].quantity_deducted, Decimal("7.000000"))

        with patch.object(
            ConsumptionRepository,
            "delete_event",
            side_effect=RuntimeError("injected deletion failure"),
        ):
            with self.assertRaises(RuntimeError):
                ConsumptionService.delete_event(
                    event.event_id, self.user_id, connection=self.connection
                )
        self.assertEqual(self._remaining(lot_id), Decimal("3.000000"))
        self.assertIsNotNone(
            ConsumptionRepository.get_owned_event(
                self.connection, self.user_id, event.event_id
            )
        )

        ConsumptionService.delete_event(
            event.event_id, self.user_id, connection=self.connection
        )
        self.assertEqual(self._remaining(lot_id), Decimal("10.000000"))
        self.assertIsNone(
            ConsumptionRepository.get_owned_event(
                self.connection, self.user_id, event.event_id
            )
        )

    def test_cooking_correction_restores_then_reallocates_with_fifo_sql(self):
        oldest = self._create_lot(quantity="5")
        newer = self._create_lot(
            quantity="11", created_at="2026-01-02 10:00:00"
        )
        expired = self._create_lot(
            quantity="100",
            created_at="2025-01-01 10:00:00",
            expiration_date="2025-01-02",
        )
        recipe_id = self._create_recipe(required_quantity="8", base_servings=1)

        event = ConsumptionService.record_cooking(
            self.user_id, recipe_id, 1, connection=self.connection
        )
        self.assertEqual(
            [(line.pantry_item_id, line.quantity_deducted) for line in event.deductions],
            [(oldest, Decimal("5.000000")), (newer, Decimal("3.000000"))],
        )

        corrected = ConsumptionService.correct_cooking(
            event.event_id,
            self.user_id,
            recipe_id,
            2,
            connection=self.connection,
        )
        self.assertEqual(
            [(line.pantry_item_id, line.quantity_deducted) for line in corrected.deductions],
            [(oldest, Decimal("5.000000")), (newer, Decimal("11.000000"))],
        )
        self.assertEqual(self._remaining(oldest), Decimal("0.000000"))
        self.assertEqual(self._remaining(newer), Decimal("0.000000"))
        self.assertEqual(self._remaining(expired), Decimal("100.000000"))

    def test_history_is_owner_scoped_and_monthly_report_is_not_multiplied(self):
        self._create_lot(quantity="1000")
        recipe_id = self._create_recipe(required_quantity="100", base_servings=1)
        cooking = ConsumptionService.record_cooking(
            self.user_id, recipe_id, 1, connection=self.connection
        )
        direct = ConsumptionService.record_direct(
            self.user_id, 1, Decimal("50"), 1, connection=self.connection
        )
        with self.connection.cursor() as cursor:
            cursor.execute(
                "UPDATE ConsumptionEvents SET consumed_at = '2026-01-10 12:00:00' WHERE event_id = %s",
                (cooking.event_id,),
            )
            cursor.execute(
                "UPDATE ConsumptionEvents SET consumed_at = '2026-01-31 23:59:59' WHERE event_id = %s",
                (direct.event_id,),
            )
        self.connection.commit()

        other_user = self._create_user()
        other_lot = self._create_lot(quantity="10", user_id=other_user)
        other_event = ConsumptionService.record_direct(
            other_user, 1, Decimal("1"), 1, connection=self.connection
        )

        history = ConsumptionService.history_for_user(
            self.user_id,
            start_at=datetime(2026, 1, 1),
            end_at=datetime(2026, 2, 1),
            limit=1,
            connection=self.connection,
        )
        self.assertEqual(history.total, 2)
        self.assertEqual(len(history.events), 1)
        self.assertEqual(history.events[0].event_id, direct.event_id)
        self.assertEqual(self._remaining(other_lot), Decimal("9.000000"))
        with self.assertRaises(NotFoundError):
            ConsumptionService.delete_event(
                other_event.event_id, self.user_id, connection=self.connection
            )

        report = ConsumptionService.monthly_report(
            self.user_id, 2026, 1, connection=self.connection
        )
        self.assertEqual(report.event_counts.total, 2)
        self.assertEqual(report.event_counts.cooking, 1)
        self.assertEqual(report.event_counts.direct, 1)
        self.assertEqual(report.ingredient_totals[0].quantity, Decimal("150.0000000000"))
        self.assertEqual(report.most_cooked_recipes[0].recipe_id, recipe_id)
        self.assertEqual(report.most_cooked_recipes[0].cook_count, 1)

        empty = ConsumptionService.monthly_report(
            self.user_id, 2026, 2, connection=self.connection
        )
        self.assertEqual(empty.event_counts.total, 0)
        self.assertEqual(empty.ingredient_totals, ())

    def test_concurrent_last_stock_allows_at_most_one_commit(self):
        self._create_lot(quantity="10")
        barrier = threading.Barrier(2)
        results: list[str] = []
        result_lock = threading.Lock()

        def consume():
            connection = connect_from_config(self._config())
            try:
                barrier.wait(timeout=5)
                ConsumptionService.record_direct(
                    self.user_id,
                    1,
                    Decimal("8"),
                    1,
                    connection=connection,
                )
            except InsufficientStockError:
                outcome = "insufficient"
            else:
                outcome = "committed"
            finally:
                connection.close()
            with result_lock:
                results.append(outcome)

        threads = [threading.Thread(target=consume) for _ in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=15)

        self.assertEqual(sorted(results), ["committed", "insufficient"])
        with self.connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT remaining_quantity
                FROM PantryItems
                WHERE user_id = %s AND ingredient_id = 1
                """,
                (uuid_to_db(self.user_id),),
            )
            self.assertEqual(Decimal(cursor.fetchone()["remaining_quantity"]), Decimal("2.000000"))


if __name__ == "__main__":
    unittest.main()
