-- Milestone 3+ / 008: enriched catalog, pantry lineage & split lots,
-- and recipe remix/cook-time/moderation metadata (docs/er_diagram.md).

ALTER TABLE Units
    ADD COLUMN symbol_plural VARCHAR(16) NULL AFTER symbol,
    ADD COLUMN is_base_unit TINYINT UNSIGNED NOT NULL DEFAULT 0 AFTER base_multiplier,
    ADD COLUMN is_active TINYINT UNSIGNED NOT NULL DEFAULT 1 AFTER is_base_unit,
    ADD COLUMN precision_scale TINYINT UNSIGNED NOT NULL DEFAULT 2 AFTER is_active,
    ADD COLUMN display_order SMALLINT UNSIGNED NOT NULL DEFAULT 0 AFTER precision_scale,
    ADD COLUMN notes VARCHAR(255) NULL AFTER display_order,
    ADD COLUMN base_dimension_key VARCHAR(20) GENERATED ALWAYS AS (
        IF(is_base_unit = 1, measurement_type, NULL)
    ) VIRTUAL AFTER notes,
    ADD COLUMN created_by BINARY(16) NULL AFTER base_dimension_key,
    ADD COLUMN updated_by BINARY(16) NULL AFTER created_by,
    ADD COLUMN created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) AFTER updated_by,
    ADD COLUMN updated_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6)
        ON UPDATE CURRENT_TIMESTAMP(6) AFTER created_at,
    ADD CONSTRAINT uq_units_base_dimension UNIQUE (base_dimension_key),
    ADD CONSTRAINT chk_units_is_base CHECK (is_base_unit IN (0, 1)),
    ADD CONSTRAINT chk_units_is_active CHECK (is_active IN (0, 1)),
    ADD INDEX idx_units_created_by (created_by),
    ADD INDEX idx_units_updated_by (updated_by),
    ADD CONSTRAINT fk_units_created_by FOREIGN KEY (created_by)
        REFERENCES Users (user_id) ON UPDATE RESTRICT ON DELETE SET NULL,
    ADD CONSTRAINT fk_units_updated_by FOREIGN KEY (updated_by)
        REFERENCES Users (user_id) ON UPDATE RESTRICT ON DELETE SET NULL;

UPDATE Units
SET is_base_unit = 1
WHERE base_multiplier = 1.000000;

ALTER TABLE Ingredients
    ADD COLUMN parent_ingredient_id INT UNSIGNED NULL AFTER ingredient_id,
    ADD COLUMN description TEXT NULL AFTER default_unit_id,
    ADD COLUMN barcode VARCHAR(64) NULL AFTER description,
    ADD COLUMN brand VARCHAR(120) NULL AFTER barcode,
    ADD COLUMN default_storage_type ENUM('pantry', 'fridge', 'freezer', 'counter') NULL AFTER brand,
    ADD COLUMN default_shelf_life_days SMALLINT UNSIGNED NULL AFTER default_storage_type,
    ADD COLUMN is_perishable TINYINT UNSIGNED NOT NULL DEFAULT 0 AFTER default_shelf_life_days,
    ADD COLUMN is_verified TINYINT UNSIGNED NOT NULL DEFAULT 0 AFTER is_perishable,
    ADD COLUMN status ENUM('active', 'deprecated') NOT NULL DEFAULT 'active' AFTER is_verified,
    ADD COLUMN image_url VARCHAR(255) NULL AFTER status,
    ADD COLUMN calories_kcal DECIMAL(10,2) NULL AFTER image_url,
    ADD COLUMN protein_g DECIMAL(10,2) NULL AFTER calories_kcal,
    ADD COLUMN carbohydrate_g DECIMAL(10,2) NULL AFTER protein_g,
    ADD COLUMN fat_g DECIMAL(10,2) NULL AFTER carbohydrate_g,
    ADD COLUMN fiber_g DECIMAL(10,2) NULL AFTER fat_g,
    ADD COLUMN sugar_g DECIMAL(10,2) NULL AFTER fiber_g,
    ADD COLUMN sodium_mg DECIMAL(10,2) NULL AFTER sugar_g,
    ADD COLUMN saturated_fat_g DECIMAL(10,2) NULL AFTER sodium_mg,
    ADD COLUMN cholesterol_mg DECIMAL(10,2) NULL AFTER saturated_fat_g,
    ADD COLUMN nutrition_basis_quantity DECIMAL(10,2) NULL AFTER cholesterol_mg,
    ADD COLUMN updated_by BINARY(16) NULL AFTER created_by,
    ADD COLUMN verified_by BINARY(16) NULL AFTER updated_by,
    ADD COLUMN verified_at DATETIME(6) NULL AFTER verified_by,
    ADD COLUMN created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) AFTER verified_at,
    ADD COLUMN updated_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6)
        ON UPDATE CURRENT_TIMESTAMP(6) AFTER created_at,
    ADD CONSTRAINT uq_ingredients_barcode UNIQUE (barcode),
    ADD CONSTRAINT chk_ingredients_is_perishable CHECK (is_perishable IN (0, 1)),
    ADD CONSTRAINT chk_ingredients_is_verified CHECK (is_verified IN (0, 1)),
    ADD INDEX idx_ingredients_parent (parent_ingredient_id),
    ADD INDEX idx_ingredients_updated_by (updated_by),
    ADD INDEX idx_ingredients_verified_by (verified_by),
    ADD CONSTRAINT fk_ingredients_parent FOREIGN KEY (parent_ingredient_id)
        REFERENCES Ingredients (ingredient_id) ON UPDATE RESTRICT ON DELETE SET NULL,
    ADD CONSTRAINT fk_ingredients_updated_by FOREIGN KEY (updated_by)
        REFERENCES Users (user_id) ON UPDATE RESTRICT ON DELETE SET NULL,
    ADD CONSTRAINT fk_ingredients_verified_by FOREIGN KEY (verified_by)
        REFERENCES Users (user_id) ON UPDATE RESTRICT ON DELETE SET NULL;

