"""Pantry inventory status, aggregation, authorization, and validation tests (WBS-4.3, WBS-4.4).

Covers:
- FR-05, FR-06, Q-01, US-11..US-15, US-33 (admin cannot bypass private ownership)
- Compatible-unit Decimal aggregation & exclusion of expired/depleted/incompatible lots
- Custom UserPreferences expiry_alert_days boundary dates & unknown expiration dates
- Cross-account isolation, invalid units, negative stock, malformed dates, referenced deletes
- Live MySQL integration checks when RUN_MYSQL_TESTS=1
"""

from __future__ import annotations

from dataclasses import replace
from datetime import date, datetime
from decimal import Decimal
import os
import unittest
import uuid

from smart_pantry import create_app
from smart_pantry.config import Config, TestConfig
from smart_pantry.core.database import connect_from_config
from smart_pantry.core.errors import ConflictError, NotFoundError, ValidationError
from smart_pantry.core.identifiers import new_uuid7, uuid_to_db
from smart_pantry.core.security import AuthenticatedUser, create_access_token, hash_password
from smart_pantry.models.pantry import (
    IngredientInventoryTotal,
    InventoryStatusCounts,
    PantryLot,
    PantryLotCommand,
    Unit,
    aggregate_pantry_lots,
    classify_lot_status,
)
from smart_pantry.repositories.pantry_repository import (
    LotProtectionState,
    PantryRepository,
)
from smart_pantry.services.catalog_service import CatalogService
from smart_pantry.services.pantry_service import PantryService
from tests.test_catalog_and_pantry import (
    DummyConnection,
    FakeIngredientRepo,
    FakePantryRepo,
    FakeUnitRepo,
    RecordingConnection,
)


REF_DATE = date(2026, 12, 1)


