"""Flask route controllers and blueprints."""

from smart_pantry.controllers.admin import admin_bp
from smart_pantry.controllers.auth import auth_bp
from smart_pantry.controllers.main import home_page

__all__ = ["admin_bp", "auth_bp", "home_page"]
