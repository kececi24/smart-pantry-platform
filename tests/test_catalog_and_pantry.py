"""Unit, service, SQL-contract, and controller tests for Catalog & Pantry CRUD (WBS-4.1, WBS-4.2)."""

from __future__ import annotations

from dataclasses import replace
from datetime import date, datetime
from decimal import Decimal
import unittest
import uuid

from smart_pantry import create_app
from smart_pantry.config import TestConfig
from smart_pantry.core.errors import ConflictError, NotFoundError, ValidationError
from smart_pantry.core.identifiers import new_uuid7
from smart_pantry.core.security import AuthenticatedUser, create_access_token
from smart_pantry.models.pantry import (
    Ingredient,
    IngredientCommand,
    IngredientInventoryTotal,
    InventoryStatusCounts,
    PantryLot,
    PantryLotCommand,
    Unit,
    UnitCommand,
    aggregate_pantry_lots,
    are_units_compatible,
    classify_lot_status,
    convert_quantity,
    format_quantity,
)
from smart_pantry.repositories.catalog_repository import (
    INGREDIENT_SORT_CLAUSES,
    IngredientReferenceCounts,
    IngredientRepository,
    UnitReferenceCounts,
    UnitRepository,
)
from smart_pantry.repositories.pantry_repository import (
    LotProtectionState,
    PANTRY_SORT_CLAUSES,
    PantryRepository,
)
from smart_pantry.services.catalog_service import CatalogService
from smart_pantry.services.pantry_service import PantryService


# ---------------------------------------------------------------------------
# Lightweight in-memory fakes for fast deterministic service/controller tests
# ---------------------------------------------------------------------------


class DummyConnection:
    def __init__(self) -> None:
        self.commits = 0
        self.rollbacks = 0

    def commit(self) -> None:
        self.commits += 1

    def rollback(self) -> None:
        self.rollbacks += 1


class RecordingCursor:
    def __init__(self, executed: list[tuple[str, tuple]], rows=None, one=None, rowcount=1, lastrowid=1):
        self._executed = executed
        self._rows = rows if rows is not None else []
        self._one = one
        self.rowcount = rowcount
        self.lastrowid = lastrowid

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def execute(self, sql: str, params=()):
        self._executed.append((sql, tuple(params)))

    def fetchall(self):
        return list(self._rows)

    def fetchone(self):
        return self._one


class RecordingConnection:
    def __init__(self, *, one=None, rows=None, rowcount=1):
        self.executed: list[tuple[str, tuple]] = []
        self._one = one
        self._rows = rows or []
        self._rowcount = rowcount

    def cursor(self):
        return RecordingCursor(
            self.executed, rows=self._rows, one=self._one, rowcount=self._rowcount
        )


class FakeUnitRepo:
    def __init__(self) -> None:
        self.units: dict[int, Unit] = {
            1: Unit(1, "g", "gram", "mass", Decimal("1.000000")),
            2: Unit(2, "kg", "kilogram", "mass", Decimal("1000.000000")),
            4: Unit(4, "ml", "milliliter", "volume", Decimal("1.000000")),
            5: Unit(5, "l", "liter", "volume", Decimal("1000.000000")),
            9: Unit(9, "pc", "piece", "count", Decimal("1.000000")),
        }
        self.refs: dict[int, UnitReferenceCounts] = {1: UnitReferenceCounts(ingredients=1)}
        self._next_id = 11

    def list_all(self, _conn, *, measurement_type=None):
        items = list(self.units.values())
        if measurement_type:
            items = [u for u in items if u.measurement_type == measurement_type]
        return sorted(items, key=lambda u: (u.measurement_type, u.base_multiplier, u.unit_id))

    def get(self, _conn, unit_id: int):
        return self.units.get(unit_id)

    def count_references(self, _conn, unit_id: int):
        return self.refs.get(unit_id, UnitReferenceCounts())

    def create(self, _conn, command: UnitCommand):
        for existing in self.units.values():
            if existing.symbol.lower() == command.symbol.lower() or existing.full_name.lower() == command.full_name.lower():
                raise ConflictError(
                    "A unit with that symbol or full name already exists.",
                    field_errors={"symbol": "Unit symbol and full name must be unique."},
                )
        uid = self._next_id
        self._next_id += 1
        unit = Unit(uid, command.symbol, command.full_name, command.measurement_type, command.base_multiplier)
        self.units[uid] = unit
        return unit

    def update(self, _conn, unit_id: int, command: UnitCommand):
        if unit_id not in self.units:
            return None
        for uid, existing in self.units.items():
            if uid != unit_id and (
                existing.symbol.lower() == command.symbol.lower()
                or existing.full_name.lower() == command.full_name.lower()
            ):
                raise ConflictError("Duplicate unit.")
        unit = Unit(unit_id, command.symbol, command.full_name, command.measurement_type, command.base_multiplier)
        self.units[unit_id] = unit
        return unit

    def delete(self, _conn, unit_id: int):
        return self.units.pop(unit_id, None) is not None


