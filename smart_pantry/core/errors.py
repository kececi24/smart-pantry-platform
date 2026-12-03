"""Typed application exceptions and HTTP error handlers."""

from __future__ import annotations

import logging
import uuid

from flask import Flask, jsonify, render_template, request
from werkzeug.exceptions import HTTPException


logger = logging.getLogger(__name__)


class ApplicationError(Exception):
    """Base error raised by services and security helpers."""

    status_code = 500
    title = "Unexpected error"
    default_message = "An unexpected error occurred. Please try again."

    def __init__(
        self,
        message: str | None = None,
        *,
        field_errors: dict[str, str] | None = None,
    ) -> None:
        super().__init__(message or self.default_message)
        self.message = message or self.default_message
        self.field_errors = field_errors or {}


class ValidationError(ApplicationError):
    status_code = 400
    title = "Invalid request"
    default_message = "Please review the submitted input and try again."


class AuthenticationError(ApplicationError):
    status_code = 401
    title = "Sign-in required"
    default_message = "Please sign in with an active account to continue."


class AuthorizationError(ApplicationError):
    status_code = 403
    title = "Access denied"
    default_message = "You do not have permission to perform this action."


class NotFoundError(ApplicationError):
    status_code = 404
    title = "Not found"
    default_message = "The requested resource could not be found."


class ConflictError(ApplicationError):
    status_code = 409
    title = "Request conflict"
    default_message = "This action could not be completed because of the current state."


class InsufficientStockError(ConflictError):
    title = "Insufficient stock"
    default_message = "There is not enough compatible pantry stock for this action."


def wants_json_response() -> bool:
    """Return True when the caller prefers a JSON error payload over HTML."""
    if request.headers.get("X-Requested-With") in {"fetch", "XMLHttpRequest"}:
        return True
    if request.is_json:
        return True
    best = request.accept_mimetypes.best_match(["application/json", "text/html"])
    return (
        best == "application/json"
        and request.accept_mimetypes[best] > request.accept_mimetypes["text/html"]
    )


def _render_error_response(
    status_code: int,
    title: str,
    message: str,
    *,
    field_errors: dict[str, str] | None = None,
    correlation_id: str | None = None,
):
    if wants_json_response():
        payload: dict[str, object] = {
            "error": title,
            "message": message,
            "status": status_code,
        }
        if field_errors:
            payload["field_errors"] = field_errors
        if correlation_id:
            payload["correlation_id"] = correlation_id
        return jsonify(payload), status_code

    return (
        render_template(
            "error.html",
            status_code=status_code,
            error_title=title,
            error_message=message,
            correlation_id=correlation_id,
        ),
        status_code,
    )


def register_error_handlers(app: Flask) -> None:
    """Register safe HTML and JSON handlers for application and server errors."""

    @app.errorhandler(ApplicationError)
    def handle_application_error(error: ApplicationError):
        return _render_error_response(
            error.status_code,
            error.title,
            error.message,
            field_errors=error.field_errors,
        )

    @app.errorhandler(HTTPException)
    def handle_http_exception(error: HTTPException):
        status_code = error.code or 500
        return _render_error_response(
            status_code,
            error.name or "Request error",
            error.description or ApplicationError.default_message,
        )

    @app.errorhandler(Exception)
    def handle_unexpected_exception(error: Exception):
        correlation_id = uuid.uuid4().hex[:12]
        logger.exception("Unhandled error [%s]", correlation_id, exc_info=error)
        return _render_error_response(
            500,
            "Server error",
            "Something went wrong on our side. Please try again later.",
            correlation_id=correlation_id,
        )
