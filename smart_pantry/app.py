"""Flask application factory for the Recipe and Smart Pantry Platform."""

from __future__ import annotations

from pathlib import Path

from flask import Flask

from smart_pantry.config import Config
from smart_pantry.controllers.admin import admin_bp
from smart_pantry.controllers.auth import auth_bp
from smart_pantry.controllers.consumption import consumption_bp, reports_bp
from smart_pantry.controllers.feed import feed_bp
from smart_pantry.controllers.ingredients import ingredients_bp
from smart_pantry.controllers.main import home_page
from smart_pantry.controllers.pantry import pantry_bp
from smart_pantry.controllers.recipes import recipes_bp
from smart_pantry.controllers.shopping import shopping_bp, shortage_bp
from smart_pantry.controllers.social import social_bp
from smart_pantry.core import database, errors, security


ROOT_DIR = Path(__file__).resolve().parent.parent


def create_app(
    config_object=None,
    *,
    user_loader=None,
    catalog_service=None,
    pantry_service=None,
):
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
    if catalog_service is not None:
        app.extensions["catalog_service"] = catalog_service
    if pantry_service is not None:
        app.extensions["pantry_service"] = pantry_service
    app.add_url_rule("/", endpoint="home_page", view_func=home_page)
    app.register_blueprint(auth_bp)
    app.register_blueprint(admin_bp)
    app.register_blueprint(ingredients_bp)
    app.register_blueprint(pantry_bp)
    app.register_blueprint(recipes_bp)
    app.register_blueprint(shopping_bp)
    app.register_blueprint(shortage_bp)
    app.register_blueprint(feed_bp)
    app.register_blueprint(consumption_bp)
    app.register_blueprint(reports_bp)
    app.register_blueprint(social_bp)
    return app