class FakeIngredientRepo:
    def __init__(self, unit_repo: FakeUnitRepo) -> None:
        self.unit_repo = unit_repo
        self.ingredients: dict[int, Ingredient] = {}
        self.refs: dict[int, IngredientReferenceCounts] = {}
        self._next_id = 1
        self._seed(1, "Rice", "Grains", 1)
        self._seed(2, "Milk", "Dairy", 4)
        self._seed(3, "Egg", "Protein", 9)
        self._next_id = 4

    def _seed(self, iid: int, name: str, category: str, unit_id: int, created_by=None):
        u = self.unit_repo.units[unit_id]
        self.ingredients[iid] = Ingredient(
            ingredient_id=iid,
            name=name,
            category=category,
            default_unit_id=unit_id,
            created_by=created_by,
            default_unit_symbol=u.symbol,
            default_unit_name=u.full_name,
            measurement_type=u.measurement_type,
            base_multiplier=u.base_multiplier,
        )

    def search(self, _conn, *, query=None, category=None, measurement_type=None, sort="name_asc", page=1, per_page=25):
        items = list(self.ingredients.values())
        if query:
            q = query.lower()
            items = [i for i in items if q in i.name.lower() or q in i.category.lower()]
        if category:
            items = [i for i in items if i.category == category]
        if measurement_type:
            items = [i for i in items if i.measurement_type == measurement_type]
        if sort == "name_desc":
            items.sort(key=lambda i: i.name, reverse=True)
        elif sort == "category_asc":
            items.sort(key=lambda i: (i.category, i.name))
        elif sort == "category_desc":
            items.sort(key=lambda i: i.category, reverse=True)
        else:
            items.sort(key=lambda i: i.name)
        total = len(items)
        start = (page - 1) * per_page
        return items[start : start + per_page], total

    def list_categories(self, _conn):
        return sorted({i.category for i in self.ingredients.values()})

    def list_all_summary(self, _conn):
        return sorted(self.ingredients.values(), key=lambda i: i.name)

    def get(self, _conn, ingredient_id: int):
        return self.ingredients.get(ingredient_id)

    def count_references(self, _conn, ingredient_id: int):
        return self.refs.get(ingredient_id, IngredientReferenceCounts())

    def create(self, _conn, command: IngredientCommand, *, created_by=None):
        for existing in self.ingredients.values():
            if existing.name.lower() == command.name.lower():
                raise ConflictError(
                    "An ingredient with that canonical name already exists.",
                    field_errors={"name": "An ingredient with this name already exists."},
                )
        iid = self._next_id
        self._next_id += 1
        self._seed(iid, command.name, command.category, command.default_unit_id, created_by)
        return self.ingredients[iid]

    def update(self, _conn, ingredient_id: int, command: IngredientCommand):
        if ingredient_id not in self.ingredients:
            return None
        for iid, existing in self.ingredients.items():
            if iid != ingredient_id and existing.name.lower() == command.name.lower():
                raise ConflictError("Duplicate ingredient name.")
        old = self.ingredients[ingredient_id]
        self._seed(ingredient_id, command.name, command.category, command.default_unit_id, old.created_by)
        return self.ingredients[ingredient_id]

    def delete(self, _conn, ingredient_id: int):
        return self.ingredients.pop(ingredient_id, None) is not None