class InventoryAggregationDomainTests(unittest.TestCase):
    """Deterministic fixtures for FR-06 / US-13 compatible-unit aggregation."""

    def setUp(self):
        self.units = {
            1: Unit(1, "g", "gram", "mass", Decimal("1.000000")),
            2: Unit(2, "kg", "kilogram", "mass", Decimal("1000.000000")),
            3: Unit(3, "mg", "milligram", "mass", Decimal("0.001000")),
            4: Unit(4, "ml", "milliliter", "volume", Decimal("1.000000")),
            5: Unit(5, "l", "liter", "volume", Decimal("1000.000000")),
            8: Unit(8, "cup", "metric cup", "volume", Decimal("250.000000")),
            9: Unit(9, "pc", "piece", "count", Decimal("1.000000")),
            10: Unit(10, "dozen", "dozen", "count", Decimal("12.000000")),
        }
        self.owner = new_uuid7()

    def _lot(
        self,
        lot_id: int,
        *,
        ingredient_id: int,
        ingredient_name: str,
        default_unit_id: int,
        unit_id: int,
        initial: str,
        remaining: str,
        expiration: date | None,
        location: str = "Pantry",
    ) -> PantryLot:
        unit = self.units[unit_id]
        default_unit = self.units[default_unit_id]
        return PantryLot(
            pantry_item_id=lot_id,
            user_id=self.owner,
            ingredient_id=ingredient_id,
            unit_id=unit_id,
            initial_quantity=Decimal(initial),
            remaining_quantity=Decimal(remaining),
            storage_location=location,
            expiration_date=expiration,
            ingredient_name=ingredient_name,
            ingredient_category="Staples",
            unit_symbol=unit.symbol,
            unit_full_name=unit.full_name,
            measurement_type=unit.measurement_type,
            base_multiplier=unit.base_multiplier,
            default_unit_id=default_unit.unit_id,
            default_unit_symbol=default_unit.symbol,
        )

    def test_aggregates_compatible_units_and_excludes_expired_and_depleted(self):
        lots = [
            # Flour (default g): 500 g available + 1.5 kg expiring + 200 g expired + 0 g depleted
            self._lot(1, ingredient_id=3, ingredient_name="Flour", default_unit_id=1, unit_id=1, initial="1000", remaining="500", expiration=date(2027, 1, 15)),
            self._lot(2, ingredient_id=3, ingredient_name="Flour", default_unit_id=1, unit_id=2, initial="2", remaining="1.5", expiration=date(2026, 12, 4)),
            self._lot(3, ingredient_id=3, ingredient_name="Flour", default_unit_id=1, unit_id=1, initial="300", remaining="200", expiration=date(2026, 11, 30)),
            self._lot(4, ingredient_id=3, ingredient_name="Flour", default_unit_id=1, unit_id=1, initial="500", remaining="0", expiration=date(2026, 12, 2)),
            # Milk (default ml): 1.25 l available + 2 cup (500 ml) expiring -> 1750 ml usable
            self._lot(5, ingredient_id=7, ingredient_name="Milk", default_unit_id=4, unit_id=5, initial="2", remaining="1.25", expiration=date(2026, 12, 20)),
            self._lot(6, ingredient_id=7, ingredient_name="Milk", default_unit_id=4, unit_id=8, initial="3", remaining="2", expiration=date(2026, 12, 1)),
            # Egg (default pc): 1 dozen unknown expiry -> 12 pc available, no alert
            self._lot(7, ingredient_id=9, ingredient_name="Egg", default_unit_id=9, unit_id=10, initial="1", remaining="1", expiration=None),
        ]

        counts, totals = aggregate_pantry_lots(
            lots, self.units, reference_date=REF_DATE, expiry_alert_days=7
        )
        self.assertEqual(
            counts,
            InventoryStatusCounts(available=3, expiring=2, expired=1, depleted=1),
        )
        self.assertEqual(counts.usable, 5)
        self.assertEqual(counts.total, 7)

        # Ordered by earliest known usable expiry ascending, NULL last: Milk (Dec 1), Flour (Dec 4), Egg (None)
        self.assertEqual([t.ingredient_name for t in totals], ["Milk", "Flour", "Egg"])

        by_name = {t.ingredient_name: t for t in totals}
        flour = by_name["Flour"]
        self.assertEqual(flour.canonical_unit_symbol, "g")
        self.assertEqual(flour.usable_quantity, Decimal("2000.000000"))
        self.assertEqual(flour.available_quantity, Decimal("500.000000"))
        self.assertEqual(flour.expiring_quantity, Decimal("1500.000000"))
        self.assertEqual(flour.expired_quantity, Decimal("200.000000"))
        self.assertEqual(flour.usable_lot_count, 2)
        self.assertEqual(flour.expiring_lot_count, 1)
        self.assertEqual(flour.expired_lot_count, 1)
        self.assertEqual(flour.depleted_lot_count, 1)
        # Skips Nov 30 (expired) and Dec 2 (depleted) -> earliest usable is Dec 4
        self.assertEqual(flour.earliest_usable_expiry, date(2026, 12, 4))

        milk = by_name["Milk"]
        self.assertEqual(milk.usable_quantity, Decimal("1750.000000"))
        self.assertEqual(milk.available_quantity, Decimal("1250.000000"))
        self.assertEqual(milk.expiring_quantity, Decimal("500.000000"))
        self.assertEqual(milk.earliest_usable_expiry, date(2026, 12, 1))

        egg = by_name["Egg"]
        self.assertEqual(egg.usable_quantity, Decimal("12.000000"))
        self.assertEqual(egg.available_quantity, Decimal("12.000000"))
        self.assertEqual(egg.expiring_quantity, Decimal("0.000000"))
        self.assertEqual(egg.expiring_lot_count, 0)
        self.assertEqual(egg.unknown_expiry_lot_count, 1)
        self.assertIsNone(egg.earliest_usable_expiry)

    def test_incompatible_dimension_lot_is_never_combined_into_totals(self):
        lots = [
            # Valid mass lot for Rice (default g)
            self._lot(1, ingredient_id=1, ingredient_name="Rice", default_unit_id=1, unit_id=2, initial="1", remaining="0.75", expiration=date(2027, 1, 1)),
            # Hypothetical corrupt/mismatched volume lot on mass ingredient
            self._lot(2, ingredient_id=1, ingredient_name="Rice", default_unit_id=1, unit_id=4, initial="500", remaining="500", expiration=date(2026, 12, 2)),
        ]
        _counts, totals = aggregate_pantry_lots(
            lots, self.units, reference_date=REF_DATE, expiry_alert_days=7
        )
        self.assertEqual(len(totals), 1)
        rice = totals[0]
        self.assertEqual(rice.usable_quantity, Decimal("750.000000"))
        self.assertEqual(rice.usable_lot_count, 1)
        self.assertEqual(rice.incompatible_lot_count, 1)
        # Earliest usable expiry ignores the incompatible lot's earlier date
        self.assertEqual(rice.earliest_usable_expiry, date(2027, 1, 1))

    def test_alert_window_boundary_dates_zero_and_custom(self):
        # Alert window = 0: only today is expiring; tomorrow is available; yesterday is expired
        self.assertEqual(
            classify_lot_status(Decimal("1"), date(2026, 11, 30), reference_date=REF_DATE, expiry_alert_days=0),
            "expired",
        )
        self.assertEqual(
            classify_lot_status(Decimal("1"), date(2026, 12, 1), reference_date=REF_DATE, expiry_alert_days=0),
            "expiring",
        )
        self.assertEqual(
            classify_lot_status(Decimal("1"), date(2026, 12, 2), reference_date=REF_DATE, expiry_alert_days=0),
            "available",
        )
        self.assertEqual(
            classify_lot_status(Decimal("1"), None, reference_date=REF_DATE, expiry_alert_days=0),
            "available",
        )

        # Alert window = 14: Dec 15 is expiring, Dec 16 is available
        self.assertEqual(
            classify_lot_status(Decimal("1"), date(2026, 12, 15), reference_date=REF_DATE, expiry_alert_days=14),
            "expiring",
        )
        self.assertEqual(
            classify_lot_status(Decimal("1"), date(2026, 12, 16), reference_date=REF_DATE, expiry_alert_days=14),
            "available",
        )


