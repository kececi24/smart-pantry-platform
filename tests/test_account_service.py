"""Unit and live MySQL integration tests for AccountService (Step 3)."""

from __future__ import annotations

import os
import unittest
from unittest.mock import patch
import uuid

from smart_pantry.config import Config
from smart_pantry.core.database import connect_from_config
from smart_pantry.core.errors import (
    AuthenticationError,
    AuthorizationError,
    ConflictError,
    ValidationError,
)
from smart_pantry.core.identifiers import new_uuid7
from smart_pantry.core.security import hash_password, verify_password
from smart_pantry.models.account import DEFAULT_EXPIRY_ALERT_DAYS, DEFAULT_SORT_ORDER
from smart_pantry.repositories.preference_repository import PreferenceRepository
from smart_pantry.repositories.user_repository import UserRepository
from smart_pantry.services.account_service import (
    AccountService,
    validate_password_strength,
)


class _FakeConnection:
    def __init__(self) -> None:
        self.committed = 0
        self.rolled_back = 0

    def commit(self) -> None:
        self.committed += 1

    def rollback(self) -> None:
        self.rolled_back += 1


class AccountServiceUnitTests(unittest.TestCase):
    def test_validate_password_strength(self):
        self.assertEqual(validate_password_strength("ValidPass123!"), "ValidPass123!")
        for bad in ["", "        ", "short", "x" * 129]:
            with self.subTest(bad_len=len(bad)):
                with self.assertRaises(ValidationError):
                    validate_password_strength(bad)

    def test_register_rolls_back_when_repository_fails(self):
        conn = _FakeConnection()
        with patch.object(
            UserRepository,
            "create_with_preferences",
            side_effect=RuntimeError("simulated preference insert failure"),
        ):
            with self.assertRaises(RuntimeError):
                AccountService.register(
                    "Can Kececi",
                    "can@example.test",
                    "StrongPass123!",
                    connection=conn,
                )
        self.assertEqual(conn.committed, 0)
        self.assertEqual(conn.rolled_back, 1)

    def test_admin_cannot_disable_or_demote_self(self):
        admin_id = new_uuid7()
        conn = _FakeConnection()
        with self.assertRaises(ConflictError):
            AccountService.admin_update_account(
                admin_id, admin_id, is_active=False, connection=conn
            )
        with self.assertRaises(ConflictError):
            AccountService.admin_update_account(
                admin_id, admin_id, role="member", connection=conn
            )
        self.assertEqual(conn.committed, 0)