class FakePantryRepo:
    def __init__(self, ingredient_repo: FakeIngredientRepo, unit_repo: FakeUnitRepo) -> None:
        self.ingredient_repo = ingredient_repo
        self.unit_repo = unit_repo
        self.lots: dict[int, PantryLot] = {}
        self.protection: dict[int, LotProtectionState] = {}
        self.alert_days: dict[uuid.UUID, int] = {}
        self._next_id = 1

    def get_user_expiry_alert_days(self, _conn, user_id: uuid.UUID) -> int:
        return self.alert_days.get(user_id, 7)

    def list_locations_for_user(self, _conn, user_id: uuid.UUID) -> list[str]:
        return sorted({l.storage_location for l in self.lots.values() if l.user_id == user_id})

    def _hydrate(self, lot: PantryLot, *, reference_date=None, expiry_alert_days=7) -> PantryLot:
        prot = self.protection.get(lot.pantry_item_id, LotProtectionState())
        return replace(
            lot,
            status=classify_lot_status(
                lot.remaining_quantity,
                lot.expiration_date,
                reference_date=reference_date,
                expiry_alert_days=expiry_alert_days,
            ),
            consumption_ref_count=prot.consumption_ref_count,
            purchase_ref_count=prot.purchase_ref_count,
        )

    def list_for_user(
        self,
        _conn,
        user_id: uuid.UUID,
        *,
        ingredient_id=None,
        query=None,
        location=None,
        status=None,
        sort="expiry_asc",
        reference_date=None,
        expiry_alert_days=7,
        page=1,
        per_page=25,
    ):
        items = [
            self._hydrate(lot, reference_date=reference_date, expiry_alert_days=expiry_alert_days)
            for lot in self.lots.values()
            if lot.user_id == user_id
        ]
        if ingredient_id is not None:
            items = [l for l in items if l.ingredient_id == ingredient_id]
        if query:
            q = query.lower()
            items = [l for l in items if q in l.ingredient_name.lower() or q in l.storage_location.lower()]
        if location:
            items = [l for l in items if l.storage_location == location]
        if status:
            items = [l for l in items if l.status == status]
        items.sort(key=lambda l: (l.expiration_date is None, l.expiration_date or date.max, l.pantry_item_id))
        total = len(items)
        start = (page - 1) * per_page
        return items[start : start + per_page], total

    def _filtered_owned(
        self,
        user_id: uuid.UUID,
        *,
        ingredient_id=None,
        query=None,
        location=None,
        status=None,
        reference_date=None,
        expiry_alert_days=7,
    ) -> list[PantryLot]:
        items = [
            self._hydrate(lot, reference_date=reference_date, expiry_alert_days=expiry_alert_days)
            for lot in self.lots.values()
            if lot.user_id == user_id
        ]
        if ingredient_id is not None:
            items = [l for l in items if l.ingredient_id == ingredient_id]
        if query:
            q = query.lower()
            items = [l for l in items if q in l.ingredient_name.lower() or q in l.storage_location.lower()]
        if location:
            items = [l for l in items if l.storage_location == location]
        if status:
            items = [l for l in items if l.status == status]
        return items

    def get_status_counts(
        self,
        _conn,
        user_id: uuid.UUID,
        *,
        ingredient_id=None,
        query=None,
        location=None,
        reference_date=None,
        expiry_alert_days=7,
    ) -> InventoryStatusCounts:
        items = self._filtered_owned(
            user_id,
            ingredient_id=ingredient_id,
            query=query,
            location=location,
            status=None,
            reference_date=reference_date,
            expiry_alert_days=expiry_alert_days,
        )
        counts, _ = aggregate_pantry_lots(
            items,
            self.unit_repo.units,
            reference_date=reference_date,
            expiry_alert_days=expiry_alert_days,
        )
        return counts

    def aggregate_usable_inventory(
        self,
        _conn,
        user_id: uuid.UUID,
        *,
        ingredient_id=None,
        query=None,
        location=None,
        status=None,
        reference_date=None,
        expiry_alert_days=7,
    ) -> list[IngredientInventoryTotal]:
        items = self._filtered_owned(
            user_id,
            ingredient_id=ingredient_id,
            query=query,
            location=location,
            status=status,
            reference_date=reference_date,
            expiry_alert_days=expiry_alert_days,
        )
        _, totals = aggregate_pantry_lots(
            items,
            self.unit_repo.units,
            reference_date=reference_date,
            expiry_alert_days=expiry_alert_days,
        )
        return totals

    def get_owned(self, _conn, user_id: uuid.UUID, pantry_item_id: int, *, reference_date=None, expiry_alert_days=7):
        lot = self.lots.get(pantry_item_id)
        if lot is None or lot.user_id != user_id:
            return None
        return self._hydrate(lot, reference_date=reference_date, expiry_alert_days=expiry_alert_days)

    def get_lot_protection_state(self, _conn, user_id: uuid.UUID, pantry_item_id: int):
        lot = self.lots.get(pantry_item_id)
        if lot is None or lot.user_id != user_id:
            return LotProtectionState()
        return self.protection.get(pantry_item_id, LotProtectionState())

    def create_lot(self, _conn, user_id: uuid.UUID, command: PantryLotCommand, *, reference_date=None, expiry_alert_days=7):
        lot_id = self._next_id
        self._next_id += 1
        ing = self.ingredient_repo.ingredients[command.ingredient_id]
        unit = self.unit_repo.units[command.unit_id]
        now = datetime(2026, 12, 1, 10, 0)
        lot = PantryLot(
            pantry_item_id=lot_id,
            user_id=user_id,
            ingredient_id=command.ingredient_id,
            unit_id=command.unit_id,
            initial_quantity=command.initial_quantity,
            remaining_quantity=command.remaining_quantity,
            storage_location=command.storage_location,
            expiration_date=command.expiration_date,
            created_at=now,
            updated_at=now,
            ingredient_name=ing.name,
            ingredient_category=ing.category,
            unit_symbol=unit.symbol,
            unit_full_name=unit.full_name,
            measurement_type=unit.measurement_type,
            base_multiplier=unit.base_multiplier,
            default_unit_id=ing.default_unit_id,
            default_unit_symbol=ing.default_unit_symbol,
        )
        self.lots[lot_id] = lot
        return self._hydrate(lot, reference_date=reference_date, expiry_alert_days=expiry_alert_days)

    def update_owned(self, _conn, user_id: uuid.UUID, pantry_item_id: int, command: PantryLotCommand, *, reference_date=None, expiry_alert_days=7):
        existing = self.lots.get(pantry_item_id)
        if existing is None or existing.user_id != user_id:
            return None
        ing = self.ingredient_repo.ingredients[command.ingredient_id]
        unit = self.unit_repo.units[command.unit_id]
        updated = replace(
            existing,
            ingredient_id=command.ingredient_id,
            unit_id=command.unit_id,
            initial_quantity=command.initial_quantity,
            remaining_quantity=command.remaining_quantity,
            storage_location=command.storage_location,
            expiration_date=command.expiration_date,
            ingredient_name=ing.name,
            ingredient_category=ing.category,
            unit_symbol=unit.symbol,
            unit_full_name=unit.full_name,
            measurement_type=unit.measurement_type,
            base_multiplier=unit.base_multiplier,
        )
        self.lots[pantry_item_id] = updated
        return self._hydrate(updated, reference_date=reference_date, expiry_alert_days=expiry_alert_days)

    def delete_owned(self, _conn, user_id: uuid.UUID, pantry_item_id: int) -> bool:
        existing = self.lots.get(pantry_item_id)
        if existing is None or existing.user_id != user_id or existing.remaining_quantity != Decimal("0"):
            return False
        del self.lots[pantry_item_id]
        return True


