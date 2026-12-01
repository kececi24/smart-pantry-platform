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

