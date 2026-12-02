"""Authentication, password hashing, JWT cookie, and CSRF security helpers."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from functools import wraps
import hmac
import secrets
from typing import Callable
import uuid

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from flask import Flask, current_app, g, request
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
import jwt

from smart_pantry.core.database import get_db
from smart_pantry.core.errors import AuthenticationError, AuthorizationError
from smart_pantry.core.identifiers import uuid_from_db, uuid_to_db


_PASSWORD_HASHER = PasswordHasher()
_CSRF_SALT = "smart-pantry-csrf"


@dataclass(frozen=True)
class AuthenticatedUser:
    """Authenticated user snapshot loaded from Users on each protected request."""

    user_id: uuid.UUID
    full_name: str
    normalized_email: str
    role: str
    is_active: bool
    token_version: int


def normalize_email(email: str) -> str:
    """Return a trimmed, lowercase e-mail string for deterministic uniqueness checks."""
    return email.strip().lower()


def hash_password(plain_password: str) -> str:
    """Hash a nonblank plaintext password as an Argon2id PHC string."""
    if not plain_password:
        raise ValueError("Password must not be empty.")
    return _PASSWORD_HASHER.hash(plain_password)


def verify_password(password_hash: str, plain_password: str) -> bool:
    """Verify a plaintext password against a stored Argon2id PHC hash."""
    if not password_hash or not plain_password or not password_hash.startswith("$argon2id$"):
        return False
    try:
        return _PASSWORD_HASHER.verify(password_hash, plain_password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def password_needs_rehash(password_hash: str) -> bool:
    """Return True if a valid Argon2id hash uses outdated cost parameters."""
    if not password_hash.startswith("$argon2id$"):
        return True
    try:
        return _PASSWORD_HASHER.check_needs_rehash(password_hash)
    except InvalidHashError:
        return True


def create_access_token(
    user_id: uuid.UUID,
    role: str,
    token_version: int,
    *,
    secret_key: str | None = None,
    expires_in: int | None = None,
    algorithm: str | None = None,
) -> str:
    """Create a signed JWT access token bound to user_id, role, and token_version."""
    key = secret_key or current_app.config["SECRET_KEY"]
    ttl = (
        int(expires_in)
        if expires_in is not None
        else int(current_app.config["JWT_EXPIRATION_SECONDS"])
    )
    alg = algorithm or current_app.config["JWT_ALGORITHM"]
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user_id),
        "role": role,
        "tv": int(token_version),
        "iat": now,
        "exp": now + timedelta(seconds=ttl),
    }
    return jwt.encode(payload, key, algorithm=alg)


def decode_access_token(
    token: str,
    *,
    secret_key: str | None = None,
    algorithm: str | None = None,
) -> dict[str, object]:
    """Verify a JWT access token and return its claims, or raise AuthenticationError."""
    if not token:
        raise AuthenticationError("Authentication token is missing.")
    key = secret_key or current_app.config["SECRET_KEY"]
    alg = algorithm or current_app.config["JWT_ALGORITHM"]
    try:
        payload = jwt.decode(
            token,
            key,
            algorithms=[alg],
            options={"require": ["exp", "sub", "role", "tv"]},
        )
    except jwt.ExpiredSignatureError as exc:
        raise AuthenticationError("Your session has expired. Please sign in again.") from exc
    except jwt.InvalidTokenError as exc:
        raise AuthenticationError("Invalid authentication token.") from exc

    try:
        uuid.UUID(str(payload["sub"]))
        int(payload["tv"])
    except (ValueError, TypeError) as exc:
        raise AuthenticationError("Invalid authentication token claims.") from exc
    return payload


def set_auth_cookie(response, token: str) -> None:
    """Attach the JWT access token as an HttpOnly SameSite=Lax cookie."""
    response.set_cookie(
        current_app.config["JWT_COOKIE_NAME"],
        token,
        max_age=int(current_app.config["JWT_EXPIRATION_SECONDS"]),
        httponly=True,
        samesite=current_app.config["SESSION_COOKIE_SAMESITE"],
        secure=bool(current_app.config["SESSION_COOKIE_SECURE"]),
        path="/",
    )


def clear_auth_cookie(response) -> None:
    """Clear the JWT access token cookie on logout or invalidation."""
    response.delete_cookie(
        current_app.config["JWT_COOKIE_NAME"],
        path="/",
        httponly=True,
        samesite=current_app.config["SESSION_COOKIE_SAMESITE"],
        secure=bool(current_app.config["SESSION_COOKIE_SECURE"]),
    )


def _default_user_loader(user_id: uuid.UUID) -> AuthenticatedUser | None:
    connection = get_db()
    with connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT user_id, full_name, normalized_email, role, is_active, token_version
            FROM Users
            WHERE user_id = %s
            LIMIT 1
            """,
            (uuid_to_db(user_id),),
        )
        row = cursor.fetchone()
    if row is None:
        return None
    raw_id = row["user_id"]
    resolved_id = raw_id if isinstance(raw_id, uuid.UUID) else uuid_from_db(raw_id)
    return AuthenticatedUser(
        user_id=resolved_id,
        full_name=str(row["full_name"]),
        normalized_email=str(row["normalized_email"]),
        role=str(row["role"]),
        is_active=bool(row["is_active"]),
        token_version=int(row["token_version"]),
    )