# ---------------------------------------------------------------------------
# 1. Domain & Unit Conversion Tests (WBS-2.2, NFR-03)
# ---------------------------------------------------------------------------


class DomainAndUnitConversionTests(unittest.TestCase):
    def setUp(self):
        self.gram = Unit(1, "g", "gram", "mass", Decimal("1.000000"))
        self.kg = Unit(2, "kg", "kilogram", "mass", Decimal("1000.000000"))
        self.ml = Unit(4, "ml", "milliliter", "volume", Decimal("1.000000"))
        self.cup = Unit(8, "cup", "metric cup", "volume", Decimal("250.000000"))
        self.pc = Unit(9, "pc", "piece", "count", Decimal("1.000000"))
        self.dozen = Unit(10, "dozen", "dozen", "count", Decimal("12.000000"))

    def test_compatible_decimal_conversions(self):
        self.assertTrue(are_units_compatible(self.gram, self.kg))
        self.assertFalse(are_units_compatible(self.gram, self.ml))
        self.assertEqual(convert_quantity(Decimal("1.5"), self.kg, self.gram), Decimal("1500.000000"))
        self.assertEqual(convert_quantity(Decimal("500"), self.ml, self.cup), Decimal("2.000000"))
        self.assertEqual(convert_quantity(Decimal("0.5"), self.dozen, self.pc), Decimal("6.000000"))
        self.assertEqual(format_quantity(Decimal("1500.000000")), "1500")
        self.assertEqual(format_quantity(Decimal("1.250000")), "1.25")

    def test_incompatible_dimension_conversion_raises_validation_error(self):
        with self.assertRaises(ValidationError):
            convert_quantity(Decimal("250"), self.gram, self.ml)
        with self.assertRaises(ValidationError):
            convert_quantity(Decimal("2"), self.pc, self.gram)

    def test_lot_status_classification_boundaries(self):
        today = date(2026, 12, 1)
        self.assertEqual(classify_lot_status(Decimal("0"), date(2026, 11, 1), reference_date=today), "depleted")
        self.assertEqual(classify_lot_status(Decimal("1"), date(2026, 11, 30), reference_date=today), "expired")
        self.assertEqual(classify_lot_status(Decimal("1"), date(2026, 12, 1), reference_date=today, expiry_alert_days=7), "expiring")
        self.assertEqual(classify_lot_status(Decimal("1"), date(2026, 12, 8), reference_date=today, expiry_alert_days=7), "expiring")
        self.assertEqual(classify_lot_status(Decimal("1"), date(2026, 12, 9), reference_date=today, expiry_alert_days=7), "available")
        # Unknown expiry date is available and never expiring
        self.assertEqual(classify_lot_status(Decimal("1"), None, reference_date=today, expiry_alert_days=7), "available")

    def test_pantry_lot_command_validation_rejects_bad_inputs(self):
        invalid_cases = [
            {"ingredient_id": "1", "unit_id": "1", "initial_quantity": "0", "storage_location": "Pantry"},
            {"ingredient_id": "1", "unit_id": "1", "initial_quantity": "-5", "storage_location": "Pantry"},
            {"ingredient_id": "1", "unit_id": "1", "initial_quantity": "10", "remaining_quantity": "-1", "storage_location": "Pantry"},
            {"ingredient_id": "1", "unit_id": "1", "initial_quantity": "10", "remaining_quantity": "11", "storage_location": "Pantry"},
            {"ingredient_id": "1", "unit_id": "1", "initial_quantity": "10", "storage_location": "   "},
            {"ingredient_id": "1", "unit_id": "1", "initial_quantity": "10", "storage_location": "Fridge", "expiration_date": "2026-02-30"},
            {"ingredient_id": "1", "unit_id": "1", "initial_quantity": "10", "storage_location": "Fridge", "expiration_date": "not-a-date"},
        ]
        for payload in invalid_cases:
            with self.subTest(payload=payload):
                with self.assertRaises(ValidationError):
                    PantryLotCommand.from_mapping(payload)