@unittest.skipUnless(
    os.getenv("RUN_MYSQL_TESTS") == "1",
    "set RUN_MYSQL_TESTS=1 to run live MySQL AccountService tests",
)
class LiveAccountServiceTests(unittest.TestCase):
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
        self.created_user_ids: list[uuid.UUID] = []

    def tearDown(self):
        self.connection.rollback()
        for uid in self.created_user_ids:
            UserRepository.delete_account_cascade(self.connection, uid)
        self.connection.commit()
        self.connection.close()

    def _register_test_user(self, *, password: str = "StrongPass123!"):
        email = f"  Svc-{uuid.uuid4()}@Example.Test "
        user = AccountService.register(
            "Service User",
            email,
            password,
            connection=self.connection,
        )
        self.created_user_ids.append(user.user_id)
        return user

    def test_register_authenticate_and_logout_lifecycle(self):
        user = self._register_test_user()
        self.assertTrue(user.normalized_email.startswith("svc-"))
        self.assertEqual(user.normalized_email, user.normalized_email.lower())

        # Duplicate normalized email rejected
        with self.assertRaises(ConflictError) as dup_ctx:
            AccountService.register(
                "Duplicate",
                user.normalized_email.upper(),
                "AnotherPass123!",
                connection=self.connection,
            )
        self.assertIn("email", dup_ctx.exception.field_errors)

        # Authenticate succeeds with mixed-case/padded email
        authed = AccountService.authenticate(
            f"  {user.normalized_email.upper()} ",
            "StrongPass123!",
            connection=self.connection,
        )
        self.assertEqual(authed.user_id, user.user_id)

        # Wrong password and unknown email fail uniformly
        with self.assertRaises(AuthenticationError):
            AccountService.authenticate(
                user.normalized_email, "WrongPass!", connection=self.connection
            )
        with self.assertRaises(AuthenticationError):
            AccountService.authenticate(
                "missing@example.test", "StrongPass123!", connection=self.connection
            )

        # Logout bumps token_version
        new_tv = AccountService.logout(user.user_id, connection=self.connection)
        self.assertEqual(new_tv, 1)

    def test_profile_and_password_update(self):
        user1 = self._register_test_user()
        user2 = self._register_test_user()

        new_email = f"updated-{uuid.uuid4()}@example.test"
        updated = AccountService.update_profile(
            user1.user_id,
            full_name="Updated Name",
            email=f" {new_email.upper()} ",
            connection=self.connection,
        )
        self.assertEqual(updated.full_name, "Updated Name")
        self.assertEqual(updated.normalized_email, new_email)

        with self.assertRaises(ConflictError):
            AccountService.update_profile(
                user1.user_id,
                full_name="Updated Name",
                email=user2.normalized_email,
                connection=self.connection,
            )

        with self.assertRaises(ValidationError):
            AccountService.change_password(
                user1.user_id,
                current_password="WrongCurrentPassword",
                new_password="NewStrongPassword1!",
                connection=self.connection,
            )
        self.assertEqual(
            UserRepository.get_by_id(self.connection, user1.user_id).token_version,
            0,
        )

        new_tv = AccountService.change_password(
            user1.user_id,
            current_password="StrongPass123!",
            new_password="NewStrongPassword1!",
            connection=self.connection,
        )
        self.assertEqual(new_tv, 1)
        auth_rec = UserRepository.get_auth_by_id(self.connection, user1.user_id)
        self.assertIsNotNone(auth_rec)
        self.assertTrue(verify_password(auth_rec.password_hash, "NewStrongPassword1!"))

    def test_preferences_update_rollback_and_reset(self):
        user = self._register_test_user()
        overview_user, prefs, all_tags = AccountService.get_account_overview(
            user.user_id, connection=self.connection
        )
        self.assertEqual(overview_user.user_id, user.user_id)
        self.assertGreaterEqual(len(all_tags), 2)

        # Invalid tag_id must roll back the scalar expiry/sort update too
        with self.assertRaises(ValidationError):
            AccountService.update_preferences(
                user.user_id,
                expiry_alert_days=21,
                preferred_sort_order="title",
                tag_ids=[99999999],
                connection=self.connection,
            )
        unchanged = PreferenceRepository.get_for_user(self.connection, user.user_id)
        self.assertEqual(unchanged.expiry_alert_days, DEFAULT_EXPIRY_ALERT_DAYS)
        self.assertEqual(unchanged.preferred_sort_order, DEFAULT_SORT_ORDER)

        chosen = [all_tags[0].tag_id, all_tags[1].tag_id]
        saved = AccountService.update_preferences(
            user.user_id,
            expiry_alert_days=10,
            preferred_sort_order="prep_time",
            tag_ids=chosen,
            connection=self.connection,
        )
        self.assertEqual(saved.expiry_alert_days, 10)
        self.assertEqual(saved.preferred_sort_order, "prep_time")
        self.assertEqual({t.tag_id for t in saved.dietary_tags}, set(chosen))

        reset = AccountService.reset_preferences(user.user_id, connection=self.connection)
        self.assertEqual(reset.expiry_alert_days, DEFAULT_EXPIRY_ALERT_DAYS)
        self.assertEqual(reset.preferred_sort_order, DEFAULT_SORT_ORDER)
        self.assertEqual(reset.dietary_tags, ())

    def test_delete_account_and_admin_controls(self):
        admin_id = new_uuid7()
        admin_email = f"admin-{uuid.uuid4()}@example.test"
        UserRepository.create_with_preferences(
            self.connection,
            user_id=admin_id,
            full_name="Admin User",
            normalized_email=admin_email,
            password_hash=hash_password("AdminPass123!"),
            role="admin",
        )
        self.connection.commit()
        self.created_user_ids.append(admin_id)

        member = self._register_test_user()

        # Member cannot list or alter accounts
        with self.assertRaises(AuthorizationError):
            AccountService.admin_list_users(member.user_id, connection=self.connection)
        with self.assertRaises(AuthorizationError):
            AccountService.admin_update_account(
                member.user_id, admin_id, is_active=False, connection=self.connection
            )

        # Admin can list users and disable member
        users = AccountService.admin_list_users(admin_id, connection=self.connection)
        self.assertTrue(any(u.user_id == member.user_id for u in users))

        disabled = AccountService.admin_update_account(
            admin_id, member.user_id, is_active=False, connection=self.connection
        )
        self.assertFalse(disabled.is_active)
        self.assertEqual(disabled.token_version, 1)

        with self.assertRaises(AuthenticationError):
            AccountService.authenticate(
                member.normalized_email, "StrongPass123!", connection=self.connection
            )

        # Delete requires confirmation and valid password
        with self.assertRaises(ValidationError):
            AccountService.delete_account(
                member.user_id,
                password="StrongPass123!",
                confirmed=False,
                connection=self.connection,
            )
        with self.assertRaises(ValidationError):
            AccountService.delete_account(
                member.user_id,
                password="WrongPassword",
                confirmed=True,
                connection=self.connection,
            )

        self.assertTrue(
            AccountService.delete_account(
                member.user_id,
                password="StrongPass123!",
                confirmed=True,
                connection=self.connection,
            )
        )
        self.assertIsNone(UserRepository.get_by_id(self.connection, member.user_id))


if __name__ == "__main__":
    unittest.main()