def load_current_user(
    user_loader: Callable[[uuid.UUID], AuthenticatedUser | None] | None = None,
) -> AuthenticatedUser | None:
    """Load and validate the current user from the JWT cookie into flask.g."""
    g.current_user = None
    token = request.cookies.get(current_app.config["JWT_COOKIE_NAME"])
    if not token:
        return None

    try:
        payload = decode_access_token(token)
    except AuthenticationError:
        return None

    user_id = uuid.UUID(str(payload["sub"]))
    loader = user_loader or current_app.extensions.get(
        "security_user_loader", _default_user_loader
    )
    user = loader(user_id)
    if user is None or not user.is_active:
        return None
    if int(user.token_version) != int(payload["tv"]):
        return None

    g.current_user = user
    return user


def current_user() -> AuthenticatedUser | None:
    """Return the authenticated user for the current request, if any."""
    return g.get("current_user")


def login_required(view):
    """Require an active authenticated user, raising AuthenticationError (401) otherwise."""

    @wraps(view)
    def wrapped(*args, **kwargs):
        if current_user() is None:
            raise AuthenticationError()
        return view(*args, **kwargs)

    return wrapped


def role_required(*allowed_roles: str):
    """Require an authenticated user with one of the specified roles."""

    def decorator(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            user = current_user()
            if user is None:
                raise AuthenticationError()
            if user.role not in allowed_roles:
                raise AuthorizationError()
            return view(*args, **kwargs)

        return wrapped

    return decorator


def _csrf_serializer() -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(current_app.config["SECRET_KEY"], salt=_CSRF_SALT)


def generate_csrf_token() -> str:
    """Return a CSRF token bound to the request's CSRF cookie nonce."""
    cached = g.get("_csrf_token")
    if cached:
        return cached

    cookie_name = current_app.config["CSRF_COOKIE_NAME"]
    nonce = request.cookies.get(cookie_name)
    if not nonce:
        nonce = secrets.token_urlsafe(32)
        g._csrf_nonce_to_set = nonce

    token = _csrf_serializer().dumps(nonce)
    g._csrf_token = token
    return token


def _extract_submitted_csrf_token() -> str | None:
    form_token = request.form.get("csrf_token")
    if form_token:
        return form_token
    header_token = request.headers.get("X-CSRF-Token")
    if header_token:
        return header_token
    if request.is_json:
        body = request.get_json(silent=True)
        if isinstance(body, dict):
            json_token = body.get("csrf_token")
            if isinstance(json_token, str):
                return json_token
    return None


def validate_csrf(token: str | None = None) -> None:
    """Validate a submitted CSRF token against the request's CSRF cookie."""
    cookie_nonce = request.cookies.get(current_app.config["CSRF_COOKIE_NAME"])
    submitted = _extract_submitted_csrf_token() if token is None else token
    if not cookie_nonce or not submitted:
        raise AuthorizationError("Missing or invalid CSRF token.")

    max_age = int(current_app.config["CSRF_MAX_AGE_SECONDS"])
    try:
        expected_nonce = _csrf_serializer().loads(submitted, max_age=max_age)
    except (SignatureExpired, BadSignature) as exc:
        raise AuthorizationError("Missing or invalid CSRF token.") from exc

    if not isinstance(expected_nonce, str) or not hmac.compare_digest(
        expected_nonce, cookie_nonce
    ):
        raise AuthorizationError("Missing or invalid CSRF token.")


def _before_request_load_user() -> None:
    """Flask before_request hook; must return None so request handling continues."""
    load_current_user()


def _persist_csrf_cookie(response):
    nonce = g.pop("_csrf_nonce_to_set", None)
    if nonce:
        response.set_cookie(
            current_app.config["CSRF_COOKIE_NAME"],
            nonce,
            max_age=int(current_app.config["CSRF_MAX_AGE_SECONDS"]),
            httponly=True,
            samesite=current_app.config["SESSION_COOKIE_SAMESITE"],
            secure=bool(current_app.config["SESSION_COOKIE_SECURE"]),
            path="/",
        )
    return response


def init_app(
    app: Flask,
    *,
    user_loader: Callable[[uuid.UUID], AuthenticatedUser | None] | None = None,
) -> None:
    """Register request authentication, CSRF cookie persistence, and template globals."""
    app.extensions["security_user_loader"] = user_loader or _default_user_loader
    app.before_request(_before_request_load_user)
    app.after_request(_persist_csrf_cookie)
    app.jinja_env.globals["current_user"] = current_user
    app.jinja_env.globals["csrf_token"] = generate_csrf_token
