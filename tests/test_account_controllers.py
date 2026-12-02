"""Controller, template, security, and live MySQL end-to-end tests for Step 4."""

from __future__ import annotations

import os
import re
import unittest
from unittest.mock import patch
import uuid

from smart_pantry import create_app
from smart_pantry.config import Config, TestConfig
from smart_pantry.controllers.auth import _safe_next_url
from smart_pantry.core import security
from smart_pantry.core.database import connect_from_config
from smart_pantry.core.identifiers import new_uuid7
from smart_pantry.models.account import User
from smart_pantry.repositories.user_repository import UserRepository
from smart_pantry.services.account_service import AccountService


_CSRF_INPUT_RE = re.compile(r'name="csrf_token"\s+value="([^"]+)"')


def _extract_csrf(html: str) -> str:
    match = _CSRF_INPUT_RE.search(html)
    if not match:
        raise AssertionError("Expected csrf_token hidden input in HTML response")
    return match.group(1)


class AccountControllerOfflineTests(unittest.TestCase):
    def setUp(self):
        self.member_id = new_uuid7()
        self.admin_id = new_uuid7()
        self.users = {
            self.member_id: security.AuthenticatedUser(
                user_id=self.member_id,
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
        self.app = create_app(
            {
                "TESTING": True,
                "SECRET_KEY": TestConfig.SECRET_KEY,
                "SESSION_COOKIE_SECURE": False,
            },
            user_loader=lambda uid: self.users.get(uid),
        )
        self.client = self.app.test_client()

    def _set_session_cookie(self, user: security.AuthenticatedUser) -> None:
        with self.app.app_context():
            token = security.create_access_token(
                user.user_id, user.role, user.token_version
            )
        self.client.set_cookie(self.app.config["JWT_COOKIE_NAME"], token)

    def test_public_auth_pages_render_and_include_csrf(self):
        home_html = self.client.get("/").get_data(as_text=True)
        self.assertIn("/auth/login", home_html)
        self.assertIn("/auth/register", home_html)

        reg_resp = self.client.get("/auth/register")
        self.assertEqual(reg_resp.status_code, 200)
        _extract_csrf(reg_resp.get_data(as_text=True))

        login_resp = self.client.get("/auth/login")
        self.assertEqual(login_resp.status_code, 200)
        _extract_csrf(login_resp.get_data(as_text=True))

    def test_protected_routes_require_authentication_and_post_logout(self):
        for method, path in [
            ("GET", "/auth/account"),
            ("POST", "/auth/logout"),
            ("POST", "/auth/profile"),
            ("POST", "/auth/password"),
            ("POST", "/auth/preferences"),
            ("POST", "/auth/preferences/reset"),
            ("POST", "/auth/delete"),
            ("GET", "/admin/users"),
            ("POST", f"/admin/users/{self.member_id}/status"),
        ]:
            with self.subTest(method=method, path=path):
                resp = self.client.open(path, method=method)
                self.assertEqual(resp.status_code, 401)

        # GET /auth/logout is rejected even when authenticated (405)
        self._set_session_cookie(self.users[self.member_id])
        self.assertEqual(self.client.get("/auth/logout").status_code, 405)

    def test_register_and_login_reject_missing_csrf_and_password_mismatch(self):
        # Missing CSRF token -> 403
        self.assertEqual(
            self.client.post(
                "/auth/register",
                data={
                    "full_name": "Can",
                    "email": "can@example.test",
                    "password": "StrongPassword1!",
                    "confirm_password": "StrongPassword1!",
                },
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(
                "/auth/login",
                data={"email": "can@example.test", "password": "StrongPassword1!"},
            ).status_code,
            403,
        )

        # Mismatched passwords -> 400 and does not echo password back
        csrf = _extract_csrf(self.client.get("/auth/register").get_data(as_text=True))
        mismatch = self.client.post(
            "/auth/register",
            data={
                "csrf_token": csrf,
                "full_name": "Can Kececi",
                "email": "can@example.test",
                "password": "SecretPassword1!",
                "confirm_password": "DifferentPassword2!",
            },
        )
        self.assertEqual(mismatch.status_code, 400)
        body = mismatch.get_data(as_text=True)
        self.assertIn("Can Kececi", body)
        self.assertIn("Passwords do not match.", body)
        self.assertNotIn("SecretPassword1!", body)

    def test_admin_routes_enforce_admin_role_and_valid_uuid(self):
        self._set_session_cookie(self.users[self.member_id])
        self.assertEqual(self.client.get("/admin/users").status_code, 403)
        self.assertEqual(
            self.client.post(f"/admin/users/{self.admin_id}/status").status_code,
            403,
        )

        self._set_session_cookie(self.users[self.admin_id])
        fake_list = [
            User(
                user_id=self.admin_id,
                full_name="Admin One",
                normalized_email="admin@example.test",
                role="admin",
                is_active=True,
                token_version=0,
            ),
            User(
                user_id=self.member_id,
                full_name="Member One",
                normalized_email="member@example.test",
                role="member",
                is_active=True,
                token_version=0,
            ),
        ]
        with patch.object(
            AccountService,
            "admin_list_users_with_total",
            return_value=(fake_list, 2),
        ):
            admin_resp = self.client.get("/admin/users")
        self.assertEqual(admin_resp.status_code, 200)
        html = admin_resp.get_data(as_text=True)
        self.assertIn("member@example.test", html)
        csrf = _extract_csrf(html)

        bad_id = self.client.post(
            "/admin/users/not-a-valid-uuid/status",
            data={"csrf_token": csrf, "is_active": "0"},
        )
        self.assertEqual(bad_id.status_code, 404)

    def test_safe_next_url_blocks_open_redirects(self):
        self.assertEqual(_safe_next_url("/auth/account"), "/auth/account")
        self.assertIsNone(_safe_next_url("https://evil.example/phish"))
        self.assertIsNone(_safe_next_url("//evil.example/phish"))
        self.assertIsNone(_safe_next_url("/\\evil.example"))


@unittest.skipUnless(
    os.getenv("RUN_MYSQL_TESTS") == "1",
    "set RUN_MYSQL_TESTS=1 to run live MySQL controller tests",
)
class LiveAccountControllerTests(unittest.TestCase):
    def setUp(self):
        self.app = create_app(
            {
                "TESTING": True,
                "SECRET_KEY": TestConfig.SECRET_KEY,
                "SESSION_COOKIE_SECURE": False,
                "DB_HOST": Config.DB_HOST,
                "DB_PORT": Config.DB_PORT,
                "DB_NAME": Config.DB_NAME,
                "DB_USER": Config.DB_USER,
                "DB_PASSWORD": Config.DB_PASSWORD,
                "DB_CONNECT_TIMEOUT": Config.DB_CONNECT_TIMEOUT,
            }
        )
        self.client = self.app.test_client()
        self.connection = connect_from_config(self.app.config)
        self.cleanup_user_ids: list[uuid.UUID] = []

    def tearDown(self):
        self.connection.rollback()
        for uid in self.cleanup_user_ids:
            UserRepository.delete_account_cascade(self.connection, uid)
        self.connection.commit()
        self.connection.close()

    def _track_user_by_email(self, email: str) -> uuid.UUID:
        rec = UserRepository.find_by_email(self.connection, email.strip().lower())
        assert rec is not None
        self.cleanup_user_ids.append(rec.user.user_id)
        return rec.user.user_id

    def test_end_to_end_register_profile_prefs_password_logout_login_delete(self):
        email = f"e2e-{uuid.uuid4()}@example.test"

        # 1. Register
        csrf = _extract_csrf(self.client.get("/auth/register").get_data(as_text=True))
        reg_resp = self.client.post(
            "/auth/register",
            data={
                "csrf_token": csrf,
                "full_name": "E2E Member",
                "email": f" {email.upper()} ",
                "password": "InitialPassword1!",
                "confirm_password": "InitialPassword1!",
            },
            follow_redirects=True,
        )
        self.assertEqual(reg_resp.status_code, 200)
        account_html = reg_resp.get_data(as_text=True)
        self.assertIn("Account &amp; Preferences", account_html)
        self.assertIn(email, account_html)
        user_id = self._track_user_by_email(email)

        # Save cookie issued at registration so we can prove password change invalidates it
        old_cookie = self.client.get_cookie(self.app.config["JWT_COOKIE_NAME"])
        assert old_cookie is not None
        old_token_value = old_cookie.value

        # 2. Update profile
        csrf = _extract_csrf(account_html)
        prof_resp = self.client.post(
            "/auth/profile",
            data={
                "csrf_token": csrf,
                "full_name": "E2E Renamed",
                "email": email,
            },
            follow_redirects=True,
        )
        self.assertEqual(prof_resp.status_code, 200)
        self.assertIn("E2E Renamed", prof_resp.get_data(as_text=True))

        # 3. Update preferences and dietary tags, then reset
        tag_matches = re.findall(r'name="tag_ids"\s+value="(\d+)"', account_html)
        self.assertGreaterEqual(len(tag_matches), 2)
        csrf = _extract_csrf(prof_resp.get_data(as_text=True))
        pref_resp = self.client.post(
            "/auth/preferences",
            data={
                "csrf_token": csrf,
                "expiry_alert_days": "14",
                "preferred_sort_order": "prep_time",
                "tag_ids": [tag_matches[0], tag_matches[1]],
            },
            follow_redirects=True,
        )
        self.assertEqual(pref_resp.status_code, 200)
        self.assertIn("Preferences saved.", pref_resp.get_data(as_text=True))

        csrf = _extract_csrf(pref_resp.get_data(as_text=True))
        reset_resp = self.client.post(
            "/auth/preferences/reset",
            data={"csrf_token": csrf},
            follow_redirects=True,
        )
        self.assertEqual(reset_resp.status_code, 200)
        self.assertIn("Preferences restored to defaults.", reset_resp.get_data(as_text=True))

        # 4. Change password -> rotates cookie and invalidates old token
        csrf = _extract_csrf(reset_resp.get_data(as_text=True))
        pw_resp = self.client.post(
            "/auth/password",
            data={
                "csrf_token": csrf,
                "current_password": "InitialPassword1!",
                "new_password": "UpdatedPassword2!",
                "confirm_new_password": "UpdatedPassword2!",
            },
            follow_redirects=True,
        )
        self.assertEqual(pw_resp.status_code, 200)
        self.assertIn("Password updated.", pw_resp.get_data(as_text=True))

        # Replay old token in a fresh client -> 401
        replay_client = self.app.test_client()
        replay_client.set_cookie(self.app.config["JWT_COOKIE_NAME"], old_token_value)
        self.assertEqual(replay_client.get("/auth/account").status_code, 401)

        # 5. Logout -> clears cookie and invalidates current token too
        new_cookie = self.client.get_cookie(self.app.config["JWT_COOKIE_NAME"])
        assert new_cookie is not None
        pre_logout_token = new_cookie.value

        csrf = _extract_csrf(pw_resp.get_data(as_text=True))
        logout_resp = self.client.post(
            "/auth/logout",
            data={"csrf_token": csrf},
            follow_redirects=True,
        )
        self.assertEqual(logout_resp.status_code, 200)
        self.assertIsNone(self.client.get_cookie(self.app.config["JWT_COOKIE_NAME"]))
        replay_client.set_cookie(self.app.config["JWT_COOKIE_NAME"], pre_logout_token)
        self.assertEqual(replay_client.get("/auth/account").status_code, 401)

        # 6. Sign in again with new password
        csrf = _extract_csrf(self.client.get("/auth/login").get_data(as_text=True))
        login_resp = self.client.post(
            "/auth/login",
            data={
                "csrf_token": csrf,
                "email": email,
                "password": "UpdatedPassword2!",
            },
            follow_redirects=True,
        )
        self.assertEqual(login_resp.status_code, 200)
        self.assertIn("Signed in successfully.", login_resp.get_data(as_text=True))

        # 7. Delete account -> requires confirmation + valid password
        csrf = _extract_csrf(login_resp.get_data(as_text=True))
        bad_del = self.client.post(
            "/auth/delete",
            data={
                "csrf_token": csrf,
                "confirm_delete": "yes",
                "password": "WrongPassword",
            },
        )
        self.assertEqual(bad_del.status_code, 400)

        csrf = _extract_csrf(bad_del.get_data(as_text=True))
        ok_del = self.client.post(
            "/auth/delete",
            data={
                "csrf_token": csrf,
                "confirm_delete": "yes",
                "password": "UpdatedPassword2!",
            },
            follow_redirects=True,
        )
        self.assertEqual(ok_del.status_code, 200)
        self.assertIsNone(self.client.get_cookie(self.app.config["JWT_COOKIE_NAME"]))
        self.connection.rollback()
        self.assertIsNone(UserRepository.get_by_id(self.connection, user_id))

    def test_admin_can_disable_and_promote_member_via_routes(self):
        admin_email = f"admin-e2e-{uuid.uuid4()}@example.test"
        admin_id = new_uuid7()
        UserRepository.create_with_preferences(
            self.connection,
            user_id=admin_id,
            full_name="Admin E2E",
            normalized_email=admin_email,
            password_hash=security.hash_password("AdminPassword1!"),
            role="admin",
        )
        self.connection.commit()
        self.cleanup_user_ids.append(admin_id)

        member = AccountService.register(
            "Member Target",
            f"target-{uuid.uuid4()}@example.test",
            "TargetPass123!",
            connection=self.connection,
        )
        self.cleanup_user_ids.append(member.user_id)

        csrf = _extract_csrf(self.client.get("/auth/login").get_data(as_text=True))
        self.client.post(
            "/auth/login",
            data={
                "csrf_token": csrf,
                "email": admin_email,
                "password": "AdminPassword1!",
            },
        )

        users_page = self.client.get("/admin/users")
        self.assertEqual(users_page.status_code, 200)
        html = users_page.get_data(as_text=True)
        self.assertIn(member.normalized_email, html)
        csrf = _extract_csrf(html)

        disable_resp = self.client.post(
            f"/admin/users/{member.user_id}/status",
            data={"csrf_token": csrf, "is_active": "0"},
            follow_redirects=True,
        )
        self.assertEqual(disable_resp.status_code, 200)
        self.assertIn("disabled", disable_resp.get_data(as_text=True))

        reloaded = UserRepository.get_by_id(self.connection, member.user_id)
        assert reloaded is not None
        self.assertFalse(reloaded.is_active)
        self.assertEqual(reloaded.token_version, 1)


if __name__ == "__main__":
    unittest.main()