class AggregationSqlContractTests(unittest.TestCase):
    """Verify Q-01 and status-count SQL enforce owner scoping, parameterization, and dimension safety."""

    def test_status_counts_and_aggregation_queries_are_owner_scoped_and_dimension_safe(self):
        repo = PantryRepository()
        user_id = new_uuid7()

        conn_counts = RecordingConnection(
            one={
                "available_count": 4,
                "expiring_count": 2,
                "expired_count": 1,
                "depleted_count": 3,
            }
        )
        counts = repo.get_status_counts(
            conn_counts,
            user_id,
            query="Milk'; DROP TABLE PantryItems; --",
            location="Fridge",
            reference_date=REF_DATE,
            expiry_alert_days=5,
        )
        self.assertEqual(counts, InventoryStatusCounts(4, 2, 1, 3))
        sql_counts, params_counts = conn_counts.executed[0]
        self.assertIn("p.user_id = %s", sql_counts)
        self.assertNotIn("DROP TABLE", sql_counts)
        self.assertIn(user_id.bytes, params_counts)
        self.assertIn(date(2026, 12, 6), params_counts)

        conn_agg = RecordingConnection(
            rows=[
                {
                    "ingredient_id": 1,
                    "ingredient_name": "Rice",
                    "ingredient_category": "Grains",
                    "canonical_unit_id": 1,
                    "canonical_unit_symbol": "g",
                    "measurement_type": "mass",
                    "usable_quantity": Decimal("1500.000000"),
                    "available_quantity": Decimal("1000.000000"),
                    "expiring_quantity": Decimal("500.000000"),
                    "expired_quantity": Decimal("0"),
                    "usable_lot_count": 2,
                    "expiring_lot_count": 1,
                    "expired_lot_count": 0,
                    "depleted_lot_count": 0,
                    "unknown_expiry_lot_count": 1,
                    "incompatible_lot_count": 0,
                    "earliest_usable_expiry": date(2026, 12, 3),
                }
            ]
        )
        totals = repo.aggregate_usable_inventory(
            conn_agg,
            user_id,
            location="Pantry' OR '1'='1",
            reference_date=REF_DATE,
            expiry_alert_days=3,
        )
        self.assertEqual(len(totals), 1)
        self.assertEqual(totals[0].usable_quantity, Decimal("1500.000000"))
        self.assertEqual(totals[0].earliest_usable_expiry, date(2026, 12, 3))

        sql_agg, params_agg = conn_agg.executed[0]
        self.assertIn("p.user_id = %s", sql_agg)
        self.assertIn("u.measurement_type = du.measurement_type", sql_agg)
        self.assertIn("GROUP BY", sql_agg)
        self.assertIn("MIN(CASE", sql_agg)
        self.assertNotIn("'1'='1'", sql_agg)
        self.assertIn(user_id.bytes, params_agg)
        self.assertIn(date(2026, 12, 4), params_agg)