ALTER TABLE PantryItems
    ADD COLUMN parent_pantry_item_id INT UNSIGNED NULL AFTER unit_id,
    ADD COLUMN source_recipe_id INT UNSIGNED NULL AFTER parent_pantry_item_id,
    ADD COLUMN lot_code VARCHAR(64) NULL AFTER source_recipe_id,
    ADD COLUMN barcode VARCHAR(64) NULL AFTER lot_code,
    ADD COLUMN brand VARCHAR(120) NULL AFTER barcode,
    ADD COLUMN fill_ratio DECIMAL(7,6) GENERATED ALWAYS AS (
        IF(initial_quantity > 0, remaining_quantity / initial_quantity, 0)
    ) VIRTUAL AFTER remaining_quantity,
    ADD COLUMN storage_location_type ENUM('pantry', 'fridge', 'freezer', 'counter') NULL AFTER storage_location,
    ADD COLUMN purchase_date DATE NULL AFTER storage_location_type,
    ADD COLUMN opened_at DATETIME(6) NULL AFTER purchase_date,
    ADD COLUMN acquisition_type ENUM('purchased', 'leftover', 'gift', 'homemade', 'split')
        NOT NULL DEFAULT 'purchased' AFTER expiration_date,
    ADD COLUMN condition_state ENUM('unopened', 'opened', 'frozen', 'cooked')
        NOT NULL DEFAULT 'unopened' AFTER acquisition_type,
    ADD COLUMN quality_grade VARCHAR(30) NULL AFTER condition_state,
    ADD COLUMN is_archived TINYINT UNSIGNED NOT NULL DEFAULT 0 AFTER quality_grade,
    ADD COLUMN unit_cost DECIMAL(10,2) NULL AFTER is_archived,
    ADD COLUMN currency CHAR(3) NULL AFTER unit_cost,
    ADD COLUMN purchased_from VARCHAR(120) NULL AFTER currency,
    ADD COLUMN notes TEXT NULL AFTER purchased_from,
    ADD COLUMN last_checked_at DATETIME(6) NULL AFTER notes,
    ADD COLUMN last_checked_by BINARY(16) NULL AFTER last_checked_at,
    ADD CONSTRAINT uq_pantry_user_lot_code UNIQUE (user_id, lot_code),
    ADD CONSTRAINT chk_pantry_is_archived CHECK (is_archived IN (0, 1)),
    ADD CONSTRAINT chk_pantry_unit_cost CHECK (unit_cost IS NULL OR unit_cost >= 0),
    ADD INDEX idx_pantry_parent (parent_pantry_item_id),
    ADD INDEX idx_pantry_source_recipe (source_recipe_id),
    ADD INDEX idx_pantry_last_checked_by (last_checked_by),
    ADD CONSTRAINT fk_pantry_parent FOREIGN KEY (parent_pantry_item_id)
        REFERENCES PantryItems (pantry_item_id) ON UPDATE RESTRICT ON DELETE SET NULL,
    ADD CONSTRAINT fk_pantry_source_recipe FOREIGN KEY (source_recipe_id)
        REFERENCES Recipes (recipe_id) ON UPDATE RESTRICT ON DELETE SET NULL,
    ADD CONSTRAINT fk_pantry_last_checked_by FOREIGN KEY (last_checked_by)
        REFERENCES Users (user_id) ON UPDATE RESTRICT ON DELETE SET NULL;

ALTER TABLE Recipes
    ADD COLUMN parent_recipe_id INT UNSIGNED NULL AFTER author_id,
    ADD COLUMN slug VARCHAR(180) NULL AFTER title,
    ADD COLUMN cover_image_url VARCHAR(255) NULL AFTER slug,
    ADD COLUMN cook_time_in_minutes SMALLINT UNSIGNED NULL AFTER prep_time_in_minutes,
    ADD COLUMN moderated_by BINARY(16) NULL AFTER status,
    ADD COLUMN moderated_at DATETIME(6) NULL AFTER moderation_reason,
    ADD CONSTRAINT uq_recipes_slug UNIQUE (slug),
    ADD CONSTRAINT chk_recipes_cook_time CHECK (
        cook_time_in_minutes IS NULL OR cook_time_in_minutes > 0
    ),
    ADD INDEX idx_recipes_parent (parent_recipe_id),
    ADD INDEX idx_recipes_moderated_by (moderated_by),
    ADD CONSTRAINT fk_recipes_parent FOREIGN KEY (parent_recipe_id)
        REFERENCES Recipes (recipe_id) ON UPDATE RESTRICT ON DELETE SET NULL,
    ADD CONSTRAINT fk_recipes_moderated_by FOREIGN KEY (moderated_by)
        REFERENCES Users (user_id) ON UPDATE RESTRICT ON DELETE SET NULL;
