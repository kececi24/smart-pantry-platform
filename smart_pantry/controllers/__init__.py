"""Flask route controllers and blueprints."""

from smart_pantry.controllers.admin import admin_bp
from smart_pantry.controllers.auth import auth_bp
from smart_pantry.controllers.ingredients import ingredients_bp
from smart_pantry.controllers.main import home_page
from smart_pantry.controllers.pantry import pantry_bp
from smart_pantry.controllers.recipes import recipes_bp
from smart_pantry.controllers.shopping import shopping_bp, shortage_bp

__all__ = [
    "admin_bp",
    "auth_bp",
    "home_page",
    "ingredients_bp",
    "pantry_bp",
    "recipes_bp",
    "shopping_bp",
    "shortage_bp",
]