# ---------------------------------------------------------------------------
# 2. Raw SQL Parameterization & Owner-Scoping Contract Tests (NFR-02, NFR-03)
# ---------------------------------------------------------------------------


class SqlContractTests(unittest.TestCase):
    def test_pantry_repository_always_scopes_queries_by_user_id_and_allowlists_sort(self):
        conn = RecordingConnection(one={"total": 0})
        repo = PantryRepository()
        user_id = new_uuid7()

        repo.list_for_user(
            conn,
            user_id,
            query="Milk'; DROP TABLE PantryItems; --",
            sort="expiration_date; DROP TABLE Users; --",
            reference_date=date(2026, 12, 1),
        )
        self.assertEqual(len(conn.executed), 2)
        for sql, params in conn.executed:
            self.assertIn("p.user_id = %s", sql)
            self.assertNotIn("DROP TABLE", sql)
            self.assertIn(user_id.bytes, params)
        self.assertIn(PANTRY_SORT_CLAUSES["expiry_asc"], conn.executed[1][0])

        conn_del = RecordingConnection(rowcount=1)
        repo.delete_owned(conn_del, user_id, 42)
        del_sql, del_params = conn_del.executed[0]
        self.assertIn("WHERE pantry_item_id = %s", del_sql)
        self.assertIn("AND user_id = %s", del_sql)
        self.assertIn("AND remaining_quantity = 0", del_sql)
        self.assertEqual(del_params, (42, user_id.bytes))

    def test_ingredient_repository_parameterizes_search_and_allowlists_sort(self):
        conn = RecordingConnection(one={"total": 0})
        repo = IngredientRepository()
        repo.search(
            conn,
            query="1' OR '1'='1",
            sort="1; DELETE FROM Ingredients",
        )
        for sql, _params in conn.executed:
            self.assertNotIn("DELETE FROM", sql)
            self.assertNotIn("'1'='1'", sql)
        self.assertIn(INGREDIENT_SORT_CLAUSES["name_asc"], conn.executed[1][0])


# ---------------------------------------------------------------------------
# 3. Controller, Security, Owner-Scoping & Workflow Tests (WBS-4.1, WBS-4.2)
# ---------------------------------------------------------------------------


