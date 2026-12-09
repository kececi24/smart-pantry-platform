"""Handwritten parameterized raw-SQL repositories."""

from smart_pantry.repositories.catalog_repository import (
    IngredientRepository,
    UnitRepository,
)
from smart_pantry.repositories.consumption_repository import ConsumptionRepository
from smart_pantry.repositories.pantry_repository import PantryRepository
from smart_pantry.repositories.preference_repository import PreferenceRepository
from smart_pantry.repositories.recipe_repository import RecipeRepository
from smart_pantry.repositories.shopping_repository import ShoppingRepository
from smart_pantry.repositories.user_repository import UserRepository

__all__ = [
    "ConsumptionRepository",
    "IngredientRepository",
    "PantryRepository",
    "PreferenceRepository",
    "RecipeRepository",
    "ShoppingRepository",
    "UnitRepository",
    "UserRepository",
]
