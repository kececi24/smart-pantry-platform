"""Curated reference data and canonical ingredient catalog (WBS-2.2 & WBS-2.3).

IDs 1..10 for Units, 1..6 for DietaryTags, and 1..25 for Ingredients intentionally
match migrations/002_reference_data.up.sql so seeding layers cleanly on top of
the applied schema migrations without modifying shared migration files.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal


@dataclass(frozen=True)
class SeedUnitSpec:
    unit_id: int
    symbol: str
    full_name: str
    measurement_type: str
    base_multiplier: Decimal


@dataclass(frozen=True)
class SeedDietaryTagSpec:
    tag_id: int
    name: str


@dataclass(frozen=True)
class SeedIngredientSpec:
    ingredient_id: int
    name: str
    category: str
    default_unit_id: int
    # Dietary suitability flags used by the generator to assign accurate RecipeDietaryTags
    vegan: bool = True
    vegetarian: bool = True
    gluten_free: bool = True
    dairy_free: bool = True
    nut_free: bool = True
    egg_free: bool = True
    soy_free: bool = True
    pescatarian: bool = True


REFERENCE_UNITS: tuple[SeedUnitSpec, ...] = (
    SeedUnitSpec(1, "g", "gram", "mass", Decimal("1.000000")),
    SeedUnitSpec(2, "kg", "kilogram", "mass", Decimal("1000.000000")),
    SeedUnitSpec(3, "mg", "milligram", "mass", Decimal("0.001000")),
    SeedUnitSpec(4, "ml", "milliliter", "volume", Decimal("1.000000")),
    SeedUnitSpec(5, "l", "liter", "volume", Decimal("1000.000000")),
    SeedUnitSpec(6, "tsp", "teaspoon", "volume", Decimal("5.000000")),
    SeedUnitSpec(7, "tbsp", "tablespoon", "volume", Decimal("15.000000")),
    SeedUnitSpec(8, "cup", "metric cup", "volume", Decimal("250.000000")),
    SeedUnitSpec(9, "pc", "piece", "count", Decimal("1.000000")),
    SeedUnitSpec(10, "dozen", "dozen", "count", Decimal("12.000000")),
)

UNITS_BY_ID: dict[int, SeedUnitSpec] = {u.unit_id: u for u in REFERENCE_UNITS}

UNITS_BY_DIMENSION: dict[str, tuple[SeedUnitSpec, ...]] = {
    "mass": tuple(u for u in REFERENCE_UNITS if u.measurement_type == "mass"),
    "volume": tuple(u for u in REFERENCE_UNITS if u.measurement_type == "volume"),
    "count": tuple(u for u in REFERENCE_UNITS if u.measurement_type == "count"),
}

SEED_DIETARY_TAGS: tuple[SeedDietaryTagSpec, ...] = (
    SeedDietaryTagSpec(1, "Vegan"),
    SeedDietaryTagSpec(2, "Vegetarian"),
    SeedDietaryTagSpec(3, "Gluten-Free"),
    SeedDietaryTagSpec(4, "Dairy-Free"),
    SeedDietaryTagSpec(5, "Nut-Free"),
    SeedDietaryTagSpec(6, "Egg-Free"),
    SeedDietaryTagSpec(7, "Soy-Free"),
    SeedDietaryTagSpec(8, "Pescatarian"),
)

STORAGE_LOCATIONS: tuple[str, ...] = (
    "Pantry",
    "Fridge",
    "Freezer",
    "Spice Rack",
    "Counter",
    "Crisper Drawer",
    "Dry Shelf",
)

# 120 curated original grocery ingredients.
# Rows 1..25 mirror migrations/002_reference_data.up.sql exactly.
CURATED_INGREDIENTS: tuple[SeedIngredientSpec, ...] = (
    # --- 1..25: Reference migration ingredients ---
    SeedIngredientSpec(1, "Rice", "Grains", 1),
    SeedIngredientSpec(2, "Pasta", "Grains", 1, gluten_free=False),
    SeedIngredientSpec(3, "Flour", "Baking", 1, gluten_free=False),
    SeedIngredientSpec(4, "Sugar", "Baking", 1),
    SeedIngredientSpec(5, "Salt", "Seasoning", 1),
    SeedIngredientSpec(6, "Olive Oil", "Oils", 4),
    SeedIngredientSpec(7, "Milk", "Dairy", 4, vegan=False, dairy_free=False),
    SeedIngredientSpec(8, "Butter", "Dairy", 1, vegan=False, dairy_free=False),
    SeedIngredientSpec(9, "Egg", "Protein", 9, vegan=False, egg_free=False),
    SeedIngredientSpec(10, "Chicken Breast", "Protein", 1, vegan=False, vegetarian=False, pescatarian=False),
    SeedIngredientSpec(11, "Ground Beef", "Protein", 1, vegan=False, vegetarian=False, pescatarian=False),
    SeedIngredientSpec(12, "Red Lentils", "Legumes", 1),
    SeedIngredientSpec(13, "Chickpeas", "Legumes", 1),
    SeedIngredientSpec(14, "Tomato", "Vegetables", 1),
    SeedIngredientSpec(15, "Onion", "Vegetables", 1),
    SeedIngredientSpec(16, "Garlic", "Vegetables", 1),
    SeedIngredientSpec(17, "Potato", "Vegetables", 1),
    SeedIngredientSpec(18, "Carrot", "Vegetables", 1),
    SeedIngredientSpec(19, "Spinach", "Vegetables", 1),
    SeedIngredientSpec(20, "Apple", "Fruit", 1),
    SeedIngredientSpec(21, "Banana", "Fruit", 1),
    SeedIngredientSpec(22, "Lemon", "Fruit", 1),
    SeedIngredientSpec(23, "Black Pepper", "Seasoning", 1),
    SeedIngredientSpec(24, "Cumin", "Seasoning", 1),
    SeedIngredientSpec(25, "Water", "Other", 4),
    # --- 26..40: Grains & Legumes ---
    SeedIngredientSpec(26, "Rolled Oats", "Grains", 1),
    SeedIngredientSpec(27, "Quinoa", "Grains", 1),
    SeedIngredientSpec(28, "Bulgur", "Grains", 1, gluten_free=False),
    SeedIngredientSpec(29, "Couscous", "Grains", 1, gluten_free=False),
    SeedIngredientSpec(30, "Brown Rice", "Grains", 1),
    SeedIngredientSpec(31, "Barley", "Grains", 1, gluten_free=False),
    SeedIngredientSpec(32, "Cornmeal", "Grains", 1),
    SeedIngredientSpec(33, "Green Lentils", "Legumes", 1),
    SeedIngredientSpec(34, "Black Beans", "Legumes", 1),
    SeedIngredientSpec(35, "Kidney Beans", "Legumes", 1),
    SeedIngredientSpec(36, "White Beans", "Legumes", 1),
    SeedIngredientSpec(37, "Split Peas", "Legumes", 1),
    SeedIngredientSpec(38, "Tortilla Wrap", "Grains", 9, gluten_free=False),
    SeedIngredientSpec(39, "Sourdough Bread", "Grains", 9, gluten_free=False),
    SeedIngredientSpec(40, "Rice Noodles", "Grains", 1),
    # --- 41..55: Vegetables ---
    SeedIngredientSpec(41, "Cucumber", "Vegetables", 1),
    SeedIngredientSpec(42, "Bell Pepper", "Vegetables", 1),
    SeedIngredientSpec(43, "Zucchini", "Vegetables", 1),
    SeedIngredientSpec(44, "Eggplant", "Vegetables", 1),
    SeedIngredientSpec(45, "Broccoli", "Vegetables", 1),
    SeedIngredientSpec(46, "Cauliflower", "Vegetables", 1),
    SeedIngredientSpec(47, "Mushroom", "Vegetables", 1),
    SeedIngredientSpec(48, "Green Beans", "Vegetables", 1),
    SeedIngredientSpec(49, "Sweet Potato", "Vegetables", 1),
    SeedIngredientSpec(50, "Cabbage", "Vegetables", 1),
    SeedIngredientSpec(51, "Celery", "Vegetables", 1),
    SeedIngredientSpec(52, "Leek", "Vegetables", 1),
    SeedIngredientSpec(53, "Fresh Parsley", "Vegetables", 1),
    SeedIngredientSpec(54, "Fresh Cilantro", "Vegetables", 1),
    SeedIngredientSpec(55, "Green Peas", "Vegetables", 1),
    # --- 56..68: Fruit ---
    SeedIngredientSpec(56, "Orange", "Fruit", 9),
    SeedIngredientSpec(57, "Lime", "Fruit", 9),
    SeedIngredientSpec(58, "Strawberry", "Fruit", 1),
    SeedIngredientSpec(59, "Blueberry", "Fruit", 1),
    SeedIngredientSpec(60, "Avocado", "Fruit", 9),
    SeedIngredientSpec(61, "Pear", "Fruit", 9),
    SeedIngredientSpec(62, "Peach", "Fruit", 9),
    SeedIngredientSpec(63, "Raisins", "Fruit", 1),
    SeedIngredientSpec(64, "Dried Apricot", "Fruit", 1),
    SeedIngredientSpec(65, "Dates", "Fruit", 1),
    SeedIngredientSpec(66, "Mango", "Fruit", 9),
    SeedIngredientSpec(67, "Pomegranate", "Fruit", 9),
    SeedIngredientSpec(68, "Cherry Tomato", "Vegetables", 1),
    # --- 69..80: Dairy & Alternatives ---
    SeedIngredientSpec(69, "Greek Yogurt", "Dairy", 1, vegan=False, dairy_free=False),
    SeedIngredientSpec(70, "Cheddar Cheese", "Dairy", 1, vegan=False, dairy_free=False),
    SeedIngredientSpec(71, "Feta Cheese", "Dairy", 1, vegan=False, dairy_free=False),
    SeedIngredientSpec(72, "Mozzarella", "Dairy", 1, vegan=False, dairy_free=False),
    SeedIngredientSpec(73, "Parmesan", "Dairy", 1, vegan=False, dairy_free=False),
    SeedIngredientSpec(74, "Heavy Cream", "Dairy", 4, vegan=False, dairy_free=False),
    SeedIngredientSpec(75, "Cream Cheese", "Dairy", 1, vegan=False, dairy_free=False),
    SeedIngredientSpec(76, "Oat Milk", "Beverages", 4),
    SeedIngredientSpec(77, "Almond Milk", "Beverages", 4, nut_free=False),
    SeedIngredientSpec(78, "Soy Milk", "Beverages", 4, soy_free=False),
    SeedIngredientSpec(79, "Coconut Milk", "Beverages", 4),
    SeedIngredientSpec(80, "Kefir", "Dairy", 4, vegan=False, dairy_free=False),
    # --- 81..92: Proteins ---
    SeedIngredientSpec(81, "Salmon Fillet", "Protein", 1, vegan=False, vegetarian=False, pescatarian=True),
    SeedIngredientSpec(82, "Canned Tuna", "Protein", 1, vegan=False, vegetarian=False, pescatarian=True),
    SeedIngredientSpec(83, "Shrimp", "Protein", 1, vegan=False, vegetarian=False, pescatarian=True),
    SeedIngredientSpec(84, "Turkey Breast", "Protein", 1, vegan=False, vegetarian=False, pescatarian=False),
    SeedIngredientSpec(85, "Lamb Shoulder", "Protein", 1, vegan=False, vegetarian=False, pescatarian=False),
    SeedIngredientSpec(86, "Firm Tofu", "Protein", 1, soy_free=False),
    SeedIngredientSpec(87, "Tempeh", "Protein", 1, soy_free=False),
    SeedIngredientSpec(88, "Sardines", "Protein", 1, vegan=False, vegetarian=False, pescatarian=True),
    SeedIngredientSpec(89, "Cod Fillet", "Protein", 1, vegan=False, vegetarian=False, pescatarian=True),
    SeedIngredientSpec(90, "Chicken Thigh", "Protein", 1, vegan=False, vegetarian=False, pescatarian=False),
    SeedIngredientSpec(91, "Beef Steak", "Protein", 1, vegan=False, vegetarian=False, pescatarian=False),
    SeedIngredientSpec(92, "Edamame", "Legumes", 1, soy_free=False),
    # --- 93..105: Oils, Condiments & Pantry Staples ---
    SeedIngredientSpec(93, "Sunflower Oil", "Oils", 4),
    SeedIngredientSpec(94, "Sesame Oil", "Oils", 4),
    SeedIngredientSpec(95, "Apple Cider Vinegar", "Pantry Staples", 4),
    SeedIngredientSpec(96, "Balsamic Vinegar", "Pantry Staples", 4),
    SeedIngredientSpec(97, "Soy Sauce", "Pantry Staples", 4, gluten_free=False, soy_free=False),
    SeedIngredientSpec(98, "Tomato Paste", "Pantry Staples", 1),
    SeedIngredientSpec(99, "Crushed Tomatoes", "Pantry Staples", 1),
    SeedIngredientSpec(100, "Vegetable Broth", "Pantry Staples", 4),
    SeedIngredientSpec(101, "Chicken Broth", "Pantry Staples", 4, vegan=False, vegetarian=False, pescatarian=False),
    SeedIngredientSpec(102, "Honey", "Baking", 4, vegan=False),
    SeedIngredientSpec(103, "Maple Syrup", "Baking", 4),
    SeedIngredientSpec(104, "Dijon Mustard", "Pantry Staples", 4),
    SeedIngredientSpec(105, "Tahini", "Pantry Staples", 1),
    # --- 106..120: Baking, Nuts & Seasonings ---
    SeedIngredientSpec(106, "Baking Powder", "Baking", 1),
    SeedIngredientSpec(107, "Baking Soda", "Baking", 1),
    SeedIngredientSpec(108, "Cocoa Powder", "Baking", 1),
    SeedIngredientSpec(109, "Vanilla Extract", "Baking", 4),
    SeedIngredientSpec(110, "Dry Yeast", "Baking", 1),
    SeedIngredientSpec(111, "Almonds", "Nuts & Seeds", 1, nut_free=False),
    SeedIngredientSpec(112, "Walnuts", "Nuts & Seeds", 1, nut_free=False),
    SeedIngredientSpec(113, "Peanuts", "Nuts & Seeds", 1, nut_free=False),
    SeedIngredientSpec(114, "Sunflower Seeds", "Nuts & Seeds", 1),
    SeedIngredientSpec(115, "Chia Seeds", "Nuts & Seeds", 1),
    SeedIngredientSpec(116, "Paprika", "Seasoning", 1),
    SeedIngredientSpec(117, "Oregano", "Seasoning", 1),
    SeedIngredientSpec(118, "Thyme", "Seasoning", 1),
    SeedIngredientSpec(119, "Turmeric", "Seasoning", 1),
    SeedIngredientSpec(120, "Cinnamon", "Seasoning", 1),
)

INGREDIENTS_BY_ID: dict[int, SeedIngredientSpec] = {
    item.ingredient_id: item for item in CURATED_INGREDIENTS
}

RECIPE_ADJECTIVES: tuple[str, ...] = (
    "Weeknight",
    "Roasted",
    "Hearty",
    "Mediterranean",
    "Spiced",
    "Creamy",
    "Garlic",
    "Herb",
    "Golden",
    "Simple",
    "Savory",
    "Zesty",
    "Skillet",
    "Rustic",
    "Warm",
    "Garden",
)

RECIPE_DISH_TYPES: tuple[str, ...] = (
    "Bowl",
    "Stew",
    "Soup",
    "Stir-Fry",
    "Bake",
    "Salad",
    "Pilaf",
    "Curry",
    "Skillet",
    "Flatbread",
    "Noodles",
    "Casserole",
    "Medley",
)

PREPARATION_NOTES: tuple[str | None, ...] = (
    None,
    "finely chopped",
    "diced",
    "rinsed and drained",
    "sliced thinly",
    "minced",
    "at room temperature",
    "to taste",
)

MODERATION_REASONS: tuple[str, ...] = (
    "Instructions need clearer cooking temperatures and step ordering before republication.",
    "Ingredient quantities appear disproportionate for the stated base servings.",
    "Please clarify preparation steps and remove placeholder text before resubmitting.",
)