class CatalogAndPantryWebTests(unittest.TestCase):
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
            date_provider=lambda: date(2026, 12, 1),
        )

        self.admin = AuthenticatedUser(
            user_id=new_uuid7(),
            full_name="Admin Derya",
            normalized_email="admin@pantrypal.test",
            role="admin",
            is_active=True,
            token_version=0,
        )
        self.member_a = AuthenticatedUser(
            user_id=new_uuid7(),
            full_name="Elif Kaya",
            normalized_email="elif@pantrypal.test",
            role="member",
            is_active=True,
            token_version=0,
        )
        self.member_b = AuthenticatedUser(
            user_id=new_uuid7(),
            full_name="Mert Demir",
            normalized_email="mert@pantrypal.test",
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

    def _get_csrf(self, client, path: str) -> str:
        resp = client.get(path)
        self.assertEqual(resp.status_code, 200)
        html = resp.get_data(as_text=True)
        marker = 'name="csrf_token" value="'
        start = html.index(marker) + len(marker)
        end = html.index('"', start)
        return html[start:end]

    # --- Catalog tests (FR-04, US-09, US-10) ---

    def test_guest_can_browse_and_search_catalog_without_auth(self):
        client = self._client_for(None)
        resp = client.get("/ingredients?q=Milk")
        self.assertEqual(resp.status_code, 200)
        body = resp.get_data(as_text=True)
        self.assertIn("Milk", body)
        self.assertNotIn("Rice", body)

        empty_resp = client.get("/ingredients?q=NonexistentFood")
        self.assertEqual(empty_resp.status_code, 200)
        self.assertIn("No matching ingredients found", empty_resp.get_data(as_text=True))

        units_resp = client.get("/ingredients/units", headers={"Accept": "application/json"})
        self.assertEqual(units_resp.status_code, 200)
        self.assertEqual(len(units_resp.get_json()["units"]), 5)

    def test_member_and_guest_cannot_mutate_catalog(self):
        guest = self._client_for(None)
        self.assertEqual(guest.get("/ingredients/new").status_code, 401)

        member = self._client_for(self.member_a)
        self.assertEqual(member.get("/ingredients/new").status_code, 403)
        self.assertEqual(
            member.post(
                "/ingredients/new",
                data={"name": "Oats", "category": "Grains", "default_unit_id": "1"},
            ).status_code,
            403,
        )
        self.assertEqual(member.post("/ingredients/1/delete").status_code, 403)

    def test_member_can_add_custom_ingredient_with_csrf_and_safe_redirect(self):
        guest = self._client_for(None)
        self.assertEqual(guest.get("/ingredients/custom").status_code, 401)

        member = self._client_for(self.member_a)
        catalog_html = member.get("/ingredients").get_data(as_text=True)
        self.assertIn("Add custom ingredient", catalog_html)
        self.assertIn("/ingredients/custom", catalog_html)

        pantry_new_html = member.get("/pantry/new").get_data(as_text=True)
        self.assertIn("/ingredients/custom?next=/pantry/new", pantry_new_html)

        form_resp = member.get("/ingredients/custom?name=Sumac&next=/pantry/new")
        self.assertEqual(form_resp.status_code, 200)
        form_html = form_resp.get_data(as_text=True)
        self.assertIn('value="Sumac"', form_html)
        self.assertIn('name="next" value="/pantry/new"', form_html)
        csrf = self._get_csrf(member, "/ingredients/custom")

        # Missing CSRF rejected
        self.assertEqual(
            member.post(
                "/ingredients/custom",
                data={"name": "Sumac", "category": "Spices", "default_unit_id": "1"},
            ).status_code,
            403,
        )

        # Valid custom creation redirects back to /pantry/new?ingredient_id=<id>
        create_resp = member.post(
            "/ingredients/custom",
            data={
                "csrf_token": csrf,
                "name": "Sumac",
                "category": "Spices",
                "default_unit_id": "1",
                "next": "/pantry/new",
            },
        )
        self.assertEqual(create_resp.status_code, 302)
        created_id = max(self.ingredient_repo.ingredients)
        created = self.ingredient_repo.ingredients[created_id]
        self.assertEqual(created.name, "Sumac")
        self.assertEqual(created.created_by, self.member_a.user_id)
        self.assertFalse(created.is_verified)
        self.assertTrue(
            create_resp.headers["Location"].endswith(f"/pantry/new?ingredient_id={created_id}")
        )

        # Detail page shows "Added by you" badge for creator
        detail_html = member.get(f"/ingredients/{created_id}").get_data(as_text=True)
        self.assertIn("Added by you", detail_html)

        # Duplicate name rejected with 409
        dup_resp = member.post(
            "/ingredients/custom",
            data={
                "csrf_token": csrf,
                "name": "sumac",
                "category": "Spices",
                "default_unit_id": "1",
            },
        )
        self.assertEqual(dup_resp.status_code, 409)

        # External redirect target is ignored
        safe_resp = member.post(
            "/ingredients/custom",
            data={
                "csrf_token": csrf,
                "name": "Cardamom",
                "category": "Spices",
                "default_unit_id": "1",
                "next": "https://evil.example/phish",
            },
        )
        self.assertEqual(safe_resp.status_code, 302)
        cardamom_id = max(self.ingredient_repo.ingredients)
        self.assertTrue(
            safe_resp.headers["Location"].endswith(f"/ingredients/{cardamom_id}")
        )

        # JSON creation works with X-CSRF-Token
        json_resp = member.post(
            "/ingredients/custom",
            json={"name": "Zaatar", "category": "Spices", "default_unit_id": 1},
            headers={"Accept": "application/json", "X-CSRF-Token": csrf},
        )
        self.assertEqual(json_resp.status_code, 201)
        self.assertEqual(json_resp.get_json()["ingredient"]["name"], "Zaatar")
        self.assertFalse(json_resp.get_json()["ingredient"]["is_verified"])

    def test_admin_can_crud_unreferenced_ingredient_and_referenced_delete_is_blocked(self):
        admin = self._client_for(self.admin)
        csrf = self._get_csrf(admin, "/ingredients/new")

        # Missing CSRF rejected
        bad_csrf = admin.post(
            "/ingredients/new",
            data={"name": "Quinoa", "category": "Grains", "default_unit_id": "1"},
        )
        self.assertEqual(bad_csrf.status_code, 403)

        # Valid create
        create_resp = admin.post(
            "/ingredients/new",
            data={
                "csrf_token": csrf,
                "name": "Quinoa",
                "category": "Grains",
                "default_unit_id": "1",
            },
        )
        self.assertEqual(create_resp.status_code, 302)
        created_id = max(self.ingredient_repo.ingredients)
        self.assertEqual(self.ingredient_repo.ingredients[created_id].name, "Quinoa")

        # Duplicate name rejected with 409
        dup_resp = admin.post(
            "/ingredients/new",
            data={
                "csrf_token": csrf,
                "name": "quinoa",
                "category": "Grains",
                "default_unit_id": "1",
            },
        )
        self.assertEqual(dup_resp.status_code, 409)

        # Mark ingredient referenced -> delete must be blocked (409 in JSON)
        self.ingredient_repo.refs[created_id] = IngredientReferenceCounts(pantry_items=1)
        blocked_del = admin.post(
            f"/ingredients/{created_id}/delete",
            json={"csrf_token": csrf},
            headers={"Accept": "application/json", "X-CSRF-Token": csrf},
        )
        self.assertEqual(blocked_del.status_code, 409)
        self.assertIn(created_id, self.ingredient_repo.ingredients)

        # Changing referenced ingredient default unit across dimensions is blocked
        blocked_dim = admin.post(
            f"/ingredients/{created_id}/edit",
            json={"name": "Quinoa", "category": "Grains", "default_unit_id": "4"},
            headers={"Accept": "application/json", "X-CSRF-Token": csrf},
        )
        self.assertEqual(blocked_dim.status_code, 409)

        # Unreferenced ingredient deletes cleanly
        self.ingredient_repo.refs[created_id] = IngredientReferenceCounts()
        ok_del = admin.post(
            f"/ingredients/{created_id}/delete",
            data={"csrf_token": csrf},
        )
        self.assertEqual(ok_del.status_code, 302)
        self.assertNotIn(created_id, self.ingredient_repo.ingredients)

    def test_referenced_unit_cannot_change_dimension_or_delete(self):
        with self.assertRaises(ConflictError):
            self.catalog_service.delete_unit(1)
        with self.assertRaises(ConflictError):
            self.catalog_service.update_unit(
                1, UnitCommand("g", "gram", "volume", Decimal("1.000000"))
            )
        # Unreferenced unit can be created and deleted
        created = self.catalog_service.create_unit(
            UnitCommand("oz", "ounce", "mass", Decimal("28.349500"))
        )
        self.catalog_service.delete_unit(created.unit_id)

    # --- Pantry CRUD tests (FR-05, US-11, US-12, US-14, US-15, NFR-02, NFR-03) ---

    def test_guest_cannot_access_pantry_routes(self):
        guest = self._client_for(None)
        self.assertEqual(guest.get("/pantry").status_code, 401)
        self.assertEqual(guest.get("/pantry/new").status_code, 401)

    def test_member_pantry_crud_validation_and_owner_isolation(self):
        client_a = self._client_for(self.member_a)
        csrf_a = self._get_csrf(client_a, "/pantry/new")

        # Incompatible unit (ml for mass ingredient Rice) rejected with 400
        bad_unit = client_a.post(
            "/pantry/new",
            data={
                "csrf_token": csrf_a,
                "ingredient_id": "1",
                "unit_id": "4",
                "initial_quantity": "500",
                "storage_location": "Pantry",
            },
        )
        self.assertEqual(bad_unit.status_code, 400)
        self.assertIn("compatible", bad_unit.get_data(as_text=True))

        # Valid create (remaining defaults to initial; expiry optional)
        ok_create = client_a.post(
            "/pantry/new",
            data={
                "csrf_token": csrf_a,
                "ingredient_id": "1",
                "unit_id": "2",  # kg is compatible with Rice (g)
                "initial_quantity": "1.5",
                "storage_location": "Dry Shelf",
                "expiration_date": "2026-12-05",
            },
        )
        self.assertEqual(ok_create.status_code, 302)
        lot_id = next(iter(self.pantry_repo.lots))
        self.assertEqual(self.pantry_repo.lots[lot_id].remaining_quantity, Decimal("1.500000"))

        # Member A sees lot labeled Expiring soon (within 7-day window from 2026-12-01)
        list_a = client_a.get("/pantry?status=expiring")
        self.assertEqual(list_a.status_code, 200)
        self.assertIn("Rice", list_a.get_data(as_text=True))
        self.assertIn("Expiring soon", list_a.get_data(as_text=True))

        # Member B AND Admin cannot see, edit, or delete Member A's lot (NFR-02!)
        for other_user in (self.member_b, self.admin):
            other_client = self._client_for(other_user)
            other_csrf = self._get_csrf(other_client, "/pantry/new")
            self.assertNotIn("Dry Shelf", other_client.get("/pantry").get_data(as_text=True))
            self.assertEqual(other_client.get(f"/pantry/{lot_id}/edit").status_code, 404)
            self.assertEqual(
                other_client.post(
                    f"/pantry/{lot_id}/edit",
                    data={
                        "csrf_token": other_csrf,
                        "ingredient_id": "1",
                        "unit_id": "2",
                        "initial_quantity": "1.5",
                        "remaining_quantity": "0",
                        "storage_location": "Stolen",
                    },
                ).status_code,
                404,
            )
            self.assertEqual(
                other_client.post(
                    f"/pantry/{lot_id}/delete",
                    data={"csrf_token": other_csrf},
                ).status_code,
                404,
            )
        # Lot remains completely unchanged
        self.assertEqual(self.pantry_repo.lots[lot_id].storage_location, "Dry Shelf")

    def test_pantry_lot_protection_and_deletion_rules(self):
        lot = self.pantry_service.add_lot(
            self.member_a.user_id,
            PantryLotCommand(
                ingredient_id=1,
                unit_id=1,
                initial_quantity=Decimal("500.000000"),
                remaining_quantity=Decimal("300.000000"),
                storage_location="Pantry",
                expiration_date=None,
            ),
        )

        # Cannot delete non-empty lot
        with self.assertRaises(ConflictError):
            self.pantry_service.delete_lot(self.member_a.user_id, lot.pantry_item_id)

        # Simulate consumption deduction of 200g
        self.pantry_repo.protection[lot.pantry_item_id] = LotProtectionState(
            consumption_ref_count=1,
            total_deducted=Decimal("200.000000"),
        )
        # Cannot change ingredient or unit on referenced lot
        with self.assertRaises(ConflictError):
            self.pantry_service.edit_lot(
                self.member_a.user_id,
                lot.pantry_item_id,
                PantryLotCommand(1, 2, Decimal("500"), Decimal("300"), "Pantry", None),
            )
        # Cannot adjust quantities so restoration capacity (initial - remaining) < 200g
        with self.assertRaises(ConflictError):
            self.pantry_service.edit_lot(
                self.member_a.user_id,
                lot.pantry_item_id,
                PantryLotCommand(1, 1, Decimal("400"), Decimal("300"), "Pantry", None),
            )
        # Valid edit keeping capacity >= 200g works
        updated = self.pantry_service.edit_lot(
            self.member_a.user_id,
            lot.pantry_item_id,
            PantryLotCommand(1, 1, Decimal("500"), Decimal("0"), "Freezer", None),
        )
        self.assertEqual(updated.storage_location, "Freezer")
        self.assertEqual(updated.status, "depleted")

        # Even when depleted, consumption-referenced lot cannot be deleted
        with self.assertRaises(ConflictError):
            self.pantry_service.delete_lot(self.member_a.user_id, lot.pantry_item_id)

        # Purchase-linked empty lot cannot be deleted either
        self.pantry_repo.protection[lot.pantry_item_id] = LotProtectionState(purchase_ref_count=1)
        with self.assertRaises(ConflictError):
            self.pantry_service.delete_lot(self.member_a.user_id, lot.pantry_item_id)

        # Unreferenced depleted lot deletes cleanly
        self.pantry_repo.protection[lot.pantry_item_id] = LotProtectionState()
        self.pantry_service.delete_lot(self.member_a.user_id, lot.pantry_item_id)
        with self.assertRaises(NotFoundError):
            self.pantry_service.get_lot(self.member_a.user_id, lot.pantry_item_id)


if __name__ == "__main__":
    unittest.main()
