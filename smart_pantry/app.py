"""Flask application factory for the Recipe and Smart Pantry Platform."""

from __future__ import annotations

from pathlib import Path

from flask import Flask

from smart_pantry.config import Config
from smart_pantry.controllers.admin import admin_bp
from smart_pantry.controllers.auth import auth_bp
from smart_pantry.controllers.main import home_page
from smart_pantry.controllers.recipes import recipes_bp
from smart_pantry.core import database, errors, security


ROOT_DIR = Path(__file__).resolve().parent.parent


def create_app(config_object=None, *, user_loader=None):
    """Create and configure the Recipe and Smart Pantry Flask app."""
    app = Flask(
        __name__,
        template_folder=str(ROOT_DIR / "templates"),
        static_folder=str(ROOT_DIR / "static"),
    )
    app.config.from_object(Config)
    if config_object is not None:
        if isinstance(config_object, dict):
            app.config.from_mapping(config_object)
        else:
            app.config.from_object(config_object)

    database.init_app(app)
    security.init_app(app, user_loader=user_loader)
    errors.register_error_handlers(app)
    app.add_url_rule("/", endpoint="home_page", view_func=home_page)
    app.register_blueprint(auth_bp)
    app.register_blueprint(admin_bp)
    app.register_blueprint(recipes_bp)
    return app
