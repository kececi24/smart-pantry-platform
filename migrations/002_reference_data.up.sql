-- Stable lookup/reference data. The later functional generator adds fictional
-- users, recipes, pantry lots, lists, and consumption events.

INSERT INTO Units (unit_id, symbol, full_name, measurement_type, base_multiplier) VALUES
    (1, 'g', 'gram', 'mass', 1.000000),
    (2, 'kg', 'kilogram', 'mass', 1000.000000),
    (3, 'mg', 'milligram', 'mass', 0.001000),
    (4, 'ml', 'milliliter', 'volume', 1.000000),
    (5, 'l', 'liter', 'volume', 1000.000000),
    (6, 'tsp', 'teaspoon', 'volume', 5.000000),
    (7, 'tbsp', 'tablespoon', 'volume', 15.000000),
    (8, 'cup', 'metric cup', 'volume', 250.000000),
    (9, 'pc', 'piece', 'count', 1.000000),
    (10, 'dozen', 'dozen', 'count', 12.000000);

INSERT INTO DietaryTags (tag_id, name) VALUES
    (1, 'Vegan'),
    (2, 'Vegetarian'),
    (3, 'Gluten-Free'),
    (4, 'Dairy-Free'),
    (5, 'Nut-Free'),
    (6, 'Egg-Free');

INSERT INTO Ingredients (ingredient_id, name, category, default_unit_id, created_by) VALUES
    (1, 'Rice', 'Grains', 1, NULL),
    (2, 'Pasta', 'Grains', 1, NULL),
    (3, 'Flour', 'Baking', 1, NULL),
    (4, 'Sugar', 'Baking', 1, NULL),
    (5, 'Salt', 'Seasoning', 1, NULL),
    (6, 'Olive Oil', 'Oils', 4, NULL),
    (7, 'Milk', 'Dairy', 4, NULL),
    (8, 'Butter', 'Dairy', 1, NULL),
    (9, 'Egg', 'Protein', 9, NULL),
    (10, 'Chicken Breast', 'Protein', 1, NULL),
    (11, 'Ground Beef', 'Protein', 1, NULL),
    (12, 'Red Lentils', 'Legumes', 1, NULL),
    (13, 'Chickpeas', 'Legumes', 1, NULL),
    (14, 'Tomato', 'Vegetables', 1, NULL),
    (15, 'Onion', 'Vegetables', 1, NULL),
    (16, 'Garlic', 'Vegetables', 1, NULL),
    (17, 'Potato', 'Vegetables', 1, NULL),
    (18, 'Carrot', 'Vegetables', 1, NULL),
    (19, 'Spinach', 'Vegetables', 1, NULL),
    (20, 'Apple', 'Fruit', 1, NULL),
    (21, 'Banana', 'Fruit', 1, NULL),
    (22, 'Lemon', 'Fruit', 1, NULL),
    (23, 'Black Pepper', 'Seasoning', 1, NULL),
    (24, 'Cumin', 'Seasoning', 1, NULL),
    (25, 'Water', 'Other', 4, NULL);

