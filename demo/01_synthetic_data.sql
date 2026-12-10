-- DEMO 1/2: creates the tables and the synthetic data.
-- Drops and recreates only the shopping_demo database.
-- No other database is touched. You can run it as often as you like.
-- All people are fictional. These users cannot log in to the site.

DROP DATABASE IF EXISTS shopping_demo;
CREATE DATABASE shopping_demo CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;
USE shopping_demo;

-- ========== A. Tables (same as migrations/001) ==========

-- Recipe and Smart Pantry Platform
-- Initial MySQL 8 / InnoDB schema: 14 domain tables.

CREATE TABLE Users (
    user_id BINARY(16) NOT NULL,
    full_name VARCHAR(60) NOT NULL,
    normalized_email VARCHAR(254) CHARACTER SET utf8mb4 COLLATE utf8mb4_bin NOT NULL,
    password_hash VARCHAR(255) NOT NULL,
    role ENUM('member', 'admin') NOT NULL DEFAULT 'member',
    is_active TINYINT UNSIGNED NOT NULL DEFAULT 1,
    token_version INT UNSIGNED NOT NULL DEFAULT 0,
    created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    updated_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6)
        ON UPDATE CURRENT_TIMESTAMP(6),
    PRIMARY KEY (user_id),
    CONSTRAINT uq_users_normalized_email UNIQUE (normalized_email),
    CONSTRAINT chk_users_full_name_nonblank CHECK (CHAR_LENGTH(TRIM(full_name)) > 0),
    CONSTRAINT chk_users_email_nonblank CHECK (CHAR_LENGTH(TRIM(normalized_email)) > 0),
    CONSTRAINT chk_users_is_active CHECK (is_active IN (0, 1))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE Units (
    unit_id INT UNSIGNED NOT NULL AUTO_INCREMENT,
    symbol VARCHAR(12) NOT NULL,
    full_name VARCHAR(60) NOT NULL,
    measurement_type ENUM('mass', 'volume', 'count') NOT NULL,
    base_multiplier DECIMAL(12,6) NOT NULL,
    PRIMARY KEY (unit_id),
    CONSTRAINT uq_units_symbol UNIQUE (symbol),
    CONSTRAINT uq_units_full_name UNIQUE (full_name),
    CONSTRAINT chk_units_symbol_nonblank CHECK (CHAR_LENGTH(TRIM(symbol)) > 0),
    CONSTRAINT chk_units_full_name_nonblank CHECK (CHAR_LENGTH(TRIM(full_name)) > 0),
    CONSTRAINT chk_units_base_multiplier CHECK (base_multiplier > 0)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE DietaryTags (
    tag_id INT UNSIGNED NOT NULL AUTO_INCREMENT,
    name VARCHAR(80) NOT NULL,
    PRIMARY KEY (tag_id),
    CONSTRAINT uq_dietary_tags_name UNIQUE (name),
    CONSTRAINT chk_dietary_tags_name_nonblank CHECK (CHAR_LENGTH(TRIM(name)) > 0)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE UserPreferences (
    user_id BINARY(16) NOT NULL,
    expiry_alert_days SMALLINT UNSIGNED NOT NULL DEFAULT 7,
    preferred_sort_order ENUM('expiry', 'title', 'prep_time') NOT NULL DEFAULT 'expiry',
    updated_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6)
        ON UPDATE CURRENT_TIMESTAMP(6),
    PRIMARY KEY (user_id),
    CONSTRAINT chk_user_preferences_expiry_days CHECK (expiry_alert_days <= 365),
    CONSTRAINT fk_user_preferences_user FOREIGN KEY (user_id)
        REFERENCES Users (user_id) ON UPDATE RESTRICT ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE Ingredients (
    ingredient_id INT UNSIGNED NOT NULL AUTO_INCREMENT,
    name VARCHAR(120) NOT NULL,
    category VARCHAR(60) NOT NULL,
    default_unit_id INT UNSIGNED NOT NULL,
    created_by BINARY(16) NULL,
    PRIMARY KEY (ingredient_id),
    CONSTRAINT uq_ingredients_name UNIQUE (name),
    CONSTRAINT chk_ingredients_name_nonblank CHECK (CHAR_LENGTH(TRIM(name)) > 0),
    CONSTRAINT chk_ingredients_category_nonblank CHECK (CHAR_LENGTH(TRIM(category)) > 0),
    CONSTRAINT fk_ingredients_default_unit FOREIGN KEY (default_unit_id)
        REFERENCES Units (unit_id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    CONSTRAINT fk_ingredients_creator FOREIGN KEY (created_by)
        REFERENCES Users (user_id) ON UPDATE RESTRICT ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE PantryItems (
    pantry_item_id INT UNSIGNED NOT NULL AUTO_INCREMENT,
    user_id BINARY(16) NOT NULL,
    ingredient_id INT UNSIGNED NOT NULL,
    unit_id INT UNSIGNED NOT NULL,
    initial_quantity DECIMAL(14,6) NOT NULL,
    remaining_quantity DECIMAL(14,6) NOT NULL,
    storage_location VARCHAR(60) NOT NULL,
    expiration_date DATE NULL,
    created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    updated_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6)
        ON UPDATE CURRENT_TIMESTAMP(6),
    PRIMARY KEY (pantry_item_id),
    INDEX idx_pantry_user_expiration (user_id, expiration_date),
    INDEX idx_pantry_user_ingredient (user_id, ingredient_id),
    INDEX idx_pantry_ingredient (ingredient_id),
    INDEX idx_pantry_unit (unit_id),
    CONSTRAINT chk_pantry_initial_quantity CHECK (initial_quantity > 0),
    CONSTRAINT chk_pantry_remaining_quantity CHECK (
        remaining_quantity >= 0 AND remaining_quantity <= initial_quantity
    ),
    CONSTRAINT chk_pantry_location_nonblank CHECK (
        CHAR_LENGTH(TRIM(storage_location)) > 0
    ),
    CONSTRAINT fk_pantry_user FOREIGN KEY (user_id)
        REFERENCES Users (user_id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    CONSTRAINT fk_pantry_ingredient FOREIGN KEY (ingredient_id)
        REFERENCES Ingredients (ingredient_id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    CONSTRAINT fk_pantry_unit FOREIGN KEY (unit_id)
        REFERENCES Units (unit_id) ON UPDATE RESTRICT ON DELETE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE Recipes (
    recipe_id INT UNSIGNED NOT NULL AUTO_INCREMENT,
    author_id BINARY(16) NOT NULL,
    title VARCHAR(160) NOT NULL,
    instructions TEXT NULL,
    base_servings SMALLINT UNSIGNED NOT NULL,
    prep_time_in_minutes SMALLINT UNSIGNED NULL,
    status ENUM('draft', 'published') NOT NULL DEFAULT 'draft',
    moderation_reason VARCHAR(500) NULL,
    created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    updated_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6)
        ON UPDATE CURRENT_TIMESTAMP(6),
    PRIMARY KEY (recipe_id),
    INDEX idx_recipes_status_prep_time (status, prep_time_in_minutes),
    INDEX idx_recipes_author (author_id),
    CONSTRAINT chk_recipes_title_nonblank CHECK (CHAR_LENGTH(TRIM(title)) > 0),
    CONSTRAINT chk_recipes_base_servings CHECK (base_servings > 0),
    CONSTRAINT chk_recipes_prep_time CHECK (
        prep_time_in_minutes IS NULL OR prep_time_in_minutes > 0
    ),
    CONSTRAINT chk_recipes_published_instructions CHECK (
        status = 'draft'
        OR (instructions IS NOT NULL AND CHAR_LENGTH(TRIM(instructions)) > 0)
    ),
    CONSTRAINT fk_recipes_author FOREIGN KEY (author_id)
        REFERENCES Users (user_id) ON UPDATE RESTRICT ON DELETE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE ShoppingLists (
    list_id INT UNSIGNED NOT NULL AUTO_INCREMENT,
    user_id BINARY(16) NOT NULL,
    title VARCHAR(120) NOT NULL,
    status ENUM('open', 'archived') NOT NULL DEFAULT 'open',
    created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    PRIMARY KEY (list_id),
    INDEX idx_shopping_lists_user_status (user_id, status),
    CONSTRAINT chk_shopping_lists_title_nonblank CHECK (CHAR_LENGTH(TRIM(title)) > 0),
    CONSTRAINT fk_shopping_lists_user FOREIGN KEY (user_id)
        REFERENCES Users (user_id) ON UPDATE RESTRICT ON DELETE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE ConsumptionEvents (
    event_id INT UNSIGNED NOT NULL AUTO_INCREMENT,
    user_id BINARY(16) NOT NULL,
    recipe_id INT UNSIGNED NULL,
    event_type ENUM('cooking', 'direct') NOT NULL,
    servings_cooked SMALLINT UNSIGNED NULL,
    consumed_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    PRIMARY KEY (event_id),
    INDEX idx_consumption_user_date (user_id, consumed_at),
    INDEX idx_consumption_recipe (recipe_id),
    CONSTRAINT chk_consumption_event_shape CHECK (
        (event_type = 'cooking' AND servings_cooked IS NOT NULL AND servings_cooked > 0)
        OR
        (event_type = 'direct' AND servings_cooked IS NULL)
    ),
    CONSTRAINT fk_consumption_events_user FOREIGN KEY (user_id)
        REFERENCES Users (user_id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    CONSTRAINT fk_consumption_events_recipe FOREIGN KEY (recipe_id)
        REFERENCES Recipes (recipe_id) ON UPDATE RESTRICT ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE RecipeIngredients (
    recipe_id INT UNSIGNED NOT NULL,
    ingredient_id INT UNSIGNED NOT NULL,
    unit_id INT UNSIGNED NOT NULL,
    required_quantity DECIMAL(14,6) NOT NULL,
    preparation_note VARCHAR(255) NULL,
    PRIMARY KEY (recipe_id, ingredient_id),
    INDEX idx_recipe_ingredients_ingredient (ingredient_id),
    INDEX idx_recipe_ingredients_unit (unit_id),
    CONSTRAINT chk_recipe_ingredients_quantity CHECK (required_quantity > 0),
    CONSTRAINT fk_recipe_ingredients_recipe FOREIGN KEY (recipe_id)
        REFERENCES Recipes (recipe_id) ON UPDATE RESTRICT ON DELETE CASCADE,
    CONSTRAINT fk_recipe_ingredients_ingredient FOREIGN KEY (ingredient_id)
        REFERENCES Ingredients (ingredient_id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    CONSTRAINT fk_recipe_ingredients_unit FOREIGN KEY (unit_id)
        REFERENCES Units (unit_id) ON UPDATE RESTRICT ON DELETE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE ShoppingListItems (
    list_id INT UNSIGNED NOT NULL,
    ingredient_id INT UNSIGNED NOT NULL,
    unit_id INT UNSIGNED NOT NULL,
    quantity DECIMAL(14,6) NOT NULL,
    is_purchased TINYINT UNSIGNED NOT NULL DEFAULT 0,
    purchased_pantry_item_id INT UNSIGNED NULL,
    PRIMARY KEY (list_id, ingredient_id),
    INDEX idx_shopping_items_ingredient (ingredient_id),
    INDEX idx_shopping_items_unit (unit_id),
    CONSTRAINT uq_shopping_items_pantry_lot UNIQUE (purchased_pantry_item_id),
    CONSTRAINT chk_shopping_items_quantity CHECK (quantity > 0),
    CONSTRAINT chk_shopping_items_is_purchased CHECK (is_purchased IN (0, 1)),
    CONSTRAINT chk_shopping_items_confirmation CHECK (
        purchased_pantry_item_id IS NULL OR is_purchased = 1
    ),
    CONSTRAINT fk_shopping_items_list FOREIGN KEY (list_id)
        REFERENCES ShoppingLists (list_id) ON UPDATE RESTRICT ON DELETE CASCADE,
    CONSTRAINT fk_shopping_items_ingredient FOREIGN KEY (ingredient_id)
        REFERENCES Ingredients (ingredient_id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    CONSTRAINT fk_shopping_items_unit FOREIGN KEY (unit_id)
        REFERENCES Units (unit_id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    CONSTRAINT fk_shopping_items_pantry_lot FOREIGN KEY (purchased_pantry_item_id)
        REFERENCES PantryItems (pantry_item_id) ON UPDATE RESTRICT ON DELETE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE ConsumptionItems (
    event_id INT UNSIGNED NOT NULL,
    pantry_item_id INT UNSIGNED NOT NULL,
    quantity_deducted DECIMAL(14,6) NOT NULL,
    PRIMARY KEY (event_id, pantry_item_id),
    INDEX idx_consumption_items_pantry_lot (pantry_item_id),
    CONSTRAINT chk_consumption_items_quantity CHECK (quantity_deducted > 0),
    CONSTRAINT fk_consumption_items_event FOREIGN KEY (event_id)
        REFERENCES ConsumptionEvents (event_id) ON UPDATE RESTRICT ON DELETE CASCADE,
    CONSTRAINT fk_consumption_items_pantry_lot FOREIGN KEY (pantry_item_id)
        REFERENCES PantryItems (pantry_item_id) ON UPDATE RESTRICT ON DELETE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE UserDietaryTags (
    user_id BINARY(16) NOT NULL,
    tag_id INT UNSIGNED NOT NULL,
    PRIMARY KEY (user_id, tag_id),
    INDEX idx_user_dietary_tags_tag (tag_id),
    CONSTRAINT fk_user_dietary_tags_user FOREIGN KEY (user_id)
        REFERENCES Users (user_id) ON UPDATE RESTRICT ON DELETE CASCADE,
    CONSTRAINT fk_user_dietary_tags_tag FOREIGN KEY (tag_id)
        REFERENCES DietaryTags (tag_id) ON UPDATE RESTRICT ON DELETE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE RecipeDietaryTags (
    recipe_id INT UNSIGNED NOT NULL,
    tag_id INT UNSIGNED NOT NULL,
    PRIMARY KEY (recipe_id, tag_id),
    INDEX idx_recipe_dietary_tags_tag (tag_id),
    CONSTRAINT fk_recipe_dietary_tags_recipe FOREIGN KEY (recipe_id)
        REFERENCES Recipes (recipe_id) ON UPDATE RESTRICT ON DELETE CASCADE,
    CONSTRAINT fk_recipe_dietary_tags_tag FOREIGN KEY (tag_id)
        REFERENCES DietaryTags (tag_id) ON UPDATE RESTRICT ON DELETE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;


-- ========== B. Units, tags, ingredients (same as migrations/002) ==========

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


-- ========== C. Synthetic data ==========

SET @deniz = UUID_TO_BIN('01900000-0000-7000-8000-000000000001');
SET @ekin  = UUID_TO_BIN('01900000-0000-7000-8000-000000000002');

INSERT INTO Users (user_id, full_name, normalized_email, password_hash) VALUES
    (@deniz, 'Deniz Demo', 'deniz@demo.test', 'not-a-real-hash'),
    (@ekin,  'Ekin Demo',  'ekin@demo.test',  'not-a-real-hash');

INSERT INTO UserPreferences (user_id) VALUES (@deniz), (@ekin);

-- Deniz is vegan (tag 1). Ekin has not chosen any tag.
INSERT INTO UserDietaryTags (user_id, tag_id) VALUES (@deniz, 1);

INSERT INTO Recipes (recipe_id, author_id, title, instructions, base_servings, status) VALUES
    (1, @ekin,  'Lentil Soup',       'Boil and blend.',  4, 'published'),
    (2, @ekin,  'Tomato Pasta',      'Boil and mix.',    2, 'published'),
    (3, @ekin,  'Omelette',          'Whisk and fry.',   2, 'published'),
    (4, @deniz, 'Apple Salad',       NULL,               2, 'draft'),      -- Deniz's draft
    (5, @ekin,  'Secret Rice',       NULL,               2, 'draft'),      -- Ekin's draft: Deniz cannot see it
    (6, @ekin,  'Wrong Unit Recipe', 'Has a bad unit.',  2, 'published'),  -- milk is given in grams
    (7, @ekin,  'Empty Recipe',      'No ingredients.',  2, 'published');  -- has no ingredients

INSERT INTO RecipeIngredients (recipe_id, ingredient_id, unit_id, required_quantity) VALUES
    (1, 12, 2, 0.4), (1, 15, 1, 150), (1, 25, 5, 1), (1, 6, 7, 2), (1, 5, 1, 10),
    (2,  2, 1, 200), (2, 14, 1, 300), (2, 6, 7, 1), (2, 16, 1, 10),
    (3,  9, 10, 0.5), (3, 8, 1, 20), (3, 7, 8, 0.2),
    (4, 20, 1, 300), (4, 22, 1, 50),
    (5,  1, 1, 200),
    (6,  7, 1, 100);

INSERT INTO RecipeDietaryTags (recipe_id, tag_id) VALUES
    (1, 1), (1, 2), (2, 1), (2, 2), (3, 2), (4, 1);

INSERT INTO PantryItems
    (pantry_item_id, user_id, ingredient_id, unit_id, initial_quantity,
     remaining_quantity, storage_location, expiration_date) VALUES
    ( 1, @deniz, 12, 1, 150,  150, 'Cupboard', CURDATE() + INTERVAL 30 DAY),  -- lentils 150 g
    ( 2, @deniz, 12, 2, 0.1,  0.1, 'Cupboard', CURDATE() + INTERVAL 10 DAY),  -- lentils 0.1 kg: 250 g in total
    ( 3, @deniz, 15, 1, 500,  500, 'Fridge',   CURDATE() - INTERVAL 2 DAY),   -- expired onion: not counted
    ( 4, @deniz, 15, 1, 100,  100, 'Fridge',   CURDATE()),                    -- expires today: counted
    ( 5, @deniz, 25, 5, 2,    2,   'Counter',  NULL),                         -- no expiry date: counted
    ( 6, @deniz,  6, 4, 250,  20,  'Cupboard', CURDATE() + INTERVAL 90 DAY),  -- 20 ml of olive oil left
    ( 7, @deniz,  5, 1, 50,   0,   'Cupboard', NULL),                         -- salt is used up: 0
    ( 8, @deniz,  2, 1, 500,  500, 'Cupboard', CURDATE() + INTERVAL 200 DAY), -- enough pasta
    ( 9, @deniz,  9, 9, 4,    4,   'Fridge',   CURDATE() + INTERVAL 7 DAY),   -- 4 eggs
    (10, @ekin,  12, 2, 5,    5,   'Cupboard', CURDATE() + INTERVAL 60 DAY),  -- Ekin's lentils: not counted for Deniz
    (11, @deniz,  3, 2, 1,    1,   'Cupboard', CURDATE() + INTERVAL 120 DAY), -- flour bought from a list
    (12, @deniz,  1, 2, 2,    1.5, 'Cupboard', CURDATE() + INTERVAL 150 DAY), -- rice bought from a list
    (13, @ekin,   7, 5, 1,    1,   'Fridge',   CURDATE() + INTERVAL 5 DAY);   -- milk bought from Ekin's list

INSERT INTO ShoppingLists (list_id, user_id, title, status, created_at) VALUES
    (1, @deniz, 'Weekly shop',  'open',     NOW(6) - INTERVAL 3 DAY),
    (2, @deniz, 'Weekend',      'open',     NOW(6) - INTERVAL 2 DAY),
    (3, @deniz, 'Empty list',   'open',     NOW(6) - INTERVAL 1 DAY),
    (4, @deniz, 'Last month',   'archived', NOW(6) - INTERVAL 30 DAY),
    (5, @ekin,  'Party',        'open',     NOW(6) - INTERVAL 1 DAY);

INSERT INTO ShoppingListItems
    (list_id, ingredient_id, unit_id, quantity, is_purchased, purchased_pantry_item_id) VALUES
    (1,  1, 2, 1,   0, NULL),  -- rice: to buy
    (1,  3, 2, 1,   1, 11),    -- flour: bought and put in the pantry
    (1,  7, 4, 500, 1, NULL),  -- milk: bought, not yet put in the pantry
    (1, 14, 1, 400, 0, NULL),  -- tomato: to buy
    (2, 20, 2, 1,   0, NULL),
    (2, 21, 1, 600, 0, NULL),
    (4,  1, 2, 2,   1, 12),
    (4,  5, 1, 250, 1, NULL),
    (5,  7, 5, 1,   1, 13),
    (5,  9, 10, 1,  0, NULL);

-- Check: 2 users, 7 recipes, 13 pantry items, 5 lists, 10 list items
SELECT (SELECT COUNT(*) FROM Users)             AS users,
       (SELECT COUNT(*) FROM Recipes)           AS recipes,
       (SELECT COUNT(*) FROM PantryItems)       AS pantry_items,
       (SELECT COUNT(*) FROM ShoppingLists)     AS lists,
       (SELECT COUNT(*) FROM ShoppingListItems) AS list_items;