class PantryAuthorizationAndValidationTests(unittest.TestCase):
    """End-to-end WBS-4.3 & WBS-4.4 controller/service authorization and validation tests."""

    def setUp(self):
        self.conn = DummyConnection()
        self.unit_repo = FakeUnitRepo()
        self.ingredient_repo = FakeIngredientRepo(self.unit_repo)
        self.pantry_repo = FakePantryRepo(self.ingredient_repo, self.unit_repo)

        self.catalog_service = CatalogService(
            unit_repo=self.unit_repo,
            ingredient_repo=self.ingredient_repo,
            connection_provider=lambda: self.conn,
        )
        self.pantry_service = PantryService(
            pantry_repo=self.pantry_repo,
            ingredient_repo=self.ingredient_repo,
            unit_repo=self.unit_repo,
            connection_provider=lambda: self.conn,
            date_provider=lambda: REF_DATE,
        )

        self.admin = AuthenticatedUser(
            user_id=new_uuid7(),
            full_name="Admin Can",
            normalized_email="admin@pantrypal.test",
            role="admin",
            is_active=True,
            token_version=0,
        )
        self.member_a = AuthenticatedUser(
            user_id=new_uuid7(),
            full_name="Member A",
            normalized_email="a@pantrypal.test",
            role="member",
            is_active=True,
            token_version=0,
        )
        self.member_b = AuthenticatedUser(
            user_id=new_uuid7(),
            full_name="Member B",
            normalized_email="b@pantrypal.test",
            role="member",
            is_active=True,
            token_version=0,
        )
        self.users = {
            self.admin.user_id: self.admin,
            self.member_a.user_id: self.member_a,
            self.member_b.user_id: self.member_b,
        }
        self.app = create_app(
            TestConfig,
            user_loader=lambda uid: self.users.get(uid),
            catalog_service=self.catalog_service,
            pantry_service=self.pantry_service,
        )

    def _client_for(self, user: AuthenticatedUser | None):
        client = self.app.test_client()
        if user is not None:
            with self.app.app_context():
                token = create_access_token(user.user_id, user.role, user.token_version)
            client.set_cookie(self.app.config["JWT_COOKIE_NAME"], token)
        return client

    def _csrf(self, client, path: str = "/pantry/new") -> str:
        resp = client.get(path)
        self.assertEqual(resp.status_code, 200)
        html = resp.get_data(as_text=True)
        marker = 'name="csrf_token" value="'
        start = html.index(marker) + len(marker)
        end = html.index('"', start)
        return html[start:end]

    def test_inventory_summary_honors_user_alert_window_and_filters(self):
        # Set Member A's custom alert window to 3 days, Member B's to 14 days
        self.pantry_repo.alert_days[self.member_a.user_id] = 3
        self.pantry_repo.alert_days[self.member_b.user_id] = 14

        # Seed Member A with Rice (g + kg), Milk (l + expired ml + depleted ml), Egg (no date)
        self.pantry_service.add_lot(
            self.member_a.user_id,
            PantryLotCommand(1, 1, Decimal("500"), Decimal("500"), "Pantry", date(2026, 12, 6)),  # 5d away -> available for 3d window
        )
        self.pantry_service.add_lot(
            self.member_a.user_id,
            PantryLotCommand(1, 2, Decimal("2"), Decimal("1.25"), "Pantry", date(2026, 12, 3)),  # 2d away -> expiring for 3d window
        )
        self.pantry_service.add_lot(
            self.member_a.user_id,
            PantryLotCommand(2, 4, Decimal("1000"), Decimal("400"), "Fridge", date(2026, 11, 25)),  # expired
        )
        self.pantry_service.add_lot(
            self.member_a.user_id,
            PantryLotCommand(2, 5, Decimal("1"), Decimal("0"), "Fridge", date(2026, 12, 2)),  # depleted
        )
        self.pantry_service.add_lot(
            self.member_a.user_id,
            PantryLotCommand(3, 9, Decimal("6"), Decimal("6"), "Fridge", None),  # unknown date -> available
        )

        # Member B has a separate Rice lot that must NEVER appear in Member A's totals
        self.pantry_service.add_lot(
            self.member_b.user_id,
            PantryLotCommand(1, 2, Decimal("10"), Decimal("10"), "Pantry", date(2026, 12, 10)),
        )

        client_a = self._client_for(self.member_a)
        resp_json = client_a.get("/pantry", headers={"Accept": "application/json"})
        self.assertEqual(resp_json.status_code, 200)
        data = resp_json.get_json()
        self.assertEqual(data["expiry_alert_days"], 3)
        self.assertEqual(
            data["status_counts"],
            {
                "available": 2,
                "expiring": 1,
                "expired": 1,
                "depleted": 1,
                "usable": 3,
                "total": 5,
            },
        )
        totals_by_name = {t["ingredient_name"]: t for t in data["ingredient_totals"]}
        self.assertEqual(totals_by_name["Rice"]["usable_quantity"], "1750")
        self.assertEqual(totals_by_name["Rice"]["available_quantity"], "500")
        self.assertEqual(totals_by_name["Rice"]["expiring_quantity"], "1250")
        self.assertEqual(totals_by_name["Rice"]["earliest_usable_expiry"], "2026-12-03")
        self.assertEqual(totals_by_name["Milk"]["usable_quantity"], "0")
        self.assertEqual(totals_by_name["Milk"]["expired_quantity"], "400")
        self.assertEqual(totals_by_name["Egg"]["usable_quantity"], "6")
        self.assertIsNone(totals_by_name["Egg"]["earliest_usable_expiry"])

        # /pantry/summary JSON endpoint respects location filter
        summary_resp = client_a.get(
            "/pantry/summary?location=Pantry", headers={"Accept": "application/json"}
        )
        self.assertEqual(summary_resp.status_code, 200)
        summary_data = summary_resp.get_json()
        self.assertEqual(len(summary_data["ingredient_totals"]), 1)
        self.assertEqual(summary_data["ingredient_totals"][0]["ingredient_name"], "Rice")
        self.assertEqual(summary_data["status_counts"]["total"], 2)

        # HTML view renders status overview cards and usable totals table
        html_resp = client_a.get("/pantry")
        self.assertEqual(html_resp.status_code, 200)
        html = html_resp.get_data(as_text=True)
        self.assertIn("Usable Inventory Totals", html)
        self.assertIn("1750 g", html)
        self.assertIn("Within 3d", html)

        # Member B with 14-day window sees their Dec 10 Rice lot as expiring
        client_b = self._client_for(self.member_b)
        b_data = client_b.get("/pantry/summary", headers={"Accept": "application/json"}).get_json()
        self.assertEqual(b_data["expiry_alert_days"], 14)
        self.assertEqual(b_data["status_counts"]["expiring"], 1)
        self.assertEqual(b_data["ingredient_totals"][0]["usable_quantity"], "10000")

    def test_admin_role_does_not_bypass_private_pantry_ownership(self):
        lot = self.pantry_service.add_lot(
            self.member_a.user_id,
            PantryLotCommand(1, 1, Decimal("500"), Decimal("0"), "Pantry", date(2026, 12, 10)),
        )

        # Admin attempting to view, edit, or delete Member A's lot gets 404
        admin_client = self._client_for(self.admin)
        csrf = self._csrf(admin_client)

        self.assertEqual(admin_client.get(f"/pantry/{lot.pantry_item_id}/edit").status_code, 404)
        self.assertEqual(
            admin_client.post(
                f"/pantry/{lot.pantry_item_id}/edit",
                data={
                    "csrf_token": csrf,
                    "ingredient_id": "1",
                    "unit_id": "1",
                    "initial_quantity": "999",
                    "remaining_quantity": "999",
                    "storage_location": "Hijacked",
                    "expiration_date": "2026-12-20",
                },
            ).status_code,
            404,
        )
        self.assertEqual(
            admin_client.post(
                f"/pantry/{lot.pantry_item_id}/delete",
                data={"csrf_token": csrf},
            ).status_code,
            404,
        )

        # Member A's lot remains completely intact
        untouched = self.pantry_service.get_lot(self.member_a.user_id, lot.pantry_item_id)
        self.assertEqual(untouched.storage_location, "Pantry")
        self.assertEqual(untouched.initial_quantity, Decimal("500"))

    def test_invalid_unit_negative_stock_and_date_validation_preserve_state(self):
        client = self._client_for(self.member_a)
        csrf = self._csrf(client)

        bad_payloads = [
            # Nonexistent ingredient
            {"ingredient_id": "999", "unit_id": "1", "initial_quantity": "10", "storage_location": "Pantry"},
            # Nonexistent unit
            {"ingredient_id": "1", "unit_id": "999", "initial_quantity": "10", "storage_location": "Pantry"},
            # Incompatible dimension (Rice mass + ml volume)
            {"ingredient_id": "1", "unit_id": "4", "initial_quantity": "500", "storage_location": "Pantry"},
            # Incompatible dimension (Milk volume + pc count)
            {"ingredient_id": "2", "unit_id": "9", "initial_quantity": "2", "storage_location": "Fridge"},
            # Negative stock
            {"ingredient_id": "1", "unit_id": "1", "initial_quantity": "500", "remaining_quantity": "-1", "storage_location": "Pantry"},
            # Zero initial quantity
            {"ingredient_id": "1", "unit_id": "1", "initial_quantity": "0", "remaining_quantity": "0", "storage_location": "Pantry"},
            # Remaining > initial
            {"ingredient_id": "1", "unit_id": "1", "initial_quantity": "100", "remaining_quantity": "100.000001", "storage_location": "Pantry"},
            # >6 decimal places
            {"ingredient_id": "1", "unit_id": "1", "initial_quantity": "1.1234567", "storage_location": "Pantry"},
            # Malformed calendar date
            {"ingredient_id": "1", "unit_id": "1", "initial_quantity": "100", "storage_location": "Pantry", "expiration_date": "2026-02-30"},
            # Blank location
            {"ingredient_id": "1", "unit_id": "1", "initial_quantity": "100", "storage_location": "   "},
        ]

        for payload in bad_payloads:
            with self.subTest(payload=payload):
                resp = client.post(
                    "/pantry/new",
                    data={"csrf_token": csrf, **payload},
                    headers={"Accept": "application/json"},
                )
                self.assertEqual(resp.status_code, 400)

        # No invalid lots were stored
        self.assertEqual(len(self.pantry_repo.lots), 0)

    def test_referenced_lot_capacity_and_immutable_fields(self):
        lot = self.pantry_service.add_lot(
            self.member_a.user_id,
            PantryLotCommand(1, 1, Decimal("1000"), Decimal("400"), "Pantry", date(2026, 12, 20)),
        )
        # Simulate 600 g deducted across consumption history
        self.pantry_repo.protection[lot.pantry_item_id] = LotProtectionState(
            consumption_ref_count=2,
            total_deducted=Decimal("600"),
            purchase_ref_count=0,
        )

        # Rejects changing unit even within same dimension once referenced
        with self.assertRaises(ConflictError):
            self.pantry_service.edit_lot(
                self.member_a.user_id,
                lot.pantry_item_id,
                PantryLotCommand(1, 2, Decimal("1"), Decimal("0.4"), "Pantry", date(2026, 12, 20)),
            )

        # Rejects reducing restoration capacity (initial - remaining = 500 < 600 deducted)
        with self.assertRaises(ConflictError):
            self.pantry_service.edit_lot(
                self.member_a.user_id,
                lot.pantry_item_id,
                PantryLotCommand(1, 1, Decimal("1000"), Decimal("500"), "Pantry", date(2026, 12, 20)),
            )

        # Allows valid edit preserving >= 600 deducted capacity (1100 - 450 = 650 >= 600)
        updated = self.pantry_service.edit_lot(
            self.member_a.user_id,
            lot.pantry_item_id,
            PantryLotCommand(1, 1, Decimal("1100"), Decimal("450"), "Upper Shelf", date(2026, 12, 22)),
        )
        self.assertEqual(updated.storage_location, "Upper Shelf")
        self.assertEqual(updated.remaining_quantity, Decimal("450"))


