-- Milestone 3+ / 006: consumption correction audit columns, dietary tag
-- slugs/ownership, and 1NF allergen/dietary normalization (docs/er_diagram.md).

ALTER TABLE ConsumptionEvents
    ADD COLUMN corrected_at DATETIME(6) NULL AFTER consumed_at,
    ADD COLUMN corrected_by BINARY(16) NULL AFTER corrected_at,
    ADD INDEX idx_consumption_corrected_by (corrected_by),
    ADD CONSTRAINT fk_consumption_events_corrected_by FOREIGN KEY (corrected_by)
        REFERENCES Users (user_id) ON UPDATE RESTRICT ON DELETE SET NULL;

ALTER TABLE DietaryTags
    ADD COLUMN slug VARCHAR(100) NULL AFTER name,
    ADD COLUMN created_by BINARY(16) NULL AFTER slug,
    ADD COLUMN created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) AFTER created_by,
    ADD INDEX idx_dietary_tags_creator (created_by),
    ADD CONSTRAINT fk_dietary_tags_creator FOREIGN KEY (created_by)
        REFERENCES Users (user_id) ON UPDATE RESTRICT ON DELETE SET NULL;

UPDATE DietaryTags
SET slug = LOWER(REPLACE(TRIM(name), ' ', '-'))
WHERE slug IS NULL;

ALTER TABLE DietaryTags
    MODIFY COLUMN slug VARCHAR(100) NOT NULL,
    ADD CONSTRAINT uq_dietary_tags_slug UNIQUE (slug);

CREATE TABLE Allergens (
    allergen_id INT UNSIGNED NOT NULL AUTO_INCREMENT,
    name VARCHAR(80) NOT NULL,
    slug VARCHAR(80) NOT NULL,
    created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    PRIMARY KEY (allergen_id),
    CONSTRAINT uq_allergens_name UNIQUE (name),
    CONSTRAINT uq_allergens_slug UNIQUE (slug),
    CONSTRAINT chk_allergens_name_nonblank CHECK (CHAR_LENGTH(TRIM(name)) > 0),
    CONSTRAINT chk_allergens_slug_nonblank CHECK (CHAR_LENGTH(TRIM(slug)) > 0)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

INSERT IGNORE INTO Allergens (allergen_id, name, slug) VALUES
    (1, 'Gluten', 'gluten'),
    (2, 'Dairy', 'dairy'),
    (3, 'Eggs', 'eggs'),
    (4, 'Peanuts', 'peanuts'),
    (5, 'Tree Nuts', 'tree-nuts'),
    (6, 'Soy', 'soy'),
    (7, 'Fish', 'fish'),
    (8, 'Shellfish', 'shellfish'),
    (9, 'Sesame', 'sesame');

CREATE TABLE IngredientAllergens (
    ingredient_id INT UNSIGNED NOT NULL,
    allergen_id INT UNSIGNED NOT NULL,
    relation_type ENUM('contains', 'may_contain') NOT NULL DEFAULT 'contains',
    PRIMARY KEY (ingredient_id, allergen_id),
    INDEX idx_ingredient_allergens_allergen (allergen_id),
    CONSTRAINT fk_ingredient_allergens_ingredient FOREIGN KEY (ingredient_id)
        REFERENCES Ingredients (ingredient_id) ON UPDATE RESTRICT ON DELETE CASCADE,
    CONSTRAINT fk_ingredient_allergens_allergen FOREIGN KEY (allergen_id)
        REFERENCES Allergens (allergen_id) ON UPDATE RESTRICT ON DELETE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE IngredientDietaryTags (
    ingredient_id INT UNSIGNED NOT NULL,
    tag_id INT UNSIGNED NOT NULL,
    PRIMARY KEY (ingredient_id, tag_id),
    INDEX idx_ingredient_dietary_tags_tag (tag_id),
    CONSTRAINT fk_ingredient_dietary_tags_ingredient FOREIGN KEY (ingredient_id)
        REFERENCES Ingredients (ingredient_id) ON UPDATE RESTRICT ON DELETE CASCADE,
    CONSTRAINT fk_ingredient_dietary_tags_tag FOREIGN KEY (tag_id)
        REFERENCES DietaryTags (tag_id) ON UPDATE RESTRICT ON DELETE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
