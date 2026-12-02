"""Unit tests for Argon2id hashing, JWT cookies, CSRF protection, and error handling."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import unittest

from flask import jsonify, make_response, request
import jwt

from smart_pantry import create_app
from smart_pantry.config import TestConfig
from smart_pantry.core import security
from smart_pantry.core.errors import (
    ConflictError,
    InsufficientStockError,
    NotFoundError,
    ValidationError,
)
from smart_pantry.core.identifiers import new_uuid7


def _build_test_app(users_by_id=None, **extra_config):
    users = users_by_id or {}
    config = {
        "TESTING": True,
        "SECRET_KEY": TestConfig.SECRET_KEY,
        "SESSION_COOKIE_SECURE": False,
        **extra_config,
    }
    app = create_app(config, user_loader=lambda user_id: users.get(user_id))

    @app.route("/protected")
    @security.login_required
    def protected_route():
        user = security.current_user()
        return jsonify({"user_id": str(user.user_id), "role": user.role})

    @app.route("/admin-only")
    @security.role_required("admin")
    def admin_route():
        return jsonify({"ok": True})

    @app.route("/csrf-form", methods=["GET", "POST"])
    def csrf_form_route():
        if request.method == "GET":
            return security.generate_csrf_token()
        security.validate_csrf(request.form.get("csrf_token"))
        return jsonify({"ok": True})

    @app.route("/csrf-fetch", methods=["POST"])
    def csrf_fetch_route():
        security.validate_csrf()
        return jsonify({"ok": True})

    @app.route("/issue-cookie/<user_key>", methods=["POST"])
    def issue_cookie_route(user_key):
        for uid, user in users.items():
            if str(uid) == user_key:
                token = security.create_access_token(
                    user.user_id, user.role, user.token_version
                )
                response = make_response(jsonify({"ok": True}))
                security.set_auth_cookie(response, token)
                return response
        raise NotFoundError("User not found.")

    @app.route("/clear-cookie", methods=["POST"])
    def clear_cookie_route():
        response = make_response(jsonify({"ok": True}))
        security.clear_auth_cookie(response)
        return response

    @app.route("/errors/<kind>")
    def error_route(kind):
        if kind == "validation":
            raise ValidationError("Quantity must be positive.", field_errors={"qty": "Must be > 0"})
        if kind == "not-found":
            raise NotFoundError("Pantry item not found.")
        if kind == "conflict":
            raise ConflictError("Duplicate email.")
        if kind == "stock":
            raise InsufficientStockError()
        if kind == "boom":
            raise RuntimeError("SELECT password_hash FROM Users -- secret-sql")
        return "ok"

    return app


class PasswordAndEmailTests(unittest.TestCase):
    def test_argon2id_hash_and_verify(self):
        hashed = security.hash_password("CorrectHorseBatteryStaple!")
        self.assertTrue(hashed.startswith("$argon2id$"))
        self.assertNotIn("CorrectHorseBatteryStaple!", hashed)
        self.assertTrue(security.verify_password(hashed, "CorrectHorseBatteryStaple!"))
        self.assertFalse(security.verify_password(hashed, "wrong-password"))
        self.assertFalse(security.verify_password("$2b$12$notargon2id", "pw"))
        self.assertFalse(security.verify_password("malformed", "pw"))

    def test_empty_password_rejected(self):
        with self.assertRaises(ValueError):
            security.hash_password("")

    def test_normalize_email_trims_and_lowercases(self):
        self.assertEqual(
            security.normalize_email("  Can.Kececi@ITU.EDU.TR "),
            "can.kececi@itu.edu.tr",
        )


class JwtAndAuthTests(unittest.TestCase):
    def setUp(self):
        self.member_id = new_uuid7()
        self.admin_id = new_uuid7()
        self.disabled_id = new_uuid7()
        self.users = {
            self.member_id: security.AuthenticatedUser(
                user_id=self.member_id,
                full_name="Member User",
                normalized_email="member@example.test",
                role="member",
                is_active=True,
                token_version=2,
            ),
            self.admin_id: security.AuthenticatedUser(
                user_id=self.admin_id,
                full_name="Admin User",
                normalized_email="admin@example.test",
                role="admin",
                is_active=True,
                token_version=0,
            ),
            self.disabled_id: security.AuthenticatedUser(
                user_id=self.disabled_id,
                full_name="Disabled User",
                normalized_email="disabled@example.test",
                role="member",
                is_active=False,
                token_version=0,
            ),
        }

    def test_token_round_trip_and_30_minute_default_ttl(self):
        app = _build_test_app(self.users)
        with app.app_context():
            token = security.create_access_token(self.member_id, "member", 2)
            payload = security.decode_access_token(token)
            self.assertEqual(payload["sub"], str(self.member_id))
            self.assertEqual(payload["role"], "member")
            self.assertEqual(payload["tv"], 2)
            self.assertEqual(payload["exp"] - payload["iat"], 1800)

    def test_expired_and_tampered_tokens_fail(self):
        secret = TestConfig.SECRET_KEY
        now = datetime.now(timezone.utc)
        expired = jwt.encode(
            {
                "sub": str(self.member_id),
                "role": "member",
                "tv": 2,
                "iat": now - timedelta(minutes=40),
                "exp": now - timedelta(minutes=10),
            },
            secret,
            algorithm="HS256",
        )
        with self.assertRaises(security.AuthenticationError):
            security.decode_access_token(expired, secret_key=secret, algorithm="HS256")
        with self.assertRaises(security.AuthenticationError):
            security.decode_access_token("not.a.jwt", secret_key=secret, algorithm="HS256")

    def test_auth_cookie_attributes_and_clear_cookie(self):
        app = _build_test_app(self.users, SESSION_COOKIE_SECURE=True)
        client = app.test_client()
        response = client.post(f"/issue-cookie/{self.member_id}")
        self.assertEqual(response.status_code, 200)
        set_cookie = response.headers["Set-Cookie"]
        self.assertIn("HttpOnly", set_cookie)
        self.assertIn("SameSite=Lax", set_cookie)
        self.assertIn("Secure", set_cookie)
        self.assertIn("Max-Age=1800", set_cookie)

        cleared = client.post("/clear-cookie")
        self.assertEqual(cleared.status_code, 200)
        clear_header = cleared.headers["Set-Cookie"]
        self.assertIn("pantry_access_token=;", clear_header)

    def test_protected_routes_enforce_active_user_token_version_and_role(self):
        app = _build_test_app(self.users)
        client = app.test_client()

        # Missing token -> 401
        self.assertEqual(client.get("/protected").status_code, 401)
        self.assertEqual(client.get("/admin-only").status_code, 401)

        # Valid member cookie -> 200 on /protected, 403 on /admin-only
        client.post(f"/issue-cookie/{self.member_id}")
        resp = client.get("/protected")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.get_json()["role"], "member")
        self.assertEqual(client.get("/admin-only").status_code, 403)

        # Bump token_version in backing store -> old token is rejected with 401
        self.users[self.member_id] = security.AuthenticatedUser(
            user_id=self.member_id,
            full_name="Member User",
            normalized_email="member@example.test",
            role="member",
            is_active=True,
            token_version=3,
        )
        self.assertEqual(client.get("/protected").status_code, 401)

        # Disabled account -> 401 even with matching token_version
        client.post(f"/issue-cookie/{self.disabled_id}")
        self.assertEqual(client.get("/protected").status_code, 401)

        # Active admin -> 200 on /admin-only
        client.post(f"/issue-cookie/{self.admin_id}")
        self.assertEqual(client.get("/admin-only").status_code, 200)


class CsrfTests(unittest.TestCase):
    def test_csrf_valid_and_invalid_submissions(self):
        app = _build_test_app()
        client = app.test_client()

        # Missing CSRF cookie & token -> 403
        self.assertEqual(client.post("/csrf-form").status_code, 403)

        # Fetch token via GET (sets HttpOnly SameSite=Lax CSRF cookie)
        get_resp = client.get("/csrf-form")
        self.assertEqual(get_resp.status_code, 200)
        token = get_resp.get_data(as_text=True)
        self.assertIn("HttpOnly", get_resp.headers["Set-Cookie"])
        self.assertIn("SameSite=Lax", get_resp.headers["Set-Cookie"])

        # Valid form submission -> 200
        post_resp = client.post("/csrf-form", data={"csrf_token": token})
        self.assertEqual(post_resp.status_code, 200)

        # Valid header submission -> 200
        fetch_resp = client.post("/csrf-fetch", headers={"X-CSRF-Token": token})
        self.assertEqual(fetch_resp.status_code, 200)

        # Tampered token -> 403
        bad_resp = client.post("/csrf-form", data={"csrf_token": token + "tamper"})
        self.assertEqual(bad_resp.status_code, 403)


class ErrorHandlerTests(unittest.TestCase):
    def test_error_handlers_render_html_and_json_safely(self):
        app = _build_test_app()
        client = app.test_client()

        for path, expected_status in [
            ("/errors/validation", 400),
            ("/errors/not-found", 404),
            ("/errors/conflict", 409),
            ("/errors/stock", 409),
            ("/errors/boom", 500),
        ]:
            with self.subTest(path=path):
                html_resp = client.get(path)
                self.assertEqual(html_resp.status_code, expected_status)
                body = html_resp.get_data(as_text=True)
                self.assertNotIn("secret-sql", body)

                json_resp = client.get(path, headers={"Accept": "application/json"})
                self.assertEqual(json_resp.status_code, expected_status)
                payload = json_resp.get_json()
                self.assertEqual(payload["status"], expected_status)
                self.assertNotIn("secret-sql", str(payload))


if __name__ == "__main__":
    unittest.main()