@unittest.skipUnless(
    os.getenv("RUN_MYSQL_TESTS") == "1",
    "set RUN_MYSQL_TESTS=1 to run live MySQL pantry aggregation checks",
)
class LiveMySQLPantryAggregationTests(unittest.TestCase):
    """Execute Q-01 aggregation and status counts against a migrated live MySQL 8 database."""

    def setUp(self):
        self.conn = connect_from_config(
            {
                "DB_HOST": Config.DB_HOST,
                "DB_PORT": Config.DB_PORT,
                "DB_NAME": Config.DB_NAME,
                "DB_USER": Config.DB_USER,
                "DB_PASSWORD": Config.DB_PASSWORD,
                "DB_CONNECT_TIMEOUT": Config.DB_CONNECT_TIMEOUT,
            }
        )
        self.repo = PantryRepository()
        self.user_a = new_uuid7()
        self.user_b = new_uuid7()
        email_a = f"wbs43-a-{self.user_a.hex[:8]}@example.test"
        email_b = f"wbs43-b-{self.user_b.hex[:8]}@example.test"
        pw = hash_password("TestPass!2026")
        with self.conn.cursor() as cursor:
            for uid, name, email, alert_days in [
                (self.user_a, "Agg User A", email_a, 5),
                (self.user_b, "Agg User B", email_b, 7),
            ]:
                cursor.execute(
                    """
                    INSERT INTO Users (user_id, full_name, normalized_email, password_hash, role)
                    VALUES (%s, %s, %s, %s, 'member')
                    """,
                    (uuid_to_db(uid), name, email, pw),
                )
                cursor.execute(
                    """
                    INSERT INTO UserPreferences (user_id, expiry_alert_days, preferred_sort_order)
                    VALUES (%s, %s, 'expiry')
                    """,
                    (uuid_to_db(uid), alert_days),
                )

    def tearDown(self):
        self.conn.rollback()
        self.conn.close()

    def test_q01_sql_aggregation_and_status_counts_on_live_mysql(self):
        # Rice (id=1, default g=1): 500 g available + 1.5 kg expiring + 250 g expired + 0 g depleted
        self.repo.create_lot(
            self.conn, self.user_a,
            PantryLotCommand(1, 1, Decimal("500"), Decimal("500"), "Pantry", date(2027, 1, 1)),
            reference_date=REF_DATE, expiry_alert_days=5,
        )
        self.repo.create_lot(
            self.conn, self.user_a,
            PantryLotCommand(1, 2, Decimal("2"), Decimal("1.5"), "Pantry", date(2026, 12, 4)),
            reference_date=REF_DATE, expiry_alert_days=5,
        )
        self.repo.create_lot(
            self.conn, self.user_a,
            PantryLotCommand(1, 1, Decimal("250"), Decimal("250"), "Pantry", date(2026, 11, 20)),
            reference_date=REF_DATE, expiry_alert_days=5,
        )
        self.repo.create_lot(
            self.conn, self.user_a,
            PantryLotCommand(1, 1, Decimal("100"), Decimal("0"), "Pantry", date(2026, 12, 2)),
            reference_date=REF_DATE, expiry_alert_days=5,
        )
        # Other user's lot must be excluded
        self.repo.create_lot(
            self.conn, self.user_b,
            PantryLotCommand(1, 2, Decimal("5"), Decimal("5"), "Pantry", date(2026, 12, 2)),
            reference_date=REF_DATE, expiry_alert_days=7,
        )

        counts = self.repo.get_status_counts(
            self.conn, self.user_a, reference_date=REF_DATE, expiry_alert_days=5
        )
        self.assertEqual(counts, InventoryStatusCounts(available=1, expiring=1, expired=1, depleted=1))

        totals = self.repo.aggregate_usable_inventory(
            self.conn, self.user_a, reference_date=REF_DATE, expiry_alert_days=5
        )
        self.assertEqual(len(totals), 1)
        rice = totals[0]
        self.assertEqual(rice.usable_quantity, Decimal("2000.000000"))
        self.assertEqual(rice.available_quantity, Decimal("500.000000"))
        self.assertEqual(rice.expiring_quantity, Decimal("1500.000000"))
        self.assertEqual(rice.expired_quantity, Decimal("250.000000"))
        self.assertEqual(rice.earliest_usable_expiry, date(2026, 12, 4))


if __name__ == "__main__":
    unittest.main()
