"""Cross-module security negative-test suite (WBS-8.2; NFR-01, NFR-02, NFR-03, US-38).

Verifies that every protected endpoint group currently wired in the application
rejects:
  1. Missing authentication tokens
  2. Expired, tampered, and invalid-signature JWTs
  3. Revoked token versions (post-logout / password change / role change)
  4. Disabled accounts (is_active=False)
  5. Wrong roles (Member attempting Admin endpoints)
  6. Cross-owner access (Member or Admin guessing another Member's private lot ID)
  7. Missing or invalid CSRF tokens on every state-changing POST route
  8. SQL injection payloads and non-allowlisted sort parameters
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
import unittest
import uuid

from smart_pantry import create_app
from smart_pantry.config import TestConfig
from smart_pantry.core.identifiers import new_uuid7
from smart_pantry.core.security import AuthenticatedUser, create_access_token
from smart_pantry.models.pantry import PantryLotCommand
from smart_pantry.repositories.catalog_repository import (
    INGREDIENT_SORT_CLAUSES,
    IngredientRepository,
)
from smart_pantry.repositories.pantry_repository import (
    PANTRY_SORT_CLAUSES,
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


class SecurityNegativeSuiteTests(unittest.TestCase):
    """Negative security matrix across auth, admin, catalog, and pantry routes."""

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

        self.member_a = AuthenticatedUser(
            user_id=new_uuid7(),
            full_name="Alice Member",
            normalized_email="alice@example.test",
            role="member",
            is_active=True,
            token_version=2,
        )
        self.member_b = AuthenticatedUser(
            user_id=new_uuid7(),
            full_name="Bob Member",
            normalized_email="bob@example.test",
            role="member",
            is_active=True,
            token_version=0,
        )
        self.admin = AuthenticatedUser(
            user_id=new_uuid7(),
            full_name="Cara Admin",
            normalized_email="admin@example.test",
            role="admin",
            is_active=True,
            token_version=1,
        )
        self.disabled_member = AuthenticatedUser(
            user_id=new_uuid7(),
            full_name="Disabled User",
            normalized_email="disabled@example.test",
            role="member",
            is_active=False,
            token_version=0,
        )
        self.users = {
            u.user_id: u
            for u in (self.member_a, self.member_b, self.admin, self.disabled_member)
        }
        self.app = create_app(
            TestConfig,
            user_loader=lambda uid: self.users.get(uid),
            catalog_service=self.catalog_service,
            pantry_service=self.pantry_service,
        )

        # Seed one owned lot for Member A so cross-owner tests hit a real lot ID
        self.member_a_lot = self.pantry_service.add_lot(
            self.member_a.user_id,
            PantryLotCommand(1, 1, Decimal("500"), Decimal("0"), "Pantry", date(2026, 12, 10)),
        )

        self.protected_endpoints: list[tuple[str, str]] = [
            # Auth / account group
            ("GET", "/auth/account"),
            ("POST", "/auth/logout"),
            ("POST", "/auth/profile"),
            ("POST", "/auth/password"),
            ("POST", "/auth/preferences"),
            ("POST", "/auth/preferences/reset"),
            ("POST", "/auth/delete"),
            # Admin user-management group
            ("GET", "/admin/users"),
            ("POST", f"/admin/users/{self.member_b.user_id}/status"),
            # Admin catalog maintenance group
            ("GET", "/ingredients/new"),
            ("POST", "/ingredients/new"),
            ("GET", "/ingredients/1/edit"),
            ("POST", "/ingredients/1/edit"),
            ("POST", "/ingredients/1/delete"),
            ("GET", "/ingredients/units/new"),
            ("POST", "/ingredients/units/new"),
            ("GET", "/ingredients/units/1/edit"),
            ("POST", "/ingredients/units/1/edit"),
            ("POST", "/ingredients/units/1/delete"),
            # Pantry group
            ("GET", "/pantry"),
            ("GET", "/pantry/summary"),
            ("GET", "/pantry/new"),
            ("POST", "/pantry/new"),
            ("GET", f"/pantry/{self.member_a_lot.pantry_item_id}/edit"),
            ("POST", f"/pantry/{self.member_a_lot.pantry_item_id}/edit"),
            ("POST", f"/pantry/{self.member_a_lot.pantry_item_id}/delete"),
        ]

    def _client_with_token(self, token: str | None):
        client = self.app.test_client()
        if token is not None:
            client.set_cookie(self.app.config["JWT_COOKIE_NAME"], token)
        return client

    def _issue_token(
        self,
        user: AuthenticatedUser,
        *,
        expires_in: int = 1800,
        token_version: int | None = None,
        secret_key: str | None = None,
    ) -> str:
        with self.app.app_context():
            return create_access_token(
                user.user_id,
                user.role,
                user.token_version if token_version is None else token_version,
                expires_in=expires_in,
                secret_key=secret_key,
            )

    def test_missing_token_rejected_across_all_protected_groups(self):
        client = self._client_with_token(None)
        for method, path in self.protected_endpoints:
            with self.subTest(method=method, path=path):
                resp = client.open(path, method=method, headers={"Accept": "application/json"})
                self.assertEqual(resp.status_code, 401)

    def test_expired_token_rejected_across_all_protected_groups(self):
        expired_token = self._issue_token(self.admin, expires_in=-30)
        client = self._client_with_token(expired_token)
        for method, path in self.protected_endpoints:
            with self.subTest(method=method, path=path):
                resp = client.open(path, method=method, headers={"Accept": "application/json"})
                self.assertEqual(resp.status_code, 401)

    def test_invalid_signature_and_malformed_tokens_rejected(self):
        for bad_token in [
            "not.a.jwt",
            self._issue_token(self.admin, secret_key="wrong-secret-key-for-tampering-test"),
        ]:
            client = self._client_with_token(bad_token)
            for method, path in [
                ("GET", "/auth/account"),
                ("GET", "/admin/users"),
                ("GET", "/pantry"),
                ("POST", "/ingredients/new"),
            ]:
                with self.subTest(token=bad_token[:12], method=method, path=path):
                    resp = client.open(path, method=method, headers={"Accept": "application/json"})
                    self.assertEqual(resp.status_code, 401)

    def test_revoked_token_version_rejected_across_protected_groups(self):
        stale_token = self._issue_token(self.member_a, token_version=self.member_a.token_version - 1)
        client = self._client_with_token(stale_token)
        for method, path in [
            ("GET", "/auth/account"),
            ("GET", "/pantry"),
            ("GET", "/pantry/summary"),
            ("POST", "/pantry/new"),
            ("POST", "/auth/logout"),
        ]:
            with self.subTest(method=method, path=path):
                resp = client.open(path, method=method, headers={"Accept": "application/json"})
                self.assertEqual(resp.status_code, 401)

    def test_disabled_account_rejected_even_with_valid_token(self):
        disabled_token = self._issue_token(self.disabled_member)
        client = self._client_with_token(disabled_token)
        for method, path in [
            ("GET", "/auth/account"),
            ("GET", "/pantry"),
            ("GET", "/pantry/summary"),
            ("POST", "/pantry/new"),
            ("POST", "/auth/profile"),
        ]:
            with self.subTest(method=method, path=path):
                resp = client.open(path, method=method, headers={"Accept": "application/json"})
                self.assertEqual(resp.status_code, 401)

    def test_member_role_rejected_on_all_admin_endpoints_without_mutation(self):
        member_token = self._issue_token(self.member_a)
        client = self._client_with_token(member_token)
        initial_ing_count = len(self.ingredient_repo.ingredients)
        initial_unit_count = len(self.unit_repo.units)

        admin_routes = [
            ("GET", "/admin/users"),
            ("POST", f"/admin/users/{self.member_b.user_id}/status"),
            ("GET", "/ingredients/new"),
            ("POST", "/ingredients/new"),
            ("GET", "/ingredients/1/edit"),
            ("POST", "/ingredients/1/edit"),
            ("POST", "/ingredients/1/delete"),
            ("GET", "/ingredients/units/new"),
            ("POST", "/ingredients/units/new"),
            ("GET", "/ingredients/units/1/edit"),
            ("POST", "/ingredients/units/1/edit"),
            ("POST", "/ingredients/units/1/delete"),
        ]
        for method, path in admin_routes:
            with self.subTest(method=method, path=path):
                resp = client.open(path, method=method, headers={"Accept": "application/json"})
                self.assertEqual(resp.status_code, 403)

        self.assertEqual(len(self.ingredient_repo.ingredients), initial_ing_count)
        self.assertEqual(len(self.unit_repo.units), initial_unit_count)

    def test_missing_and_forged_csrf_rejected_on_all_state_changing_routes(self):
        member_client = self._client_with_token(self._issue_token(self.member_a))
        admin_client = self._client_with_token(self._issue_token(self.admin))

        member_posts = [
            "/auth/logout",
            "/auth/profile",
            "/auth/password",
            "/auth/preferences",
            "/auth/preferences/reset",
            "/auth/delete",
            "/pantry/new",
            f"/pantry/{self.member_a_lot.pantry_item_id}/edit",
            f"/pantry/{self.member_a_lot.pantry_item_id}/delete",
        ]
        for path in member_posts:
            for csrf_data in ({}, {"csrf_token": "forged-token-value"}):
                with self.subTest(actor="member", path=path, has_token=bool(csrf_data)):
                    resp = member_client.post(
                        path, data=csrf_data, headers={"Accept": "application/json"}
                    )
                    self.assertEqual(resp.status_code, 403)

        admin_posts = [
            f"/admin/users/{self.member_b.user_id}/status",
            "/ingredients/new",
            "/ingredients/1/edit",
            "/ingredients/1/delete",
            "/ingredients/units/new",
            "/ingredients/units/1/edit",
            "/ingredients/units/1/delete",
        ]
        for path in admin_posts:
            for csrf_data in ({}, {"csrf_token": "forged-token-value"}):
                with self.subTest(actor="admin", path=path, has_token=bool(csrf_data)):
                    resp = admin_client.post(
                        path, data=csrf_data, headers={"Accept": "application/json"}
                    )
                    self.assertEqual(resp.status_code, 403)

        # Member A's lot still exists untouched
        self.assertIn(self.member_a_lot.pantry_item_id, self.pantry_repo.lots)

    def test_cross_owner_pantry_access_rejected_for_other_member_and_admin(self):
        lot_id = self.member_a_lot.pantry_item_id
        for actor in (self.member_b, self.admin):
            client = self._client_with_token(self._issue_token(actor))
            # Obtain valid CSRF token for the actor
            form_html = client.get("/pantry/new").get_data(as_text=True)
            marker = 'name="csrf_token" value="'
            start = form_html.index(marker) + len(marker)
            csrf = form_html[start : form_html.index('"', start)]

            with self.subTest(actor=actor.role):
                self.assertEqual(client.get(f"/pantry/{lot_id}/edit").status_code, 404)
                self.assertEqual(
                    client.post(
                        f"/pantry/{lot_id}/edit",
                        data={
                            "csrf_token": csrf,
                            "ingredient_id": "1",
                            "unit_id": "1",
                            "initial_quantity": "10",
                            "remaining_quantity": "5",
                            "storage_location": "Stolen",
                        },
                    ).status_code,
                    404,
                )
                self.assertEqual(
                    client.post(
                        f"/pantry/{lot_id}/delete",
                        data={"csrf_token": csrf},
                    ).status_code,
                    404,
                )

        # Lot remains untouched
        lot = self.pantry_service.get_lot(self.member_a.user_id, lot_id)
        self.assertEqual(lot.storage_location, "Pantry")

    def test_sql_injection_and_non_allowlisted_sort_never_enter_sql(self):
        payloads = [
            "' OR '1'='1",
            "%; DROP TABLE PantryItems; --",
            "Rice' UNION SELECT password_hash FROM Users --",
        ]
        pantry_repo = PantryRepository()
        ing_repo = IngredientRepository()

        for payload in payloads:
            with self.subTest(payload=payload):
                conn_pantry = RecordingConnection(one={"total": 0})
                pantry_repo.list_for_user(
                    conn_pantry,
                    self.member_a.user_id,
                    query=payload,
                    location=payload,
                    sort=payload,
                    reference_date=REF_DATE,
                )
                for sql, params in conn_pantry.executed:
                    self.assertNotIn("DROP TABLE", sql)
                    self.assertNotIn("UNION SELECT", sql)
                    self.assertNotIn("'1'='1'", sql)
                    self.assertIn("p.user_id = %s", sql)
                    self.assertIn(self.member_a.user_id.bytes, params)
                self.assertIn(PANTRY_SORT_CLAUSES["expiry_asc"], conn_pantry.executed[1][0])

                conn_ing = RecordingConnection(one={"total": 0})
                ing_repo.search(conn_ing, query=payload, category=payload, sort=payload)
                for sql, _params in conn_ing.executed:
                    self.assertNotIn("DROP TABLE", sql)
                    self.assertNotIn("UNION SELECT", sql)
                    self.assertNotIn("'1'='1'", sql)
                self.assertIn(INGREDIENT_SORT_CLAUSES["name_asc"], conn_ing.executed[1][0])

        # Also verify HTTP catalog & pantry endpoints handle injection strings safely with no error leak
        guest = self._client_with_token(None)
        resp_cat = guest.get("/ingredients?q=' OR '1'='1&sort=1;DROP TABLE Ingredients")
        self.assertEqual(resp_cat.status_code, 200)
        self.assertNotIn("Traceback", resp_cat.get_data(as_text=True))

        member = self._client_with_token(self._issue_token(self.member_a))
        resp_pantry = member.get("/pantry?q=%; DROP TABLE PantryItems;--&sort=1;DROP TABLE Users")
        self.assertEqual(resp_pantry.status_code, 200)
        self.assertNotIn("Traceback", resp_pantry.get_data(as_text=True))


if __name__ == "__main__":
    unittest.main()
