# BBF 302E Database Systems: Database Queries and Web App Development

**Milestone 3 · Fall 2026**

**Submission:** Upload the progress report to Ninova by 23:59 on December 11, 2026. Only the team leader submits.

---

## 1. Team and Project Information

| Field | Details |
| --- | --- |
| Team name | CHAOS |
| Project topic | Recipe & Smart Pantry Platform |
| Team leader | Can Sei Keçeci |
| Team members (names and student IDs) | Can Sei Keçeci – 150240007<br>Hamza Çevikbaş – 150240025<br>Ahmet Abalı – 150240052<br>Ömer Türk – 150240323<br>Selim Efe Aytemur – 150230070 |
| GitHub repository URL | https://github.com/kececi24/smart-pantry-platform |
| Relational DBMS | MySQL 8.0.46 (InnoDB storage engine; MySQL ≥ 8.0.16 enforced for `CHECK` constraints) |

---

## 2. Database Schema Implementation [20 Points]

### 2.1 Implemented Table Overview

Migrations **`001` through `005`** implement **18 of the 24 domain tables** defined in `docs/er_diagram.md`. The initial migration, `migrations/001_initial_schema.up.sql`, creates all **14 baseline Milestone 2 domain tables**. Migration `migrations/003_shopping_audit_columns.up.sql` adds the deferred shopping audit timestamps and uses `source_recipe_id` to track recipe lineage. The next two migrations, `migrations/004_feed_posts.up.sql` and `migrations/005_feed_post_interactions.up.sql`, create the **4 core cooking-feed tables** (`FeedPosts`, `FeedPostImages`, `FeedPostLikes`, `FeedPostComments`). The **6 remaining tables from the extended entity–relationship (ER) design** (`UserFollows`, `FeedPostBookmarks`, `Allergens`, `IngredientAllergens`, `SavedRecipes`, `IngredientDietaryTags`) and the additional columns are scheduled for migrations `006+`. Each of the five team members is responsible for four or five tables in their area. The domain-table count excludes `schema_migrations`, the operational metadata table managed automatically by `smart_pantry/core/migration_runner.py`.

| Table name | Related M2 table | Implementation status | Responsible member |
| --- | --- | --- | --- |
| `Users` | `Users` | Implemented *(M2 baseline; extended profile columns planned in `006+`)* | Can Sei Keçeci |
| `UserPreferences` | `UserPreferences` | Implemented *(M2 baseline; unit defaults planned in `006+`)* | Can Sei Keçeci |
| `UserDietaryTags` | `UserDietaryTags` | Implemented | Can Sei Keçeci |
| `UserFollows` | *New (Extended ER)* | Not Implemented *(planned in `006+`)* | Can Sei Keçeci |
| `FeedPostBookmarks` | *New (Extended ER)* | Not Implemented *(planned in `006+`)* | Can Sei Keçeci |
| `Units` | `Units` | Implemented *(M2 baseline; enriched metadata planned in `006+`)* | Hamza Çevikbaş |
| `Ingredients` | `Ingredients` | Implemented *(M2 baseline; variant/nutrition columns planned in `006+`)* | Hamza Çevikbaş |
| `PantryItems` | `PantryItems` | Implemented *(M2 baseline; lineage/cost columns planned in `006+`)* | Hamza Çevikbaş |
| `Allergens` | *New (Extended ER)* | Not Implemented *(planned in `006+`)* | Hamza Çevikbaş |
| `IngredientAllergens` | *New (Extended ER)* | Not Implemented *(planned in `006+`)* | Hamza Çevikbaş |
| `Recipes` | `Recipes` | Implemented *(M2 baseline; slug/remix/cook-time columns planned in `006+`)* | Ahmet Abalı |
| `RecipeIngredients` | `RecipeIngredients` | Implemented | Ahmet Abalı |
| `RecipeDietaryTags` | `RecipeDietaryTags` | Implemented | Ahmet Abalı |
| `SavedRecipes` | *New (Extended ER)* | Not Implemented *(planned in `006+`)* | Ahmet Abalı |
| `FeedPosts` | *New (Extended ER)* | Implemented *(migration `004` & `/feed` MVC written by Ömer Türk to unblock `005`)* | Ahmet Abalı |
| `ShoppingLists` | `ShoppingLists` | Implemented *(M2 baseline + `updated_at` in migration `003`)* | Ömer Türk |
| `ShoppingListItems` | `ShoppingListItems` | Implemented *(M2 baseline + `source_recipe_id`, `created_at`, `updated_at` in migration `003`)* | Ömer Türk |
| `FeedPostImages` | *New (Extended ER)* | Implemented *(migration `005`, Pillow WebP upload pipeline & `/feed` MVC)* | Ömer Türk |
| `FeedPostLikes` | *New (Extended ER)* | Implemented *(migration `005`, idempotent like toggle in `/feed` MVC)* | Ömer Türk |
| `FeedPostComments` | *New (Extended ER)* | Implemented *(migration `005`, threaded comments & soft-delete in `/feed` MVC)* | Ömer Türk |
| `DietaryTags` | `DietaryTags` | Implemented *(M2 baseline; slug/audit columns planned in `006+`)* | Selim Efe Aytemur |
| `ConsumptionEvents` | `ConsumptionEvents` | Partially Implemented *(table, seed data & `ConsumptionRepository`/`ConsumptionService` implemented; `corrected_at`/`corrected_by` migration & Flask routes/UI pending)* | Selim Efe Aytemur |
| `ConsumptionItems` | `ConsumptionItems` | Partially Implemented *(table, seed data & transactional FIFO `ConsumptionRepository`/`ConsumptionService` implemented; Flask routes/UI pending)* | Selim Efe Aytemur |
| `IngredientDietaryTags` | *New (Extended ER)* | Not Implemented *(planned in `006+`)* | Selim Efe Aytemur |

Can Sei Keçeci, Hamza Çevikbaş, Ahmet Abalı, and Ömer Türk each own five of the 24 domain tables. Selim Efe Aytemur owns four tables and is also responsible for the database foundation, migrations, and the first-in, first-out (FIFO) consumption and monthly reporting workflows.

### 2.2 SQL Schema Implementation

Source SQL files:
- **Initial 14-table schema:** `migrations/001_initial_schema.up.sql` (rollback: `migrations/001_initial_schema.down.sql`)
- **Reference lookup data:** `migrations/002_reference_data.up.sql` (rollback: `migrations/002_reference_data.down.sql`)
- **Shopping audit & recipe-lineage `ALTER TABLE`:** `migrations/003_shopping_audit_columns.up.sql` (rollback: `migrations/003_shopping_audit_columns.down.sql`)
- **Cooking feed posts table:** `migrations/004_feed_posts.up.sql` (rollback: `migrations/004_feed_posts.down.sql`)
- **Cooking feed images, likes & comments tables:** `migrations/005_feed_post_interactions.up.sql` (rollback: `migrations/005_feed_post_interactions.down.sql`)

Schema changes are applied through append-only numbered migrations, so `001`–`002` remain intact. Migrations `006+` will add the six remaining tables and additional columns specified in the extended ER design in `docs/er_diagram.md`.

```sql
-- Source: migrations/001_initial_schema.up.sql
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
```

```sql
-- Source: migrations/003_shopping_audit_columns.up.sql
ALTER TABLE ShoppingLists
    ADD COLUMN updated_at DATETIME(6) NOT NULL
        DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6)
        AFTER created_at;

UPDATE ShoppingLists SET updated_at = created_at;

ALTER TABLE ShoppingListItems
    ADD COLUMN source_recipe_id INT UNSIGNED NULL AFTER purchased_pantry_item_id,
    ADD COLUMN created_at DATETIME(6) NOT NULL
        DEFAULT CURRENT_TIMESTAMP(6) AFTER source_recipe_id,
    ADD COLUMN updated_at DATETIME(6) NOT NULL
        DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6) AFTER created_at,
    ADD INDEX idx_shopping_items_source_recipe (source_recipe_id),
    ADD CONSTRAINT fk_shopping_items_source_recipe FOREIGN KEY (source_recipe_id)
        REFERENCES Recipes (recipe_id) ON UPDATE RESTRICT ON DELETE SET NULL;

UPDATE ShoppingListItems i
JOIN ShoppingLists l ON l.list_id = i.list_id
SET i.created_at = l.created_at,
    i.updated_at = l.created_at;
```

```sql
-- Source: migrations/004_feed_posts.up.sql
CREATE TABLE FeedPosts (
    post_id INT UNSIGNED NOT NULL AUTO_INCREMENT,
    author_id BINARY(16) NOT NULL,
    recipe_id INT UNSIGNED NULL,
    consumption_event_id INT UNSIGNED NULL,
    caption TEXT NULL,
    rating TINYINT UNSIGNED NULL,
    actual_prep_minutes SMALLINT UNSIGNED NULL,
    visibility ENUM('public', 'private') NOT NULL DEFAULT 'public',
    status ENUM('active', 'hidden') NOT NULL DEFAULT 'active',
    moderated_by BINARY(16) NULL,
    moderation_reason VARCHAR(255) NULL,
    created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    updated_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
    PRIMARY KEY (post_id),
    INDEX idx_feed_posts_status_created (status, visibility, created_at),
    INDEX idx_feed_posts_author_created (author_id, created_at),
    INDEX idx_feed_posts_recipe (recipe_id),
    INDEX idx_feed_posts_moderated_by (moderated_by),
    CONSTRAINT uq_feed_posts_consumption_event UNIQUE (consumption_event_id),
    CONSTRAINT chk_feed_posts_rating CHECK (rating IS NULL OR rating BETWEEN 1 AND 5),
    CONSTRAINT chk_feed_posts_prep_minutes CHECK (
        actual_prep_minutes IS NULL OR actual_prep_minutes > 0
    ),
    CONSTRAINT fk_feed_posts_author FOREIGN KEY (author_id)
        REFERENCES Users (user_id) ON UPDATE RESTRICT ON DELETE CASCADE,
    CONSTRAINT fk_feed_posts_recipe FOREIGN KEY (recipe_id)
        REFERENCES Recipes (recipe_id) ON UPDATE RESTRICT ON DELETE SET NULL,
    CONSTRAINT fk_feed_posts_consumption_event FOREIGN KEY (consumption_event_id)
        REFERENCES ConsumptionEvents (event_id) ON UPDATE RESTRICT ON DELETE SET NULL,
    CONSTRAINT fk_feed_posts_moderated_by FOREIGN KEY (moderated_by)
        REFERENCES Users (user_id) ON UPDATE RESTRICT ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
```

```sql
-- Source: migrations/005_feed_post_interactions.up.sql
CREATE TABLE FeedPostImages (
    image_id INT UNSIGNED NOT NULL AUTO_INCREMENT,
    post_id INT UNSIGNED NOT NULL,
    storage_key VARCHAR(64) NOT NULL,
    mime_type VARCHAR(20) NOT NULL,
    file_size_bytes INT UNSIGNED NOT NULL,
    width SMALLINT UNSIGNED NOT NULL,
    height SMALLINT UNSIGNED NOT NULL,
    alt_text VARCHAR(255) NULL,
    display_order TINYINT UNSIGNED NOT NULL,
    is_cover TINYINT UNSIGNED NOT NULL DEFAULT 0,
    -- VIRTUAL, not STORED: MySQL forbids ON DELETE CASCADE on the base column of a
    -- stored generated column. The unique index still allows one cover per post.
    cover_post_id INT UNSIGNED GENERATED ALWAYS AS (IF(is_cover = 1, post_id, NULL)) VIRTUAL,
    uploaded_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    PRIMARY KEY (image_id),
    CONSTRAINT uq_feed_images_storage_key UNIQUE (storage_key),
    CONSTRAINT uq_feed_images_post_order UNIQUE (post_id, display_order),
    CONSTRAINT uq_feed_images_cover UNIQUE (cover_post_id),
    CONSTRAINT chk_feed_images_mime CHECK (mime_type IN ('image/jpeg', 'image/png', 'image/webp')),
    CONSTRAINT chk_feed_images_size CHECK (file_size_bytes > 0 AND file_size_bytes <= 5242880),
    CONSTRAINT chk_feed_images_dimensions CHECK (width > 0 AND height > 0),
    CONSTRAINT chk_feed_images_order CHECK (display_order BETWEEN 1 AND 4),
    CONSTRAINT chk_feed_images_is_cover CHECK (is_cover IN (0, 1)),
    CONSTRAINT fk_feed_images_post FOREIGN KEY (post_id)
        REFERENCES FeedPosts (post_id) ON UPDATE RESTRICT ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE FeedPostLikes (
    post_id INT UNSIGNED NOT NULL,
    user_id BINARY(16) NOT NULL,
    created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    PRIMARY KEY (post_id, user_id),
    INDEX idx_feed_likes_user_created (user_id, created_at),
    CONSTRAINT fk_feed_likes_post FOREIGN KEY (post_id)
        REFERENCES FeedPosts (post_id) ON UPDATE RESTRICT ON DELETE CASCADE,
    CONSTRAINT fk_feed_likes_user FOREIGN KEY (user_id)
        REFERENCES Users (user_id) ON UPDATE RESTRICT ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE FeedPostComments (
    comment_id INT UNSIGNED NOT NULL AUTO_INCREMENT,
    post_id INT UNSIGNED NOT NULL,
    author_id BINARY(16) NOT NULL,
    parent_comment_id INT UNSIGNED NULL,
    body TEXT NOT NULL,
    is_deleted TINYINT UNSIGNED NOT NULL DEFAULT 0,
    created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    updated_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
    PRIMARY KEY (comment_id),
    INDEX idx_feed_comments_post_created (post_id, created_at),
    INDEX idx_feed_comments_author (author_id),
    INDEX idx_feed_comments_parent (parent_comment_id),
    CONSTRAINT chk_feed_comments_body CHECK (
        CHAR_LENGTH(TRIM(body)) BETWEEN 1 AND 1000
    ),
    CONSTRAINT chk_feed_comments_is_deleted CHECK (is_deleted IN (0, 1)),
    CONSTRAINT fk_feed_comments_post FOREIGN KEY (post_id)
        REFERENCES FeedPosts (post_id) ON UPDATE RESTRICT ON DELETE CASCADE,
    CONSTRAINT fk_feed_comments_author FOREIGN KEY (author_id)
        REFERENCES Users (user_id) ON UPDATE RESTRICT ON DELETE CASCADE,
    CONSTRAINT fk_feed_comments_parent FOREIGN KEY (parent_comment_id)
        REFERENCES FeedPostComments (comment_id) ON UPDATE RESTRICT ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
```

### 2.3 Database Structure Evidence

MySQL Workbench confirmed that the live `smart_pantry` schema (MySQL 8.0.46) contains all **18 implemented domain tables** (`users`, `userpreferences`, `userdietarytags`, `units`, `ingredients`, `pantryitems`, `recipes`, `recipeingredients`, `recipedietarytags`, `shoppinglists`, `shoppinglistitems`, `consumptionevents`, `consumptionitems`, `dietarytags`, `feedposts`, `feedpostimages`, `feedpostlikes`, `feedpostcomments`). The operational table `schema_migrations` records migrations `1`–`5`.

**Figure 2.1 — MySQL Workbench `SHOW TABLES;` confirming all 18 domain tables and `schema_migrations`:**

![MySQL Workbench SHOW TABLES](images/migrations.png)

**Figure 2.2 — MySQL Workbench `schema_migrations` confirming migrations `1` through `5`:**

![MySQL Workbench schema_migrations](images/migrations-appliedat.png)

**Figure 2.3 — MySQL Workbench `information_schema.columns` output (Part 1: `users` and `pantryitems`):**

![MySQL Workbench table columns part 1](images/sec2_3_table_columns.png)

**Figure 2.4 — MySQL Workbench `information_schema.columns` output (Part 2: `feedposts` and `feedpostimages`, showing `VIRTUAL GENERATED` `cover_post_id`):**

![MySQL Workbench table columns part 2](images/sec2_3_table_columns2.png)



### 2.4 Changes from Milestone 2

The table summarizes the refinements and extended ER tables already applied in `migrations/001`–`005`, along with the remaining design changes documented in `docs/er_diagram.md` after the teaching assistant’s review. Those changes are scheduled for migrations `006+`.

| Affected table / component | Previous design (M2) | Implemented / updated design | Reason for change |
| --- | --- | --- | --- |
| `Users.user_id` & all FKs referencing `Users` | `INT UNSIGNED AUTO_INCREMENT` | Implemented as application-generated RFC 9562 UUIDv7 stored in `BINARY(16)` (`smart_pantry/core/identifiers.py`) | Prevent enumerable account IDs in URLs/tokens while preserving time-ordered InnoDB clustered index locality. |
| `Users.full_name` | `VARCHAR(120)` | Implemented as `VARCHAR(60)` with `chk_users_full_name_nonblank` | Aligns database length limit with validated UI profile input bounds. |
| `Units` reference data | 5 planned units (`g`, `kg`, `ml`, `l`, `pcs`) | Implemented 10 units (`g`, `kg`, `mg`, `ml`, `l`, `tsp`, `tbsp`, `cup`, `pc`, `dozen`) in `002_reference_data.up.sql` | Support realistic culinary recipe measurements across mass, volume, and count dimensions. |
| `ShoppingLists`, `ShoppingListItems`, `ConsumptionEvents` audit columns | `ShoppingLists.updated_at`, `ShoppingListItems.created_at`/`updated_at`, `ConsumptionEvents.corrected_at` | `ShoppingLists.updated_at` and `ShoppingListItems.{source_recipe_id, created_at, updated_at}` implemented in `003_shopping_audit_columns.up.sql`; `ConsumptionEvents.corrected_at`/`corrected_by` remain planned for `006+` | Keep shared migration `001` immutable once deployed while adding shopping audit/recipe-shortage lineage cleanly via append-only migration `003`. |
| Main-Menu Cooking Feed (`FeedPosts`, `FeedPostImages`, `FeedPostLikes`, `FeedPostComments`) & Social Graph | Not present in M2 (14 tables) | Core 4 feed tables implemented in `004_feed_posts.up.sql` & `005_feed_post_interactions.up.sql` (storing WebP images on disk under `uploads/feed/` and metadata in MySQL; `cover_post_id` uses a `VIRTUAL` generated column because MySQL forbids `ON DELETE CASCADE` on a `STORED` generated column's base column); `SavedRecipes`, `FeedPostBookmarks`, and `UserFollows` remain planned in `006+` | Enable a cooking feed with 1:1 verified-cook `ConsumptionEvents` links, multi-image posts, likes, and threaded comments while keeping binary blobs outside InnoDB. |
| 1NF Allergen & Dietary Normalization *(Extended ER, `006+`)* | No allergen tables; dietary tags only on users and recipes | Designed `Allergens`, `IngredientAllergens(ingredient_id, allergen_id, relation_type)`, and `IngredientDietaryTags(ingredient_id, tag_id)` in `docs/er_diagram.md` | Incorporate TA feedback for richer catalog metadata and indexed allergen/dietary filtering without violating 1NF. |
| Enriched Catalog, Pantry & Recipe Lineage *(Extended ER, `006+`)* | Flat `Ingredients`, `PantryItems`, `Recipes`, `Units`, `Users`, `UserPreferences` | Designed variant/remix/split parent FKs (`parent_ingredient_id`, `parent_pantry_item_id`, `parent_recipe_id`), `PantryItems.source_recipe_id`, nutrition/barcode/cost columns, generated `fill_ratio`, `username`/`avatar_url`/`bio`, and default unit preferences in `docs/er_diagram.md` | Support pantry lot splitting/leftovers, recipe remixes, richer catalog nutrition/verification, and personalized display units. |

#### Updated Extended ER Diagram (`docs/er_diagram.md`)

```mermaid
erDiagram
    Users {
        binary user_id PK "BINARY(16) UUIDv7"
        varchar username UK
        varchar full_name
        varchar normalized_email UK
        varchar password_hash
        varchar avatar_url "nullable"
        varchar bio "nullable"
        enum role
        tinyint is_active
        int token_version
        datetime created_at
        datetime updated_at
    }

    UserPreferences {
        binary user_id PK,FK "BINARY(16) UUIDv7"
        smallint expiry_alert_days
        enum preferred_sort_order
        int default_mass_unit_id FK "nullable"
        int default_volume_unit_id FK "nullable"
        datetime updated_at
    }

    Units {
        int unit_id PK
        varchar symbol UK
        varchar symbol_plural
        varchar full_name UK
        enum measurement_type
        decimal base_multiplier
        tinyint is_base_unit
        tinyint is_active
        tinyint precision_scale
        smallint display_order
        varchar notes "nullable"
        varchar base_dimension_key UK "generated, nullable"
        binary created_by FK "nullable, BINARY(16)"
        binary updated_by FK "nullable, BINARY(16)"
        datetime created_at
        datetime updated_at
    }

    Ingredients {
        int ingredient_id PK
        int parent_ingredient_id FK "nullable"
        varchar name UK
        varchar category
        int default_unit_id FK
        text description "nullable"
        varchar barcode UK "nullable"
        varchar brand "nullable"
        enum default_storage_type "nullable"
        smallint default_shelf_life_days "nullable"
        tinyint is_perishable
        tinyint is_verified
        enum status
        varchar image_url "nullable"
        decimal calories_kcal "nullable"
        decimal protein_g "nullable"
        decimal carbohydrate_g "nullable"
        decimal fat_g "nullable"
        decimal fiber_g "nullable"
        decimal sugar_g "nullable"
        decimal sodium_mg "nullable"
        decimal saturated_fat_g "nullable"
        decimal cholesterol_mg "nullable"
        decimal nutrition_basis_quantity "nullable"
        binary created_by FK "nullable, BINARY(16)"
        binary updated_by FK "nullable, BINARY(16)"
        binary verified_by FK "nullable, BINARY(16)"
        datetime verified_at "nullable"
        datetime created_at
        datetime updated_at
    }

    Allergens {
        int allergen_id PK
        varchar name UK
        varchar slug UK
        datetime created_at
    }

    IngredientAllergens {
        int ingredient_id PK,FK
        int allergen_id PK,FK
        enum relation_type "contains or may_contain"
    }

    IngredientDietaryTags {
        int ingredient_id PK,FK
        int tag_id PK,FK
    }

    PantryItems {
        int pantry_item_id PK
        binary user_id FK,UK "BINARY(16), UK with lot_code"
        int ingredient_id FK
        int unit_id FK
        int parent_pantry_item_id FK "nullable"
        int source_recipe_id FK "nullable, ON DELETE SET NULL"
        varchar lot_code UK "nullable, UK with user_id"
        varchar barcode "nullable"
        varchar brand "nullable"
        decimal initial_quantity
        decimal remaining_quantity
        decimal fill_ratio "generated"
        varchar storage_location
        enum storage_location_type "nullable"
        date purchase_date "nullable"
        datetime opened_at "nullable"
        date expiration_date "nullable"
        enum acquisition_type
        enum condition_state
        enum quality_grade "nullable"
        tinyint is_archived
        decimal unit_cost "nullable"
        char currency "nullable"
        varchar purchased_from "nullable"
        text notes "nullable"
        datetime last_checked_at "nullable"
        binary last_checked_by FK "nullable, BINARY(16)"
        datetime created_at
        datetime updated_at
    }

    Recipes {
        int recipe_id PK
        binary author_id FK "BINARY(16)"
        int parent_recipe_id FK "nullable, ON DELETE SET NULL"
        varchar title
        varchar slug UK
        varchar cover_image_url "nullable"
        text instructions "nullable for drafts"
        smallint base_servings
        smallint prep_time_in_minutes "nullable"
        smallint cook_time_in_minutes "nullable"
        enum status
        binary moderated_by FK "nullable, BINARY(16)"
        varchar moderation_reason "nullable"
        datetime moderated_at "nullable"
        datetime created_at
        datetime updated_at
    }

    DietaryTags {
        int tag_id PK
        varchar name UK
        varchar slug UK
        binary created_by FK "nullable, BINARY(16)"
        datetime created_at
    }

    ShoppingLists {
        int list_id PK
        binary user_id FK "BINARY(16)"
        varchar title
        enum status
        datetime created_at
        datetime updated_at
    }

    ConsumptionEvents {
        int event_id PK
        binary user_id FK "BINARY(16)"
        int recipe_id FK "nullable, ON DELETE SET NULL"
        enum event_type
        smallint servings_cooked "nullable"
        datetime consumed_at
        datetime corrected_at "nullable"
        binary corrected_by FK "nullable, BINARY(16)"
    }

    RecipeIngredients {
        int recipe_id PK,FK
        int ingredient_id PK,FK
        int unit_id FK
        decimal required_quantity
        varchar preparation_note "nullable"
    }

    ShoppingListItems {
        int list_id PK,FK
        int ingredient_id PK,FK
        int unit_id FK
        decimal quantity
        tinyint is_purchased
        int purchased_pantry_item_id FK,UK "nullable"
        int source_recipe_id FK "nullable, ON DELETE SET NULL"
        datetime created_at
        datetime updated_at
    }

    ConsumptionItems {
        int event_id PK,FK
        int pantry_item_id PK,FK
        decimal quantity_deducted
    }

    UserDietaryTags {
        binary user_id PK,FK "BINARY(16)"
        int tag_id PK,FK
    }

    RecipeDietaryTags {
        int recipe_id PK,FK
        int tag_id PK,FK
    }

    SavedRecipes {
        binary user_id PK,FK "BINARY(16)"
        int recipe_id PK,FK
        int source_post_id FK "nullable, ON DELETE SET NULL"
        datetime created_at
    }

    FeedPosts {
        int post_id PK
        binary author_id FK "BINARY(16)"
        int recipe_id FK "nullable, ON DELETE SET NULL"
        int consumption_event_id FK,UK "nullable, verified cook"
        text caption "nullable"
        tinyint rating "nullable, CHECK 1..5"
        smallint actual_prep_minutes "nullable, CHECK > 0"
        enum visibility
        enum status
        binary moderated_by FK "nullable, BINARY(16)"
        varchar moderation_reason "nullable"
        datetime created_at
        datetime updated_at
    }

    FeedPostImages {
        int image_id PK
        int post_id FK,UK "UK with display_order"
        varchar storage_key
        varchar mime_type
        int file_size_bytes "CHECK > 0"
        smallint width "CHECK > 0"
        smallint height "CHECK > 0"
        varchar alt_text "nullable"
        tinyint display_order UK "UK with post_id"
        tinyint is_cover "0 or 1"
        int cover_post_id UK "generated: IF(is_cover=1, post_id, NULL)"
        datetime uploaded_at
    }

    FeedPostLikes {
        int post_id PK,FK
        binary user_id PK,FK "BINARY(16)"
        datetime created_at
    }

    FeedPostComments {
        int comment_id PK
        int post_id FK
        binary author_id FK "BINARY(16)"
        int parent_comment_id FK "nullable"
        text body
        tinyint is_deleted
        datetime created_at
        datetime updated_at
    }

    FeedPostBookmarks {
        binary user_id PK,FK "BINARY(16)"
        int post_id PK,FK
        datetime created_at
    }

    UserFollows {
        binary follower_id PK,FK "BINARY(16)"
        binary followee_id PK,FK "BINARY(16), CHECK follower_id <> followee_id"
        datetime created_at
    }

    %% Account, Preferences & Social Graph
    Users ||--|| UserPreferences : "has"
    Users ||--o{ UserDietaryTags : "prefers"
    DietaryTags ||--o{ UserDietaryTags : "selected in"
    Users |o--o{ DietaryTags : "creates"
    Units |o--o{ UserPreferences : "default mass unit"
    Units |o--o{ UserPreferences : "default volume unit"
    Users ||--o{ UserFollows : "follows"
    Users ||--o{ UserFollows : "followed by"

    %% Units, Ingredients, Allergens & Dietary Normalization (1NF)
    Users |o--o{ Units : "creates"
    Users |o--o{ Units : "updates"
    Units ||--o{ Ingredients : "default unit of"
    Ingredients |o--o{ Ingredients : "parent variant of"
    Users |o--o{ Ingredients : "creates"
    Users |o--o{ Ingredients : "updates"
    Users |o--o{ Ingredients : "verifies"
    Ingredients ||--o{ IngredientAllergens : "declares"
    Allergens ||--o{ IngredientAllergens : "present in"
    Ingredients ||--o{ IngredientDietaryTags : "satisfies"
    DietaryTags ||--o{ IngredientDietaryTags : "labels ingredient"

    %% Pantry Management (Enriched)
    Users ||--o{ PantryItems : "owns"
    Ingredients ||--o{ PantryItems : "identifies"
    Units ||--o{ PantryItems : "measures"
    PantryItems |o--o{ PantryItems : "split/transfer lineage"
    Recipes |o--o{ PantryItems : "leftovers from"
    Users |o--o{ PantryItems : "last checks"

    %% Recipes, Tagging & Bookmarks
    Users ||--o{ Recipes : "authors"
    Users |o--o{ Recipes : "moderates"
    Recipes |o--o{ Recipes : "remixed from"
    Recipes ||--o{ RecipeIngredients : "requires"
    Ingredients ||--o{ RecipeIngredients : "required by"
    Units ||--o{ RecipeIngredients : "measures"
    Recipes ||--o{ RecipeDietaryTags : "suitable for"
    DietaryTags ||--o{ RecipeDietaryTags : "labels recipe"
    Users ||--o{ SavedRecipes : "saves"
    Recipes ||--o{ SavedRecipes : "saved by"
    FeedPosts |o--o{ SavedRecipes : "inspired save"

    %% Shopping Lists
    Users ||--o{ ShoppingLists : "owns"
    ShoppingLists ||--o{ ShoppingListItems : "contains"
    Ingredients ||--o{ ShoppingListItems : "listed in"
    Units ||--o{ ShoppingListItems : "measures"
    ShoppingListItems |o--o| PantryItems : "creates lot on confirmation"
    Recipes |o--o{ ShoppingListItems : "shortage from"

    %% Consumption History
    Users ||--o{ ConsumptionEvents : "records"
    Users |o--o{ ConsumptionEvents : "corrects"
    Recipes |o--o{ ConsumptionEvents : "cooked in"
    ConsumptionEvents ||--|{ ConsumptionItems : "deducts via"
    PantryItems ||--o{ ConsumptionItems : "drawn by"

    %% Main Menu Cooking Feed
    Users ||--o{ FeedPosts : "publishes"
    Users |o--o{ FeedPosts : "moderates"
    Recipes |o--o{ FeedPosts : "featured in"
    ConsumptionEvents |o--o| FeedPosts : "shared as"
    FeedPosts ||--o{ FeedPostImages : "attaches"
    FeedPosts ||--o{ FeedPostLikes : "liked by"
    Users ||--o{ FeedPostLikes : "likes"
    FeedPosts ||--o{ FeedPostComments : "has"
    Users ||--o{ FeedPostComments : "writes"
    FeedPostComments |o--o{ FeedPostComments : "replies to"
    Users ||--o{ FeedPostBookmarks : "bookmarks"
    FeedPosts ||--o{ FeedPostBookmarks : "bookmarked by"
```

---

## 3. Keys, Relationships, and Integrity Constraints [15 Points]

### 3.1 Implemented Keys and Relationships

The **18 tables** implemented in `migrations/001` and `003`–`005` have **18 primary keys**, including **6 composite primary keys** on junction tables. The schema also enforces **34 foreign keys**, **10 `UNIQUE` constraints**, and **33 `CHECK` constraints**.

- **1:1 identifying relationship.** `UserPreferences.user_id` is both the `PRIMARY KEY` and a `FOREIGN KEY` referencing `Users(user_id)` with `ON DELETE CASCADE`. These constraints allow at most one preference row per user. `UserRepository.create_with_preferences()` inserts the user and preference rows in a single transaction, so each registered user has exactly one preference row.
- **0..1 : 0..1 optional relationships.** The nullable column `ShoppingListItems.purchased_pantry_item_id` references `PantryItems(pantry_item_id)` with `ON DELETE RESTRICT` and has a `UNIQUE` constraint (`uq_shopping_items_pantry_lot`). A confirmed shopping line can therefore link to at most one pantry lot, and each lot can be linked from at most one line. The nullable column `FeedPosts.consumption_event_id` references `ConsumptionEvents(event_id)` with `ON DELETE SET NULL`. The constraint `uq_feed_posts_consumption_event` allows at most one verified-cook post per consumption event.
- **1:N ownership, lineage, and self-referencing relationships.** Non-unique foreign keys (`user_id`, `author_id`, `ingredient_id`, `unit_id`, `default_unit_id`, `created_by`, `recipe_id`, `source_recipe_id`, `moderated_by`, `post_id`) preserve 1:N cardinalities. Indexed access paths include `idx_pantry_user_expiration`, `idx_pantry_user_ingredient`, `idx_recipes_author`, `idx_shopping_lists_user_status`, `idx_shopping_items_source_recipe`, `idx_consumption_user_date`, `idx_feed_posts_status_created`, and `idx_feed_comments_post_created`. Threaded replies use the nullable, self-referencing foreign key `FeedPostComments.parent_comment_id` with `ON DELETE CASCADE`.
- **M:N associative and junction tables.** Composite primary keys prevent duplicate pairings in `RecipeIngredients(recipe_id, ingredient_id)`, `ShoppingListItems(list_id, ingredient_id)`, `ConsumptionItems(event_id, pantry_item_id)`, `UserDietaryTags(user_id, tag_id)`, `RecipeDietaryTags(recipe_id, tag_id)`, and `FeedPostLikes(post_id, user_id)`. These tables store relationship attributes such as `required_quantity`, `preparation_note`, `quantity`, `is_purchased`, `quantity_deducted`, and `created_at`.

| Table | Key / column(s) | Key type | Referenced table / column (referential actions) |
| --- | --- | --- | --- |
| `Users` | `user_id` | PK | — |
| `Units` | `unit_id` | PK | — |
| `DietaryTags` | `tag_id` | PK | — |
| `UserPreferences` | `user_id` | PK, FK | `Users(user_id)` (`ON UPDATE RESTRICT ON DELETE CASCADE`) |
| `Ingredients` | `ingredient_id` | PK | — |
| `Ingredients` | `default_unit_id` | FK | `Units(unit_id)` (`ON UPDATE RESTRICT ON DELETE RESTRICT`) |
| `Ingredients` | `created_by` | FK *(nullable)* | `Users(user_id)` (`ON UPDATE RESTRICT ON DELETE SET NULL`) |
| `PantryItems` | `pantry_item_id` | PK | — |
| `PantryItems` | `user_id` | FK | `Users(user_id)` (`ON UPDATE RESTRICT ON DELETE RESTRICT`) |
| `PantryItems` | `ingredient_id` | FK | `Ingredients(ingredient_id)` (`ON UPDATE RESTRICT ON DELETE RESTRICT`) |
| `PantryItems` | `unit_id` | FK | `Units(unit_id)` (`ON UPDATE RESTRICT ON DELETE RESTRICT`) |
| `Recipes` | `recipe_id` | PK | — |
| `Recipes` | `author_id` | FK | `Users(user_id)` (`ON UPDATE RESTRICT ON DELETE RESTRICT`) |
| `ShoppingLists` | `list_id` | PK | — |
| `ShoppingLists` | `user_id` | FK | `Users(user_id)` (`ON UPDATE RESTRICT ON DELETE RESTRICT`) |
| `ConsumptionEvents` | `event_id` | PK | — |
| `ConsumptionEvents` | `user_id` | FK | `Users(user_id)` (`ON UPDATE RESTRICT ON DELETE RESTRICT`) |
| `ConsumptionEvents` | `recipe_id` | FK *(nullable)* | `Recipes(recipe_id)` (`ON UPDATE RESTRICT ON DELETE SET NULL`) |
| `RecipeIngredients` | `(recipe_id, ingredient_id)` | Composite PK | — |
| `RecipeIngredients` | `recipe_id` | FK | `Recipes(recipe_id)` (`ON UPDATE RESTRICT ON DELETE CASCADE`) |
| `RecipeIngredients` | `ingredient_id` | FK | `Ingredients(ingredient_id)` (`ON UPDATE RESTRICT ON DELETE RESTRICT`) |
| `RecipeIngredients` | `unit_id` | FK | `Units(unit_id)` (`ON UPDATE RESTRICT ON DELETE RESTRICT`) |
| `ShoppingListItems` | `(list_id, ingredient_id)` | Composite PK | — |
| `ShoppingListItems` | `list_id` | FK | `ShoppingLists(list_id)` (`ON UPDATE RESTRICT ON DELETE CASCADE`) |
| `ShoppingListItems` | `ingredient_id` | FK | `Ingredients(ingredient_id)` (`ON UPDATE RESTRICT ON DELETE RESTRICT`) |
| `ShoppingListItems` | `unit_id` | FK | `Units(unit_id)` (`ON UPDATE RESTRICT ON DELETE RESTRICT`) |
| `ShoppingListItems` | `purchased_pantry_item_id` | FK, UK *(nullable)* | `PantryItems(pantry_item_id)` (`ON UPDATE RESTRICT ON DELETE RESTRICT`) |
| `ShoppingListItems` | `source_recipe_id` | FK *(nullable, migration `003`)* | `Recipes(recipe_id)` (`ON UPDATE RESTRICT ON DELETE SET NULL`) |
| `ConsumptionItems` | `(event_id, pantry_item_id)` | Composite PK | — |
| `ConsumptionItems` | `event_id` | FK | `ConsumptionEvents(event_id)` (`ON UPDATE RESTRICT ON DELETE CASCADE`) |
| `ConsumptionItems` | `pantry_item_id` | FK | `PantryItems(pantry_item_id)` (`ON UPDATE RESTRICT ON DELETE RESTRICT`) |
| `UserDietaryTags` | `(user_id, tag_id)` | Composite PK | — |
| `UserDietaryTags` | `user_id` | FK | `Users(user_id)` (`ON UPDATE RESTRICT ON DELETE CASCADE`) |
| `UserDietaryTags` | `tag_id` | FK | `DietaryTags(tag_id)` (`ON UPDATE RESTRICT ON DELETE RESTRICT`) |
| `RecipeDietaryTags` | `(recipe_id, tag_id)` | Composite PK | — |
| `RecipeDietaryTags` | `recipe_id` | FK | `Recipes(recipe_id)` (`ON UPDATE RESTRICT ON DELETE CASCADE`) |
| `RecipeDietaryTags` | `tag_id` | FK | `DietaryTags(tag_id)` (`ON UPDATE RESTRICT ON DELETE RESTRICT`) |
| `FeedPosts` | `post_id` | PK | — |
| `FeedPosts` | `author_id` | FK | `Users(user_id)` (`ON UPDATE RESTRICT ON DELETE CASCADE`) |
| `FeedPosts` | `recipe_id` | FK *(nullable)* | `Recipes(recipe_id)` (`ON UPDATE RESTRICT ON DELETE SET NULL`) |
| `FeedPosts` | `consumption_event_id` | FK, UK *(nullable)* | `ConsumptionEvents(event_id)` (`ON UPDATE RESTRICT ON DELETE SET NULL`) |
| `FeedPosts` | `moderated_by` | FK *(nullable)* | `Users(user_id)` (`ON UPDATE RESTRICT ON DELETE SET NULL`) |
| `FeedPostImages` | `image_id` | PK | — |
| `FeedPostImages` | `post_id` | FK | `FeedPosts(post_id)` (`ON UPDATE RESTRICT ON DELETE CASCADE`) |
| `FeedPostLikes` | `(post_id, user_id)` | Composite PK | — |
| `FeedPostLikes` | `post_id` | FK | `FeedPosts(post_id)` (`ON UPDATE RESTRICT ON DELETE CASCADE`) |
| `FeedPostLikes` | `user_id` | FK | `Users(user_id)` (`ON UPDATE RESTRICT ON DELETE CASCADE`) |
| `FeedPostComments` | `comment_id` | PK | — |
| `FeedPostComments` | `post_id` | FK | `FeedPosts(post_id)` (`ON UPDATE RESTRICT ON DELETE CASCADE`) |
| `FeedPostComments` | `author_id` | FK | `Users(user_id)` (`ON UPDATE RESTRICT ON DELETE CASCADE`) |
| `FeedPostComments` | `parent_comment_id` | FK *(nullable, self-ref)* | `FeedPostComments(comment_id)` (`ON UPDATE RESTRICT ON DELETE CASCADE`) |

The planned keys in `docs/er_diagram.md` (`006+`) include composite primary keys on `IngredientAllergens(ingredient_id, allergen_id)`, `IngredientDietaryTags(ingredient_id, tag_id)`, `SavedRecipes(user_id, recipe_id)`, `FeedPostBookmarks(user_id, post_id)`, and `UserFollows(follower_id, followee_id)`. The design also specifies nullable `ON DELETE SET NULL` references (`SavedRecipes.source_post_id`, `PantryItems.source_recipe_id`, `Recipes.parent_recipe_id`, `ConsumptionEvents.corrected_by`) to support safe deletion under `FR-19`.

### 3.2 Integrity Constraints and Business Rules

MySQL 8 InnoDB enforces the single-row invariants below. The constraints are defined in `migrations/001_initial_schema.up.sql`, `003_shopping_audit_columns.up.sql`, `004_feed_posts.up.sql`, and `005_feed_post_interactions.up.sql`. Section 2.2 contains the corresponding DDL.

| Table / column | Constraint | Purpose / business rule |
| --- | --- | --- |
| `Users.normalized_email` | `NOT NULL`, `uq_users_normalized_email` (`UNIQUE`), `utf8mb4_bin`, `chk_users_email_nonblank` | Guarantee one account per case-normalized e-mail with deterministic binary comparison and reject blank strings. |
| `Users.full_name`, `password_hash` | `NOT NULL`, `chk_users_full_name_nonblank` | Require a nonblank display name and Argon2id PHC password hash for every registered account. |
| `Users.role`, `is_active`, `token_version` | `ENUM('member','admin')`, `chk_users_is_active` (`0` or `1`), `NOT NULL` defaults | Enforce valid access roles, boolean active flag, and monotonic JWT revocation counter. |
| `UserPreferences.expiry_alert_days`, `preferred_sort_order` | `NOT NULL`, defaults (`7`, `'expiry'`), `ENUM('expiry','title','prep_time')`, `chk_user_preferences_expiry_days` (`<= 365`) | Keep member expiry alert windows within 0–365 days (`SMALLINT UNSIGNED` prevents negatives) and restrict sort defaults to valid options. |
| `Units.symbol`, `full_name`, `base_multiplier` | `NOT NULL`, `uq_units_symbol`, `uq_units_full_name`, `chk_units_symbol_nonblank`, `chk_units_full_name_nonblank`, `chk_units_base_multiplier` (`> 0`) | Prevent duplicate or blank unit definitions and non-positive conversion multipliers. |
| `DietaryTags.name` | `NOT NULL`, `uq_dietary_tags_name`, `chk_dietary_tags_name_nonblank` | Maintain a canonical, deduplicated dictionary of dietary labels. |
| `Ingredients.name`, `category`, `default_unit_id`, `created_by` | `NOT NULL`, `uq_ingredients_name`, `chk_ingredients_name_nonblank`, `chk_ingredients_category_nonblank`, `ON DELETE SET NULL` on `created_by` | Prevent duplicate or blank canonical ingredients and preserve catalog entries if the creating admin account is deleted (`FR-19`). |
| `PantryItems.initial_quantity`, `remaining_quantity`, `storage_location` | `NOT NULL`, `chk_pantry_initial_quantity` (`> 0`), `chk_pantry_remaining_quantity` (`0 <= remaining <= initial`), `chk_pantry_location_nonblank` | Ensure positive initial lot sizes, prevent over-restoration or negative stock balances, and require a storage location (`FR-05`). |
| `Recipes.title`, `base_servings`, `prep_time_in_minutes`, `instructions`, `status` | `NOT NULL`, `chk_recipes_title_nonblank`, `chk_recipes_base_servings` (`> 0`), `chk_recipes_prep_time`, `chk_recipes_published_instructions` | Require positive servings and optional positive prep time; allow blank instructions on drafts while requiring nonblank instructions on published recipes (`FR-07`). |
| `ShoppingLists.title`, `status`, `updated_at` | `NOT NULL`, `chk_shopping_lists_title_nonblank`, `ENUM('open','archived')`, auto-updating `updated_at` (`003`) | Require a nonblank list title, enforce valid archive lifecycle states, and track last modification time (`FR-11`). |
| `ShoppingListItems.quantity`, `is_purchased`, `purchased_pantry_item_id`, `source_recipe_id` | `chk_shopping_items_quantity` (`> 0`), `chk_shopping_items_is_purchased`, `uq_shopping_items_pantry_lot`, `chk_shopping_items_confirmation`, `fk_shopping_items_source_recipe` (`ON DELETE SET NULL`, `003`) | Enforce positive quantities, one linked lot per confirmed purchase, prohibit linking a pantry lot unless `is_purchased = 1`, and preserve lines if their originating recipe is deleted (`FR-12`–`14`). |
| `ConsumptionEvents.event_type`, `servings_cooked`, `recipe_id` | `chk_consumption_event_shape`, `ON DELETE SET NULL` on `recipe_id` | Require positive `servings_cooked` for cooking events and `NULL` for direct consumption while preserving historical events if a recipe is deleted (`FR-15`–`17`, `FR-19`). |
| `ConsumptionItems.quantity_deducted` | `NOT NULL`, `chk_consumption_items_quantity` (`> 0`), `ON DELETE RESTRICT` on `pantry_item_id` | Guarantee positive lot deductions and prevent deletion of pantry lots referenced by consumption history (`FR-05`, `FR-15`). |
| `RecipeIngredients.required_quantity` | `NOT NULL`, `chk_recipe_ingredients_quantity` (`> 0`) | Require strictly positive ingredient amounts on every recipe line (`FR-08`). |
| `FeedPosts.rating`, `actual_prep_minutes`, `consumption_event_id`, `visibility`, `status` | `uq_feed_posts_consumption_event`, `chk_feed_posts_rating` (`1..5`), `chk_feed_posts_prep_minutes` (`> 0`), `ENUM('public','private')`, `ENUM('active','hidden')` (`004`) | Guarantee at most one verified-cook post per consumption event, valid 1–5 ratings, positive cook durations, and controlled visibility/moderation states. |
| `FeedPostImages.storage_key`, `mime_type`, `file_size_bytes`, `width`, `height`, `display_order`, `is_cover`, `cover_post_id` | `uq_feed_images_storage_key`, `uq_feed_images_post_order`, `uq_feed_images_cover` (`VIRTUAL` generated `cover_post_id`), `chk_feed_images_mime`, `chk_feed_images_size` (`1..5,242,880`), `chk_feed_images_dimensions`, `chk_feed_images_order` (`1..4`), `chk_feed_images_is_cover` (`005`) | Prevent duplicate storage keys or gallery slots, enforce at most 4 validated images (≤ 5 MB) and at most 1 cover image per post while permitting `ON DELETE CASCADE` from `FeedPosts`. |
| `FeedPostLikes` | Composite `PRIMARY KEY (post_id, user_id)`, cascading FKs (`005`) | Enforce at most one like per member per post and clean up automatically on post or account deletion (`FR-19`). |
| `FeedPostComments.body`, `is_deleted`, `parent_comment_id` | `chk_feed_comments_body` (`1..1000` trimmed chars), `chk_feed_comments_is_deleted` (`0` or `1`), cascading FKs (`005`) | Reject blank or oversized comments, constrain soft-delete flags, and cascade deletions cleanly. |

The service layer (`smart_pantry/services/`) enforces rules that span rows or tables through explicit MySQL transactions. Pantry lots, recipe lines, shopping items, and consumption events require compatible measurement dimensions (`u.measurement_type = du.measurement_type`). `CatalogService` blocks changes to unit dimensions and multipliers, as well as changes to an ingredient’s default unit that alter its dimension, while dependent records exist. `RecipeService` requires nonblank instructions and at least one `RecipeIngredients` line before publication. A recipe must be unpublished before deletion. A `FOR UPDATE` row lock and a guard against removing the last ingredient line from an already published recipe are planned.

Owner-scoped access is enforced under `NFR-02`. `PantryService` locks ingredient and unit edits, enforces restoration capacity for referenced lots, and permits deletion only for unreferenced lots with a zero balance. `ShoppingService.confirm_purchase` uses row locks to make purchase confirmation idempotent (`FR-14`, `NFR-08`). `ConsumptionService` uses row locks for FIFO allocation, rolls back the entire transaction when stock is insufficient, and caps the balance restored during a correction or deletion at `initial_quantity` (`FR-15`–`17`, `NFR-09`).

`FeedService` restricts post and image edits to the author, checks ownership and recipe matching for verified-cook posts, limits comment replies to one level, and checks viewer permissions before serving media. The Pillow pipeline in `core/images.py` validates magic bytes and pixel counts, strips EXIF metadata when converting images to WebP, and rolls back disk changes if the database operation fails. `UserRepository.delete_account_cascade` uses a five-step deletion sequence that respects foreign-key constraints (`FR-19`); feed rows cascade from `Users`, and `AccountService.delete_account` deletes the member's feed photo files from disk only after the transaction commits.

### 3.3 Integrity Constraint Verification

Each representative constraint test was run individually in MySQL Workbench against live MySQL 8.0.46. InnoDB automatically rolled back every rejected `INSERT`, leaving **0 invalid rows** in the database.

| Constraint / test | SQL operation or reference | Expected result | Actual result / evidence |
| --- | --- | --- | --- |
| `uq_users_normalized_email` (`UNIQUE`) | `INSERT INTO smart_pantry.Users (user_id, full_name, normalized_email, password_hash) SELECT UUID_TO_BIN(UUID()), 'Dup User', normalized_email, 'hash' FROM smart_pantry.Users LIMIT 1;` | Reject duplicate normalized e-mail (`Error 1062`). | `MySQL Error (1062): Duplicate entry 'admin1@pantrypal.test' for key 'users.uq_users_normalized_email'` (**Figure 3.1**) |
| `chk_pantry_remaining_quantity` (`CHECK`) | `INSERT INTO smart_pantry.PantryItems (user_id, ingredient_id, unit_id, initial_quantity, remaining_quantity, storage_location) SELECT user_id, 1, 1, 100, 150, 'Pantry' FROM smart_pantry.Users LIMIT 1;` | Reject `remaining_quantity > initial_quantity` (`Error 3819`). | `MySQL Error (3819): Check constraint 'chk_pantry_remaining_quantity' is violated.` (**Figure 3.2**) |
| `fk_pantry_ingredient` (`FOREIGN KEY`) | `INSERT INTO smart_pantry.PantryItems (user_id, ingredient_id, unit_id, initial_quantity, remaining_quantity, storage_location) SELECT user_id, 999999, 1, 100, 100, 'Pantry' FROM smart_pantry.Users LIMIT 1;` | Reject nonexistent `ingredient_id` (`Error 1452`). | `MySQL Error (1452): Cannot add or update a child row: a foreign key constraint fails (\`smart_pantry\`.\`pantryitems\`, CONSTRAINT \`fk_pantry_ingredient\` FOREIGN KEY (\`ingredient_id\`) REFERENCES \`ingredients\` (\`ingredient_id\`) ON DELETE RESTRICT ON UPDATE RESTRICT)` (**Figure 3.3**) |
| `chk_consumption_event_shape` (`CHECK`) | `INSERT INTO smart_pantry.ConsumptionEvents (user_id, recipe_id, event_type, servings_cooked) SELECT user_id, NULL, 'direct', 2 FROM smart_pantry.Users LIMIT 1;` | Reject non-`NULL` `servings_cooked` on a `direct` event (`Error 3819`). | `MySQL Error (3819): Check constraint 'chk_consumption_event_shape' is violated.` (**Figure 3.4**) |
| `chk_feed_posts_rating` (`CHECK`) | `INSERT INTO smart_pantry.FeedPosts (author_id, caption, rating) SELECT user_id, 'Rating constraint check', 6 FROM smart_pantry.Users LIMIT 1;` | Reject rating outside `1..5` (`Error 3819`). | `MySQL Error (3819): Check constraint 'chk_feed_posts_rating' is violated.` (**Figure 3.5**) |

**Figure 3.1 — `uq_users_normalized_email` (`MySQL Error 1062`):**

![MySQL Workbench Error 1062 duplicate email](images/sec3_3_constraint_tests.png)

**Figure 3.2 — `chk_pantry_remaining_quantity` (`MySQL Error 3819`):**

![MySQL Workbench Error 3819 pantry remaining quantity](images/sec3_3_constraint_tests2.png)

**Figure 3.3 — `fk_pantry_ingredient` (`MySQL Error 1452`):**

![MySQL Workbench Error 1452 foreign key violation](images/sec3_3_constraint_tests3.png)

**Figure 3.4 — `chk_consumption_event_shape` (`MySQL Error 3819`):**

![MySQL Workbench Error 3819 consumption event shape](images/sec3_3_constraint_tests4.png)

**Figure 3.5 — `chk_feed_posts_rating` (`MySQL Error 3819`):**

![MySQL Workbench Error 3819 feed post rating](images/sec3_3_constraint_tests5.png)

---

## 4. Data Population and Consistency [10 Points]

### 4.1 Data Sources and Population Methods

The project uses only original synthetic data. The dataset combines curated culinary lookup tables (`migrations/002_reference_data.up.sql`, `smart_pantry/seed_data.py`) with a deterministic Python generator (`smart_pantry/seed_generator.py`) that uses the default seed `20261201` and the fixed reference date `2026-12-01`. Migration `002_reference_data.up.sql` inserts the baseline reference rows (`10 Units`, `6 DietaryTags`, `25 Ingredients`). The command `python manage.py seed functional --reset` loads the full **9,262-row** functional dataset across 14 tables. The offline check `python manage.py seed verify-dry-run` reported **0 integrity issues**.

| Table | Source / generation method | Planned rows (M2) | Inserted rows (M3) |
| --- | --- | ---: | ---: |
| `Units` | Curated unit dictionary (`002_reference_data.up.sql` & `seed_data.py`) | 5 | 10 |
| `DietaryTags` | Curated dietary labels (6 in `002_reference_data.up.sql` + 2 in `seed_data.py`) | 8 | 8 |
| `Users` | Fixed-seed Python generator (`seed_generator.py`; 100 members, 2 admins, Argon2id hashes, UUIDv7) | 102 | 102 |
| `UserPreferences` | Fixed-seed 1:1 profile per user (`seed_generator.py`) | 102 | 102 |
| `Ingredients` | Curated original grocery catalog (25 in `002_reference_data.up.sql`, expanded to 120 in `seed_data.py`) | 120 | 120 |
| `PantryItems` | Fixed-seed household lots covering fresh, expiring, expired, depleted & undated stock (`seed_generator.py`) | 3,000 | 3,000 |
| `Recipes` | Fixed-seed original fictional recipes (drafts, published, moderated) (`seed_generator.py`) | 200 | 200 |
| `RecipeIngredients` | Fixed-seed compatible-unit recipe lines (`seed_generator.py`) | 1,600 | 1,600 |
| `UserDietaryTags` | Fixed-seed subset of member dietary preferences (`seed_generator.py`) | 80 | 80 |
| `RecipeDietaryTags` | Ingredient-consistent recipe tag assignments (`seed_generator.py`) | 260 | 260 |
| `ShoppingLists` | Fixed-seed open and archived member shopping lists with `updated_at` (`seed_generator.py`) | 180 | 180 |
| `ShoppingListItems` | Fixed-seed pending, marked, and confirmed lines with distinct lot links, timestamps & `source_recipe_id` (`seed_generator.py`) | 1,200 | 1,200 |
| `ConsumptionEvents` | Fixed-seed cooking and direct consumption headers across months (`seed_generator.py`) | 600 | 600 |
| `ConsumptionItems` | Fixed-seed positive FIFO lot deductions (`created_at, pantry_item_id`) preserving lot balance invariants (`seed_generator.py`) | 1,800 | 1,800 |
| `FeedPosts`, `FeedPostImages`, `FeedPostLikes`, `FeedPostComments` *(4 implemented Extended ER tables)* | Created interactively through `/feed` routes & verified in `tests/test_feed.py` *(not pre-seeded by `seed_generator.py`)* | *N/A (post-M2)* | 0 *(runtime)* |
| `Allergens`, `IngredientAllergens`, `IngredientDietaryTags`, `SavedRecipes`, `FeedPostBookmarks`, `UserFollows` *(6 planned Extended ER tables)* | Planned seed extension following migration `006+` | *N/A (post-M2)* | 0 |

Among the 14 Milestone 2 tables, only the planned row count for `Units` changed. It increased from 5 to 10 (`g`, `kg`, `mg`, `ml`, `l`, `tsp`, `tbsp`, `cup`, `pc`, `dozen`) to support realistic recipe measurements. For migration `003`, `seed_generator.py` also populates `ShoppingLists.updated_at` and `ShoppingListItems.{source_recipe_id, created_at, updated_at}` and validates `source_recipe_id` integrity.

The live database in Section 4.3 includes the 9,262-row functional dataset, the optional `100,000`-row pantry and `50,000`-line recipe benchmark fixtures generated by `smart_pantry/seed_generator.py`, and the cooking-feed rows created in Section 7.3. It contains `103,001` `PantryItems` rows (`103,000` before the live purchase confirmation plus `1` confirmed row; `AUTO_INCREMENT` values are never reused, so that lot received `pantry_item_id = 103002`), `5,200` `Recipes` rows, and `51,600` `RecipeIngredients` rows. The scripts `demo/01_synthetic_data.sql` and `demo/02_queries.sql` provide a repeatable, standalone MySQL Workbench walkthrough wrapped in `START TRANSACTION; ... ROLLBACK;`.

### 4.2 Data Population Implementation

Data population uses two deterministic, idempotent stages in `manage.py`.

1. **Schema and reference migrations (`migrations/001`–`005`).** The command `python manage.py db upgrade` automatically applies the migrations to create all 18 implemented tables, add the audit columns from migration `003`, and seed the baseline units (IDs `1..10`), dietary tags (`1..6`), and 25 core ingredients (`1..25`).
2. **Functional and benchmark seeding (`smart_pantry/seed_data.py`, `smart_pantry/seed_generator.py`).** The commands below call `validate_dataset_integrity()` to check referential, ownership, unit-dimension, `source_recipe_id`, and quantity invariants. They then use `cursor.executemany` to run batch parameterized `INSERT` statements in a single transaction, inserting parent rows before child rows.

```powershell
# Apply schema + reference data migrations
python manage.py db upgrade

# Offline integrity verification of generated functional dataset
python manage.py seed verify-dry-run

# Reset transactional tables in reverse FK order and load all 14 tables
python manage.py seed functional --reset

# Optional scale benchmark fixtures (NFR-04 / NFR-05)
python manage.py seed benchmark-pantry --rows 100000
python manage.py seed benchmark-recipes --lines 50000
```

Representative SQL from `migrations/002_reference_data.up.sql`:

```sql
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
    (1, 'Vegan'), (2, 'Vegetarian'), (3, 'Gluten-Free'),
    (4, 'Dairy-Free'), (5, 'Nut-Free'), (6, 'Egg-Free');
```

Representative batch insertion from `smart_pantry/seed_generator.py` (`load_functional_dataset`):

```python
with connection.cursor() as cursor:
    cursor.executemany(
        """
        INSERT INTO Users (
            user_id, full_name, normalized_email, password_hash,
            role, is_active, token_version, created_at, updated_at
        )
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
        """,
        [
            (
                u["user_id_bytes"], u["full_name"], u["normalized_email"],
                u["password_hash"], u["role"], u["is_active"],
                u["token_version"], u["created_at"], u["updated_at"],
            )
            for u in dataset.users
        ],
    )
    # ... (UserPreferences, Ingredients, UserDietaryTags, Recipes, RecipeIngredients, RecipeDietaryTags) ...
    cursor.executemany(
        """
        INSERT INTO PantryItems (
            pantry_item_id, user_id, ingredient_id, unit_id,
            initial_quantity, remaining_quantity, storage_location,
            expiration_date, created_at, updated_at
        )
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        """,
        [
            (
                p["pantry_item_id"], p["user_id_bytes"], p["ingredient_id"],
                p["unit_id"], p["initial_quantity"], p["remaining_quantity"],
                p["storage_location"], p["expiration_date"],
                p["created_at"], p["updated_at"],
            )
            for p in dataset.pantry_items
        ],
    )
```

### 4.3 Data Consistency and Evidence

The populated dataset satisfies the foreign-key, ownership, unit-dimension, and lot-balance invariants.

1. **Multi-unit consistency.** All `51,600` `RecipeIngredients` rows and `103,001` `PantryItems` rows use units that can be converted to canonical base units (`incompatible_recipe_units = 0`). Conversion allows the application to combine pantry quantities recorded in different units (`kg` and `g`, `l` and `ml`) and calculate recipe shortages.
2. **Lot balances and purchase links.** Every pantry lot satisfies `0 <= remaining_quantity <= initial_quantity` (`invalid_pantry_balances = 0`). Every confirmed `ShoppingListItems.purchased_pantry_item_id` points to a `PantryItems` lot for the same owner and ingredient (`mismatched_confirmed_lots = 0`).
3. **References across modules.** The sampled `PantryItems` rows join to their corresponding `Users`, `Ingredients`, and `Units` rows. These references support owner-scoped filtering, expiry alerts, shopping confirmation, and verified-cook feed posts.

**Figure 4.1 — Exact row counts across all 18 implemented domain tables (`Result #2`, 18 rows):**

![MySQL Workbench 18-table row counts](images/sec4_3_row_counts_and_consistency.png)

**Figure 4.2 — Multi-table `JOIN` sample (`PantryItems` × `Users` × `Ingredients` × `Units`, `Result #3`, 8 rows):**

![MySQL Workbench joined pantry sample](images/sec4_3_row_counts_and_consistency2.png)

**Figure 4.3 — Cross-table consistency verification (`Result #4`: `0` invalid pantry balances, `0` mismatched confirmed shopping lots, `0` incompatible recipe units):**

![MySQL Workbench zero-violation consistency check](images/sec4_3_row_counts_and_consistency3.png)



---

## 5. Flask Application Structure and Configuration [10 Points]

### 5.1 Implemented Technology Stack

| Component | Technology / library used |
| --- | --- |
| Back-end framework | Python 3.11+, Flask 3.1.3 (Application Factory + Blueprints; layered MVC architecture) |
| Relational DBMS | MySQL 8.0.46 (InnoDB; MySQL ≥ 8.0.16 enforced; no SQLite) |
| Database driver | `mysqlclient` (`>=2.2,<3`, `MySQLdb` with `DictCursor`, handwritten parameterized `%s` SQL; no ORM) |
| Front-end technologies | HTML5, Bulma CSS 1.0.4, custom stylesheet (`static/css/site.css`), vanilla JavaScript (`static/js/navbar.js`, `static/js/shopping.js`) |
| Template engine | Jinja2 (bundled with Flask; server-rendered views with shared `layout.html` and `_form_macros.html`) |
| Additional libraries | `python-dotenv` (`>=1.0,<2`), `argon2-cffi` (`>=23.1,<26`, Argon2id password hashing), `PyJWT` (`>=2.9,<3`, `HS256` signed JWT cookies), `Pillow` (`>=11,<13`, server-side image validation, EXIF stripping, resizing & WebP re-encoding for feed uploads), `itsdangerous` (timed CSRF tokens), `decimal.Decimal` (exact numeric math), `unittest` (test suite) |

### 5.2 Flask Project Structure

```text
smart-pantry-platform/
├── manage.py                           # CLI for migrations, seeding, benchmarks, and dev server
├── requirements.txt                    # Pinned Python dependencies (Flask, mysqlclient, Pillow, etc.)
├── .env.example                        # Template for environment-backed settings (no secrets)
├── demo/
│   ├── 01_synthetic_data.sql           # Standalone MySQL Workbench synthetic demo schema/data
│   └── 02_queries.sql                  # Repeatable 16-query shopping & dietary verification script
├── migrations/
│   ├── 001_initial_schema.{up,down}.sql       # 14-table M2 baseline InnoDB schema DDL
│   ├── 002_reference_data.{up,down}.sql       # Stable Units, DietaryTags, and 25 core Ingredients
│   ├── 003_shopping_audit_columns.{up,down}.sql # ShoppingLists/ShoppingListItems timestamps & source_recipe_id
│   ├── 004_feed_posts.{up,down}.sql           # FeedPosts table (verified-cook link, moderation)
│   └── 005_feed_post_interactions.{up,down}.sql # FeedPostImages, FeedPostLikes, FeedPostComments
├── scripts/
│   └── backup_restore.py               # Logical MySQL dump/restore helper
├── smart_pantry/
│   ├── __init__.py                     # Exports create_app()
│   ├── __main__.py                     # `python -m smart_pantry` server entrypoint
│   ├── app.py                          # Flask application factory & 8 Blueprint registrations
│   ├── config.py                       # Environment-backed Config (DB, JWT, CSRF, FEED_UPLOAD_DIR)
│   ├── seed_data.py                    # Curated units, dietary tags, and 120 ingredients
│   ├── seed_generator.py               # Deterministic functional & benchmark dataset loaders
│   ├── benchmark.py                    # p95 latency benchmark & MySQL EXPLAIN analyzer
│   ├── core/
│   │   ├── database.py                 # mysqlclient connection, g.db lifecycle, transaction()
│   │   ├── errors.py                   # ApplicationError hierarchy & HTML/JSON error handlers
│   │   ├── identifiers.py              # RFC 9562 UUIDv7 generation & BINARY(16) codecs
│   │   ├── images.py                   # Pillow upload decoding, EXIF strip, WebP re-encoding & disk I/O
│   │   ├── migration_runner.py         # Ordered .up.sql/.down.sql runner & schema_migrations
│   │   └── security.py                 # Argon2id, HttpOnly JWT cookies, CSRF, RBAC decorators
│   ├── models/                         # Domain dataclasses & validators (account, consumption, feed, pantry, recipe, shopping)
│   ├── repositories/                   # Handwritten SQL (user, preference, catalog, consumption, feed, pantry, recipe, shopping)
│   ├── services/                       # Transaction-owning workflows (account, catalog, consumption, feed, pantry, recipe, shopping)
│   └── controllers/                    # Flask Blueprints (main, auth, admin, feed, ingredients, pantry, recipes, shopping)
├── templates/
│   ├── layout.html, home.html, error.html, _form_macros.html
│   ├── auth/                           # register.html, login.html, account.html
│   ├── admin/                          # users.html
│   ├── feed/                           # index.html, show.html, _card.html
│   ├── ingredients/                    # index.html, detail.html, form.html, units.html, unit_form.html
│   ├── pantry/                         # index.html, form.html
│   ├── recipes/                        # index.html, mine.html, detail.html, form.html
│   └── shopping/                       # index.html, show.html, shortages.html, _recipe_form.html
├── static/
│   ├── css/site.css                    # Custom responsive styling layered over Bulma
│   └── js/                             # navbar.js, shopping.js
├── tests/                              # Offline unit/controller/security tests & live MySQL tests (incl. test_consumption, test_feed)
└── docs/                               # Canonical .docx specs, er_diagram.md, Milestone3.md, architecture docs
```

Controllers parse HTTP form, JSON, and multipart input, enforce `@login_required` and `@role_required` as well as CSRF checks, and delegate to services. Services define MySQL transaction boundaries (`with transaction():`) and enforce business rules that span tables. Repositories hold all handwritten parameterized SQL and leave commits to the service layer.

### 5.3 Application Configuration

`smart_pantry/config.py` uses `python-dotenv` to load configuration from `.env`, which Git ignores. Environment variables supply secrets (`SECRET_KEY`, `DB_PASSWORD`) and host, port, and upload settings, with safe defaults for local use. The `HttpOnly` and `SameSite=Lax` cookie protections are enabled by default, and `COOKIE_SECURE` controls `SESSION_COOKIE_SECURE`. `MAX_CONTENT_LENGTH` limits multipart feed uploads to 21 MB. Larger requests receive `HTTP 413`.

```python
# Excerpt from smart_pantry/config.py (sensitive values supplied via .env)
class Config:
    SECRET_KEY = os.getenv("SECRET_KEY", "dev-only-change-me")
    DEBUG = _as_bool(os.getenv("FLASK_DEBUG"), default=False)

    DB_HOST = os.getenv("DB_HOST", "127.0.0.1")
    DB_PORT = int(os.getenv("DB_PORT", "3306"))
    DB_NAME = os.getenv("DB_NAME", "smart_pantry")
    DB_USER = os.getenv("DB_USER", "smart_pantry_app")
    DB_PASSWORD = os.getenv("DB_PASSWORD", "")
    DB_CONNECT_TIMEOUT = int(os.getenv("DB_CONNECT_TIMEOUT", "5"))

    JWT_COOKIE_NAME = os.getenv("JWT_COOKIE_NAME", "pantry_access_token")
    JWT_EXPIRATION_SECONDS = int(os.getenv("JWT_EXPIRATION_SECONDS", "1800"))
    JWT_ALGORITHM = "HS256"

    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = _as_bool(os.getenv("COOKIE_SECURE"), default=False)

    CSRF_COOKIE_NAME = os.getenv("CSRF_COOKIE_NAME", "pantry_csrf_token")
    CSRF_MAX_AGE_SECONDS = int(os.getenv("CSRF_MAX_AGE_SECONDS", "7200"))

    # Cooking feed images (FeedPostImages): bytes on disk, metadata in MySQL.
    FEED_UPLOAD_DIR = Path(os.getenv("FEED_UPLOAD_DIR", str(ROOT_DIR / "uploads" / "feed")))
    # Four 5 MB images plus form fields; larger requests get HTTP 413.
    MAX_CONTENT_LENGTH = 21 * 1024 * 1024
```

In `smart_pantry/app.py`, the `create_app()` factory registers database teardown, authentication and CSRF hooks, centralized error handlers, optional service overrides for testing, and all eight Flask blueprints.

```python
# Source: smart_pantry/app.py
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
    return app
```

Local setup uses `pip install -r requirements.txt` to install dependencies and `python manage.py db upgrade` to apply migrations. The application can then be started with `python manage.py run`, `flask --app smart_pantry run --debug`, or `python -m smart_pantry`.

---

## 6. Database Connectivity and Raw SQL Integration [15 Points]

### 6.1 Database Connection Implementation

The database layer in `smart_pantry/core/database.py` uses `mysqlclient` (`MySQLdb`) with `charset="utf8mb4"`, `use_unicode=True`, `DictCursor`, and `autocommit=False`. On the first database access within a Flask request, `get_db()` opens a connection and stores it in `flask.g.db`. When Flask tears down the application context, `close_db()` rolls back any uncommitted work and closes the connection. For multi-statement writes, the `transaction()` context manager commits all repository operations together or rolls them back together.

```python
# Source: smart_pantry/core/database.py
from contextlib import contextmanager
from typing import Iterator
from flask import current_app, g


def _mysql_driver():
    try:
        import MySQLdb
        import MySQLdb.cursors
    except ImportError as exc:  # pragma: no cover - depends on local setup
        raise RuntimeError(
            "mysqlclient is not installed. Run: pip install -r requirements.txt"
        ) from exc
    return MySQLdb, MySQLdb.cursors


def connect_from_config(config):
    """Open a UTF-8 MySQL connection using a Flask-style config mapping."""
    mysql, cursors = _mysql_driver()
    return mysql.connect(
        host=config["DB_HOST"],
        port=int(config["DB_PORT"]),
        user=config["DB_USER"],
        passwd=config["DB_PASSWORD"],
        db=config["DB_NAME"],
        charset="utf8mb4",
        use_unicode=True,
        connect_timeout=int(config["DB_CONNECT_TIMEOUT"]),
        cursorclass=cursors.DictCursor,
        autocommit=False,
    )


def get_db():
    """Return one lazily-created database connection per Flask request."""
    if "db" not in g:
        g.db = connect_from_config(current_app.config)
    return g.db


def close_db(_error=None) -> None:
    """Roll back unfinished work and close the request connection."""
    connection = g.pop("db", None)
    if connection is None:
        return
    try:
        connection.rollback()
    finally:
        connection.close()


@contextmanager
def transaction(connection=None) -> Iterator:
    """Commit a service operation or roll it back completely on failure."""
    connection = connection or get_db()
    try:
        yield connection
    except Exception:
        connection.rollback()
        raise
    else:
        connection.commit()


def init_app(app) -> None:
    app.teardown_appcontext(close_db)
```

### 6.2 Raw SQL Query Implementation

Every database operation in Flask uses handwritten parameterized SQL (`%s` placeholders) and draws `ORDER BY` clauses from an allowlist. All six queries planned for Milestone 2 (**Q-01 through Q-06**) are implemented. Live Flask routes call **Q-01 through Q-04** and the new **Cooking Feed queries (`Feed-01`–`Feed-03`)**. `ConsumptionRepository` and `ConsumptionService` implement **Q-05** for transactional FIFO consumption allocation (`FR-15`–`17`) and **Q-06** for monthly consumption and most-cooked recipe summaries (`FR-18`). Both are covered by `tests/test_consumption.py`. The corresponding Flask routes and templates are pending.

| Query ID / purpose | Related FR ID(s) | Tables involved | SQL operation | Source file |
| --- | --- | --- | --- | --- |
| Q-01: Compatible-unit pantry totals, expiry classification & status counts | FR-05, FR-06 | `PantryItems`, `Ingredients`, `Units`, `UserPreferences` | `SELECT` (`SUM`/`CASE`, `MIN`, `GROUP BY`) | `smart_pantry/repositories/pantry_repository.py` |
| Q-02: Visible recipe search with multi-tag dietary filtering | FR-03, FR-09 | `Recipes`, `RecipeDietaryTags`, `DietaryTags` *(default tags loaded via `UserPreferences`/`UserDietaryTags`)* | `SELECT` (nested `NOT EXISTS`, allowlisted `ORDER BY`) | `smart_pantry/repositories/recipe_repository.py` |
| Q-03: Pantry-to-recipe matching & soon-expiring stock ranking | FR-06, FR-08, FR-10 | `Recipes`, `RecipeIngredients`, `PantryItems`, `Ingredients`, `Units`, `RecipeDietaryTags` *(preferences via `UserPreferences`/`UserDietaryTags`)* | `SELECT` (CTEs, `SUM() OVER (ROWS UNBOUNDED PRECEDING) - lot` FIFO window, `LEFT JOIN`) | `smart_pantry/repositories/recipe_repository.py` |
| Q-04: Recipe shortage computation for selected servings | FR-08, FR-10, FR-13 | `Recipes`, `RecipeIngredients`, `PantryItems`, `Ingredients`, `Units`, `ShoppingListItems` | `SELECT` (CTEs `needed`/`stock`, `GREATEST`) | `smart_pantry/repositories/shopping_repository.py`, `recipe_repository.py` |
| Q-05: Row-locked FIFO consumption allocation, deduction & correction/rollback | FR-15, FR-16, FR-17, NFR-09 | `PantryItems`, `Units`, `Ingredients`, `Recipes`, `RecipeIngredients`, `ConsumptionEvents`, `ConsumptionItems` | `SELECT ... FOR UPDATE`, CTE + `FOR SHARE OF p` + `SUM() OVER()`, `INSERT`, `UPDATE`, `DELETE` | `smart_pantry/repositories/consumption_repository.py` |
| Q-06: Monthly consumption counts, default-unit ingredient totals & most-cooked recipes | FR-18 | `ConsumptionEvents`, `ConsumptionItems`, `PantryItems`, `Ingredients`, `Units`, `Recipes` | `SELECT` (`COUNT`, `SUM`, `GROUP BY`, `ORDER BY`) | `smart_pantry/repositories/consumption_repository.py` |
| Auth-01: Atomic account registration with default preferences | FR-01 | `Users`, `UserPreferences` | `INSERT` (transactional) | `smart_pantry/repositories/user_repository.py` |
| Auth-02: FK-safe account deletion preserving catalog & others' history | FR-19 | `ConsumptionEvents`, `ShoppingLists`, `PantryItems`, `Recipes`, `Users` | `DELETE` (5-step ordered) | `smart_pantry/repositories/user_repository.py` |
| Cat-01: Ingredient search & reference-guarded unit maintenance | FR-04 | `Ingredients`, `Units`, `PantryItems`, `RecipeIngredients`, `ShoppingListItems` | `SELECT`, `INSERT`, `UPDATE`, `DELETE` | `smart_pantry/repositories/catalog_repository.py` |
| Pantry-01: Deferred-join paginated pantry lot listing | FR-05 | `PantryItems`, `Ingredients`, `Units`, `ConsumptionItems`, `ShoppingListItems` | `SELECT` (deferred join + `LIMIT`/`OFFSET`) | `smart_pantry/repositories/pantry_repository.py` |
| Shop-01: Locked idempotent purchase confirmation & recipe-source merge | FR-12, FR-14 | `ShoppingLists`, `ShoppingListItems`, `PantryItems`, `Recipes` | `SELECT ... FOR UPDATE`, `INSERT`, `UPDATE` | `smart_pantry/repositories/shopping_repository.py` |
| Feed-01: Visibility-filtered feed stream with aggregate subqueries | Extended ER | `FeedPosts`, `Users`, `Recipes`, `FeedPostImages`, `FeedPostLikes`, `FeedPostComments` | `SELECT` (correlated `COUNT`/`EXISTS`, `LEFT JOIN`, `LIMIT`/`OFFSET`) | `smart_pantry/repositories/feed_repository.py` |
| Feed-02: Atomic post/image creation, cover switch & viewer-authorized media lookup | Extended ER | `FeedPosts`, `FeedPostImages`, `ConsumptionEvents`, `Recipes` | `SELECT ... FOR UPDATE`, `INSERT`, two-step `UPDATE`, `DELETE` | `smart_pantry/repositories/feed_repository.py` |
| Feed-03: Idempotent like toggle & threaded comment soft-deletion | Extended ER | `FeedPosts`, `FeedPostLikes`, `FeedPostComments` | `INSERT ... ON DUPLICATE KEY UPDATE`, `DELETE`, `UPDATE` (`is_deleted = 1`) | `smart_pantry/repositories/feed_repository.py` |

**Example 1. Q-01 compatible-unit usable pantry aggregation (`smart_pantry/repositories/pantry_repository.py`).** `build_aggregation_query()` constructs a parameterized query that converts every compatible lot belonging to the user to its ingredient’s default unit. The query returns usable, available, expiring, and expired totals, along with lot counts and the earliest usable expiration date. `aggregate_usable_inventory()` executes it on the request connection.

```python
# Excerpt from PantryRepository.build_aggregation_query() & aggregate_usable_inventory()
sql = f"""
    SELECT
        i.ingredient_id,
        i.name AS ingredient_name,
        i.category AS ingredient_category,
        du.unit_id AS canonical_unit_id,
        du.symbol AS canonical_unit_symbol,
        du.measurement_type,
        COALESCE(SUM(CASE
            WHEN p.remaining_quantity > 0
             AND (p.expiration_date IS NULL OR p.expiration_date >= %s)
             AND u.measurement_type = du.measurement_type
            THEN (p.remaining_quantity * u.base_multiplier) / du.base_multiplier
            ELSE 0 END), 0) AS usable_quantity,
        COALESCE(SUM(CASE
            WHEN p.remaining_quantity > 0
             AND (p.expiration_date IS NULL OR p.expiration_date > %s)
             AND u.measurement_type = du.measurement_type
            THEN (p.remaining_quantity * u.base_multiplier) / du.base_multiplier
            ELSE 0 END), 0) AS available_quantity,
        COALESCE(SUM(CASE
            WHEN p.remaining_quantity > 0
             AND p.expiration_date IS NOT NULL
             AND p.expiration_date >= %s
             AND p.expiration_date <= %s
             AND u.measurement_type = du.measurement_type
            THEN (p.remaining_quantity * u.base_multiplier) / du.base_multiplier
            ELSE 0 END), 0) AS expiring_quantity,
        COALESCE(SUM(CASE
            WHEN p.remaining_quantity > 0
             AND p.expiration_date IS NOT NULL
             AND p.expiration_date < %s
             AND u.measurement_type = du.measurement_type
            THEN (p.remaining_quantity * u.base_multiplier) / du.base_multiplier
            ELSE 0 END), 0) AS expired_quantity,
        -- ... (usable, expiring, expired, depleted, unknown-expiry & incompatible lot counts) ...
        MIN(CASE
            WHEN p.remaining_quantity > 0
             AND p.expiration_date IS NOT NULL
             AND p.expiration_date >= %s
             AND u.measurement_type = du.measurement_type
            THEN p.expiration_date
            ELSE NULL END) AS earliest_usable_expiry
    FROM PantryItems p
    INNER JOIN Ingredients i ON i.ingredient_id = p.ingredient_id
    INNER JOIN Units u ON u.unit_id = p.unit_id
    INNER JOIN Units du ON du.unit_id = i.default_unit_id
    {where_clause}
    GROUP BY
        i.ingredient_id, i.name, i.category,
        du.unit_id, du.symbol, du.measurement_type
    ORDER BY
        (earliest_usable_expiry IS NULL) ASC,
        earliest_usable_expiry ASC,
        i.name ASC,
        i.ingredient_id ASC
"""
# Executed in PantryRepository.aggregate_usable_inventory():
with connection.cursor() as cursor:
    cursor.execute(sql, params)
    return [_row_to_ingredient_total(row) for row in cursor.fetchall()]
```

**Example 2. Q-02 visible recipe search with a relational-division tag filter (`smart_pantry/repositories/recipe_repository.py`).** The query shows drafts only to their authors and escapes `LIKE` wildcards. It uses nested `NOT EXISTS` clauses to require every requested dietary tag and selects the `ORDER BY` clause from `_SORT_SQL`.

```python
if required_tag_ids:
    conditions.append(
        f"""NOT EXISTS (
            SELECT 1 FROM ({_tag_union(required_tag_ids)}) rt
            WHERE NOT EXISTS (
                SELECT 1 FROM RecipeDietaryTags rdt
                WHERE rdt.recipe_id = r.recipe_id AND rdt.tag_id = rt.tag_id
            )
        )"""
    )
    params.extend(int(tag_id) for tag_id in required_tag_ids)

with connection.cursor() as cursor:
    cursor.execute(
        f"""SELECT {_RECIPE_COLUMNS} FROM Recipes r
            WHERE {where_sql}
            ORDER BY {_SORT_SQL[sort_order]}
            LIMIT %s OFFSET %s""",
        (*params, limit, offset),
    )
    rows = cursor.fetchall()
```

**Example 3. Q-04 scaled recipe shortage calculation (`smart_pantry/repositories/shopping_repository.py`).** The query scales ingredient requirements to the requested number of servings in base units, then compares them with unexpired pantry stock in compatible units.

```python
with connection.cursor() as cursor:
    cursor.execute(
        """
        WITH needed AS (
            SELECT ri.ingredient_id,
                   ROUND(ri.required_quantity * %s / r.base_servings, 6)
                       * u.base_multiplier AS base_quantity
            FROM Recipes r
            JOIN RecipeIngredients ri ON ri.recipe_id = r.recipe_id
            JOIN Units u ON u.unit_id = ri.unit_id
            WHERE r.recipe_id = %s AND (r.status = 'published' OR r.author_id = %s)
        ),
        stock AS (
            SELECT p.ingredient_id, SUM(p.remaining_quantity * u.base_multiplier) AS base_quantity
            FROM PantryItems p
            JOIN Units u ON u.unit_id = p.unit_id
            JOIN Ingredients g ON g.ingredient_id = p.ingredient_id
            JOIN Units d ON d.unit_id = g.default_unit_id
            WHERE p.user_id = %s AND p.remaining_quantity > 0
              AND (p.expiration_date IS NULL OR p.expiration_date >= %s)
              AND u.measurement_type = d.measurement_type
            GROUP BY p.ingredient_id
        )
        SELECT n.ingredient_id, g.name AS ingredient_name, d.unit_id, d.symbol AS unit_symbol,
               d.base_multiplier, n.base_quantity AS required_base,
               COALESCE(s.base_quantity, 0) AS available_base,
               GREATEST(n.base_quantity - COALESCE(s.base_quantity, 0), 0) AS missing_base
        FROM needed n
        JOIN Ingredients g ON g.ingredient_id = n.ingredient_id
        JOIN Units d ON d.unit_id = g.default_unit_id
        LEFT JOIN stock s ON s.ingredient_id = n.ingredient_id
        ORDER BY n.ingredient_id
        """,
        (servings, recipe_id, uuid_to_db(user_id), uuid_to_db(user_id), current_date),
    )
```

**Example 4. Atomic account registration (`smart_pantry/repositories/user_repository.py`).** The repository inserts the `Users` and `UserPreferences` rows in the transaction opened by `AccountService.register()`. It translates MySQL error `1062` into an application `ConflictError`.

```python
raw_id = uuid_to_db(user_id)
with connection.cursor() as cursor:
    cursor.execute(
        "INSERT INTO Users (user_id, full_name, normalized_email, password_hash, role) VALUES (%s, %s, %s, %s, %s)",
        (raw_id, full_name, normalized_email, password_hash, role),
    )
    cursor.execute(
        "INSERT INTO UserPreferences (user_id) VALUES (%s)",
        (raw_id,),
    )
```

**Example 5. Q-05 row-locked FIFO consumption allocation (`smart_pantry/repositories/consumption_repository.py`).** `lock_candidate_lots()` first acquires `FOR UPDATE` row locks. `fifo_allocations()` then reads committed balances with `FOR SHARE OF p` and allocates deductions in strict FIFO order (`created_at, pantry_item_id`). It uses a running window sum that avoids the MySQL 8.0 single-row frame bug.

```sql
-- Excerpt from ConsumptionRepository.fifo_allocations()
WITH requirements AS (
    -- Parameterized SELECT %s AS ingredient_id, CAST(%s AS CHAR(16)) AS measurement_type,
    -- CAST(%s AS DECIMAL(30,12)) AS required_base_quantity (UNION ALL per ingredient)
),
eligible_lots AS (
    SELECT p.pantry_item_id, p.ingredient_id,
           p.created_at, u.base_multiplier,
           r.required_base_quantity,
           p.remaining_quantity
               + COALESCE(old_ci.quantity_deducted, 0)
                   AS restored_quantity,
           (p.remaining_quantity
               + COALESCE(old_ci.quantity_deducted, 0))
               * u.base_multiplier AS available_base
    FROM PantryItems p
    JOIN Units u ON u.unit_id = p.unit_id
    JOIN requirements r
      ON r.ingredient_id = p.ingredient_id
     AND r.measurement_type = u.measurement_type
    LEFT JOIN ConsumptionItems old_ci
      ON old_ci.pantry_item_id = p.pantry_item_id
     AND old_ci.event_id = %s
    WHERE p.user_id = %s
      AND p.pantry_item_id IN (%s /* , ... */)
      AND (p.expiration_date IS NULL OR p.expiration_date >= %s)
      AND p.remaining_quantity
              + COALESCE(old_ci.quantity_deducted, 0) > 0
    FOR SHARE OF p
),
ranked_lots AS (
    SELECT eligible_lots.*,
           SUM(available_base) OVER (
               PARTITION BY ingredient_id
               ORDER BY created_at, pantry_item_id
               ROWS UNBOUNDED PRECEDING
           ) - available_base AS prior_base
    FROM eligible_lots
),
allocated_lots AS (
    SELECT ranked_lots.*,
           LEAST(
               available_base,
               GREATEST(required_base_quantity - prior_base, 0)
           ) AS allocated_base
    FROM ranked_lots
)
SELECT pantry_item_id,
       ROUND(allocated_base / base_multiplier, 6) AS quantity
FROM allocated_lots
WHERE allocated_base > 0
ORDER BY ingredient_id, created_at, pantry_item_id
```

**Example 6. Q-06 monthly ingredient consumption totals (`smart_pantry/repositories/consumption_repository.py`).** The query expresses all deductions in `[start_at, end_at)` in each ingredient’s canonical default unit (`du.base_multiplier`) and sums them by ingredient. `ConsumptionService.monthly_report()` combines those totals with `monthly_event_counts()` and `monthly_recipe_frequencies()`.

```sql
-- Source: ConsumptionRepository.monthly_ingredient_totals()
SELECT i.ingredient_id, i.name AS ingredient_name,
       du.unit_id, du.symbol AS unit_symbol,
       SUM(ci.quantity_deducted * lu.base_multiplier)
           / du.base_multiplier AS quantity
FROM ConsumptionEvents e
JOIN ConsumptionItems ci ON ci.event_id = e.event_id
JOIN PantryItems p
  ON p.pantry_item_id = ci.pantry_item_id
 AND p.user_id = e.user_id
JOIN Ingredients i ON i.ingredient_id = p.ingredient_id
JOIN Units lu ON lu.unit_id = p.unit_id
JOIN Units du ON du.unit_id = i.default_unit_id
WHERE e.user_id = %s
  AND e.consumed_at >= %s AND e.consumed_at < %s
GROUP BY i.ingredient_id, i.name, du.unit_id, du.symbol, du.base_multiplier
ORDER BY i.name, i.ingredient_id
```

**Example 7. Cooking feed visibility and aggregate subqueries (`smart_pantry/repositories/feed_repository.py`).** The query returns posts visible to the viewer (`author_id = viewer` or `status = 'active' AND visibility = 'public'`) and hides draft recipe titles from other members. It also returns the current like count, the count of non-deleted comments, whether the viewer liked the post, and the cover image key.

```sql
-- Source: FeedRepository (_POST_SELECT + _VISIBLE_TO_VIEWER)
SELECT p.post_id, p.author_id, u.full_name AS author_name,
       p.recipe_id, r.title AS recipe_title, p.consumption_event_id,
       p.caption, p.rating, p.actual_prep_minutes, p.visibility, p.status,
       p.created_at, p.updated_at,
       (SELECT COUNT(*) FROM FeedPostLikes fl WHERE fl.post_id = p.post_id) AS like_count,
       (SELECT COUNT(*) FROM FeedPostComments fc
         WHERE fc.post_id = p.post_id AND fc.is_deleted = 0) AS comment_count,
       EXISTS (SELECT 1 FROM FeedPostLikes vl
                WHERE vl.post_id = p.post_id AND vl.user_id = %s) AS liked_by_viewer,
       (SELECT fi.storage_key FROM FeedPostImages fi
         WHERE fi.post_id = p.post_id
         ORDER BY fi.is_cover DESC, fi.display_order ASC
         LIMIT 1) AS cover_storage_key
FROM FeedPosts p
JOIN Users u ON u.user_id = p.author_id
LEFT JOIN Recipes r ON r.recipe_id = p.recipe_id
     AND (r.status = 'published' OR r.author_id = %s)
WHERE (p.author_id = %s OR (p.status = 'active' AND p.visibility = 'public'))
ORDER BY p.created_at DESC, p.post_id DESC
LIMIT %s OFFSET %s
```

### 6.3 Database Connectivity Verification

The screenshots show the running Flask application querying MySQL 8.0.46 through `mysqlclient` (`DictCursor`). The application executes handwritten SQL with `%s` placeholders and returns both server-rendered HTML and JSON.

- **Figure 6.1 (`GET /pantry` in Google Chrome).** The authenticated request from demo member Mert Demir (`member002@pantrypal.test`) calls `PantryService.inventory_summary()`. The service runs raw SQL through `PantryRepository.get_status_counts()`, `PantryRepository.build_list_queries()`, and **Q-01** (`build_aggregation_query()`). The page reports `557` lots in total, with `489` available, `30` expiring within the `14`-day alert window set in `UserPreferences`, and `38` expired lots excluded from usable totals. Examples of totals converted to canonical units include `Green Beans: 3725 g`, `Rolled Oats: 1800 g`, and `Kefir: 1653.75 ml`.
- **Figure 6.2 (Flask JSON API and Werkzeug request log).** Authenticated `curl` requests return JSON from `GET /pantry/summary` (the **Q-01** result) and `GET /ingredients?q=Tomato` (the `Cat-01` catalog search). The screenshot also shows Werkzeug log entries for `HTTP 200` and `HTTP 201` recorded during requests that ran MySQL transactions.

**Figure 6.1 — Google Chrome rendering `GET /pantry` populated directly from MySQL 8.0.46 (`Q-01` usable totals & expiry counts):**

![Chrome GET /pantry output](images/sec6_3_chrome_pantry.png)

**Figure 6.2 — Live Flask JSON responses (`GET /pantry/summary`, `GET /ingredients?q=Tomato`) and Werkzeug HTTP access log:**

![Flask JSON API and request logs](images/sec6_3_flask_json_and_logs.png)



---

## 7. Flask Routes and Application Endpoints [20 Points]

### 7.1 Implemented Routes and Endpoints

All implemented routes can return server-rendered Jinja HTML. Catalog, pantry, shopping, and feed routes also support JSON when the request includes `Accept: application/json` or a JSON body.

| Route | HTTP method | View function | FR ID(s) | DB operation | Status |
| --- | --- | --- | --- | --- | --- |
| `/` | GET | `home_page()` | — | None (public landing) | Implemented |
| `/auth/register` | GET, POST | `auth.register()` | FR-01 | `INSERT` (`Users`, `UserPreferences`) | Implemented |
| `/auth/login` | GET, POST | `auth.login()` | FR-02 | `SELECT` (`Users`) | Implemented |
| `/auth/logout` | POST | `auth.logout()` | FR-02 | `UPDATE` (`Users.token_version`) | Implemented |
| `/auth/account` | GET | `auth.account()` | FR-02, FR-03 | `SELECT` (`Users`, `UserPreferences`, `UserDietaryTags`, `DietaryTags`) | Implemented |
| `/auth/profile` | POST | `auth.update_profile()` | FR-02 | `UPDATE` (`Users`) | Implemented |
| `/auth/password` | POST | `auth.change_password()` | FR-02 | `UPDATE` (`Users`) | Implemented |
| `/auth/preferences` | POST | `auth.update_preferences()` | FR-03 | `UPDATE`, `DELETE`, `INSERT` (`UserPreferences`, `UserDietaryTags`) | Implemented |
| `/auth/preferences/reset` | POST | `auth.reset_preferences()` | FR-03 | `UPDATE`, `DELETE` (`UserPreferences`, `UserDietaryTags`) | Implemented |
| `/auth/delete` | POST | `auth.delete_account()` | FR-19 | `DELETE` (5-step FK-safe account removal) | Implemented |
| `/admin/users` | GET | `admin.users_index()` | FR-02 | `SELECT` (`Users`, paginated) | Implemented |
| `/admin/users/<user_id>/status` | POST | `admin.update_user_status()` | FR-02 | `UPDATE` (`Users`) | Implemented |
| `/ingredients` | GET | `ingredients.index()` | FR-04 | `SELECT` (`Ingredients`, `Units`) | Implemented |
| `/ingredients/<int:ingredient_id>` | GET | `ingredients.detail()` | FR-04 | `SELECT` (`Ingredients`, `Units`, ref counts) | Implemented |
| `/ingredients/new` | GET, POST | `ingredients.create()` | FR-04 | `SELECT`, `INSERT` (`Ingredients`) | Implemented |
| `/ingredients/<int:ingredient_id>/edit` | GET, POST | `ingredients.edit()` | FR-04 | `SELECT`, `UPDATE` (`Ingredients`) | Implemented |
| `/ingredients/<int:ingredient_id>/delete` | POST | `ingredients.delete()` | FR-04 | `DELETE` (`Ingredients`, ref-guarded) | Implemented |
| `/ingredients/units` | GET | `ingredients.units_index()` | FR-04 | `SELECT` (`Units`) | Implemented |
| `/ingredients/units/new` | GET, POST | `ingredients.create_unit()` | FR-04 | `INSERT` (`Units`) | Implemented |
| `/ingredients/units/<int:unit_id>/edit` | GET, POST | `ingredients.edit_unit()` | FR-04 | `SELECT`, `UPDATE` (`Units`) | Implemented |
| `/ingredients/units/<int:unit_id>/delete` | POST | `ingredients.delete_unit()` | FR-04 | `DELETE` (`Units`, ref-guarded) | Implemented |
| `/pantry` | GET | `pantry.index()` | FR-05, FR-06 | `SELECT` (paginated lots, status counts, Q-01 totals) | Implemented |
| `/pantry/summary` | GET | `pantry.summary()` | FR-06 | `SELECT` (status counts & Q-01 totals) | Implemented |
| `/pantry/new` | GET, POST | `pantry.create()` | FR-05 | `SELECT`, `INSERT` (`PantryItems`) | Implemented |
| `/pantry/<int:pantry_item_id>/edit` | GET, POST | `pantry.edit()` | FR-05 | `SELECT`, `UPDATE` (`PantryItems`) | Implemented |
| `/pantry/<int:pantry_item_id>/delete` | POST | `pantry.delete()` | FR-05 | `SELECT`, `DELETE` (`PantryItems`) | Implemented |
| `/recipes/` | GET | `recipes.index()` | FR-09, FR-10 | `SELECT` (Q-02 search, optional Q-03 match) | Implemented |
| `/recipes/` | POST | `recipes.create()` | FR-07 | `INSERT` (`Recipes`) | Implemented |
| `/recipes/mine` | GET | `recipes.mine()` | FR-07 | `SELECT` (`Recipes` by author) | Implemented |
| `/recipes/new` | GET | `recipes.new()` | FR-07 | `SELECT` (form ingredient/unit/tag options) | Implemented |
| `/recipes/<int:recipe_id>` | GET | `recipes.detail()` | FR-08, FR-09, FR-10 | `SELECT` (detail, scaling, Q-03 match, Q-04 shortages) | Implemented |
| `/recipes/<int:recipe_id>/edit` | GET, POST | `recipes.edit()`, `recipes.update()` | FR-07 | `SELECT`, `UPDATE` (`Recipes`) | Implemented |
| `/recipes/<int:recipe_id>/lines` | POST | `recipes.add_line()` | FR-08 | `SELECT`, `INSERT` (`RecipeIngredients`) | Implemented |
| `/recipes/<int:recipe_id>/lines/<int:ingredient_id>/delete` | POST | `recipes.remove_line()` | FR-08 | `DELETE` (`RecipeIngredients`) | Implemented |
| `/recipes/<int:recipe_id>/tags` | POST | `recipes.update_tags()` | FR-07, FR-09 | `DELETE`, `INSERT` (`RecipeDietaryTags`) | Implemented |
| `/recipes/<int:recipe_id>/publish` | POST | `recipes.publish()` | FR-07 | `SELECT`, `UPDATE` (`Recipes`) | Implemented |
| `/recipes/<int:recipe_id>/unpublish` | POST | `recipes.unpublish()` | FR-07 | `UPDATE` (`Recipes`) | Implemented |
| `/recipes/<int:recipe_id>/delete` | POST | `recipes.delete()` | FR-07 | `DELETE` (`Recipes`) | Implemented |
| `/recipes/<int:recipe_id>/moderate` | POST | `recipes.moderate()` | FR-20 | `UPDATE` (`Recipes`, admin only) | Implemented |
| `/shopping-lists` | GET, POST | `shopping.index()`, `shopping.create()` | FR-11 | `SELECT`, `INSERT` (`ShoppingLists`) | Implemented |
| `/shopping-lists/<int:list_id>` | GET | `shopping.show()` | FR-11, FR-12 | `SELECT` (`ShoppingLists`, `ShoppingListItems`) | Implemented |
| `/shopping-lists/<int:list_id>/rename` | POST | `shopping.rename()` | FR-11 | `UPDATE` (`ShoppingLists`) | Implemented |
| `/shopping-lists/<int:list_id>/status` | POST | `shopping.set_status()` | FR-11 | `UPDATE` (`ShoppingLists`) | Implemented |
| `/shopping-lists/<int:list_id>/delete` | POST | `shopping.delete()` | FR-11 | `DELETE` (`ShoppingLists`) | Implemented |
| `/shopping-lists/<int:list_id>/items` | POST | `shopping.add_item()` | FR-12 | `SELECT ... FOR UPDATE`, `INSERT`/`UPDATE` (`ShoppingListItems`) | Implemented |
| `/shopping-lists/<int:list_id>/items/<int:ingredient_id>/edit` | POST | `shopping.edit_item()` | FR-12 | `UPDATE` (`ShoppingListItems`) | Implemented |
| `/shopping-lists/<int:list_id>/items/<int:ingredient_id>/mark` | POST | `shopping.mark_item()` | FR-12 | `UPDATE` (`ShoppingListItems`) | Implemented |
| `/shopping-lists/<int:list_id>/items/<int:ingredient_id>/delete` | POST | `shopping.remove_item()` | FR-12 | `DELETE` (`ShoppingListItems`) | Implemented |
| `/shopping-lists/<int:list_id>/items/<int:ingredient_id>/confirm` | POST | `shopping.confirm()` | FR-14 | `SELECT ... FOR UPDATE`, `INSERT` (`PantryItems`), `UPDATE` (`ShoppingListItems`) | Implemented |
| `/shopping-lists/recipe-shortages` | GET | `shopping.choose_recipe()` | FR-13 | `SELECT` (auth check; validates `recipe_id` and redirects) | Implemented |
| `/shopping-lists/recipe-shortages/<int:recipe_id>` | GET | `shopping.shortages()` | FR-13 | `SELECT` (Q-04 recipe shortages) | Implemented |
| `/recipes/<int:recipe_id>/shortages` | POST | `shortages.add_shortages()` | FR-13 | `SELECT ... FOR UPDATE`, `INSERT`/`UPDATE` (`ShoppingLists`, `ShoppingListItems` incl. `source_recipe_id`) | Implemented |
| `/feed` | GET | `feed.index()` | Extended ER | `SELECT` (`FeedPosts`, `Users`, `Recipes`, `FeedPostImages`, `FeedPostLikes`, `FeedPostComments`) | Implemented |
| `/feed` | POST | `feed.create()` | Extended ER | `SELECT`, `INSERT` (`FeedPosts`, `FeedPostImages` + WebP disk write) | Implemented |
| `/feed/<int:post_id>` | GET | `feed.show()` | Extended ER | `SELECT` (`FeedPosts`, `FeedPostImages`, `FeedPostComments`) | Implemented |
| `/feed/<int:post_id>/edit` | POST | `feed.edit()` | Extended ER | `SELECT ... FOR UPDATE`, `UPDATE` (`FeedPosts`) | Implemented |
| `/feed/<int:post_id>/delete` | POST | `feed.delete()` | Extended ER | `SELECT`, `DELETE` (`FeedPosts`, cascades images/likes/comments + removes files) | Implemented |
| `/feed/<int:post_id>/moderation` | POST | `feed.moderate()` | Extended ER, FR-20 | `SELECT ... FOR UPDATE`, `UPDATE` (`FeedPosts`, admin only) | Implemented |
| `/feed/<int:post_id>/images` | POST | `feed.add_image()` | Extended ER | `SELECT ... FOR UPDATE`, `INSERT` (`FeedPostImages` + WebP disk write) | Implemented |
| `/feed/<int:post_id>/images/<int:image_id>/cover` | POST | `feed.set_cover()` | Extended ER | `SELECT ... FOR UPDATE`, two-step `UPDATE` (`FeedPostImages`) | Implemented |
| `/feed/<int:post_id>/images/<int:image_id>/delete` | POST | `feed.remove_image()` | Extended ER | `SELECT ... FOR UPDATE`, `DELETE`, optional `UPDATE` cover (`FeedPostImages` + file unlink) | Implemented |
| `/feed/media/<storage_key>` | GET | `feed.media()` | Extended ER | `SELECT` (`FeedPostImages` JOIN `FeedPosts` viewer authorization) | Implemented |
| `/feed/<int:post_id>/like` | POST | `feed.like()` | Extended ER | `INSERT ... ON DUPLICATE KEY UPDATE` / `DELETE`, `SELECT COUNT` (`FeedPostLikes`) | Implemented |
| `/feed/<int:post_id>/comments` | POST | `feed.add_comment()` | Extended ER | `SELECT ... FOR UPDATE`, `INSERT` (`FeedPostComments`) | Implemented |
| `/feed/<int:post_id>/comments/<int:comment_id>/delete` | POST | `feed.delete_comment()` | Extended ER | `SELECT ... FOR UPDATE`, `UPDATE` (`FeedPostComments.is_deleted = 1`) | Implemented |
| `/consumption/*`, `/reports` *(planned)* | GET, POST | *Pending* | FR-15–18 | `SELECT`, `INSERT`, `UPDATE`, `DELETE` (`ConsumptionEvents`, `ConsumptionItems`, `PantryItems`) | Service & SQL Implemented; Routes Pending |
| `/users/<id>/follow`, `/feed/<int:post_id>/bookmark` *(planned)* | POST | *Pending* | Extended ER | `INSERT`, `DELETE` (`UserFollows`, `FeedPostBookmarks`) | Not Implemented |

### 7.2 Route Implementation Examples

**1. Owner-scoped pantry listing and Q-01 summary (`smart_pantry/controllers/pantry.py`).** The controller requires authentication through `@login_required` and calls `PantryService.inventory_summary()` to filter and aggregate the user’s pantry. The service uses `PantryRepository.build_list_queries`, `get_status_counts`, and Q-01 (`build_aggregation_query`, Section 6.2). The controller returns JSON or renders `pantry/index.html`.

```python
@pantry_bp.route("", methods=["GET"])
@login_required
def index():
    user = current_user()
    assert user is not None

    service = _pantry_service()
    catalog = _catalog_service()
    summary = service.inventory_summary(
        user.user_id,
        ingredient_id=_parse_optional_int(request.args.get("ingredient_id")),
        query=request.args.get("q"),
        location=request.args.get("location"),
        status=request.args.get("status"),
        sort=request.args.get("sort", "expiry_asc"),
        page=_parse_page(request.args.get("page")),
    )

    if wants_json_response():
        return jsonify(summary.to_dict())

    ingredients = catalog.list_ingredients_for_selection()
    return render_template(
        "pantry/index.html",
        page_result=summary.page_result,
        status_counts=summary.status_counts,
        ingredient_totals=summary.ingredient_totals,
        reference_date=summary.reference_date,
        ingredients=ingredients,
        statuses=LOT_STATUSES,
        format_quantity=format_quantity,
    )
```

**2. Recipe search and optional pantry matching (`smart_pantry/controllers/recipes.py`).** Guests (`viewer_id = None`) can see published recipes. Members can also see their own drafts. The controller calls Q-02 (`RecipeService.search_recipes`), runs Q-03 (`RecipeService.match_pantry`) when matching is requested, and renders paginated cards in `recipes/index.html`.

```python
@recipes_bp.route("/", methods=["GET"])
def index():
    """Render searchable, paginated recipes with optional pantry-match status."""
    viewer = current_user()
    viewer_id = viewer.user_id if viewer else None
    page = _safe_page()
    title = request.args.get("q", "").strip() or None
    max_prep_time = _parse_int(request.args.get("prep_time"))
    tag_ids = tuple(
        int(raw) for raw in request.args.getlist("tag_ids") if raw.isdigit()
    )
    sort_order = request.args.get("sort", "title")
    match_mode = request.args.get("match") == "1"
    match_servings = _safe_servings(request.args.get("servings"), 2)

    try:
        recipes, total = RecipeService.search_recipes(
            viewer_id,
            title=title,
            max_prep_time=max_prep_time,
            tag_ids=tag_ids,
            sort_order=sort_order,
            limit=RECIPES_PER_PAGE,
            offset=(page - 1) * RECIPES_PER_PAGE,
        )
    except ApplicationError as exc:
        flash(exc.message, "danger")
        recipes, total = [], 0

    matches: dict[int, object] = {}
    if match_mode and viewer is not None:
        try:
            found = RecipeService.match_pantry(
                viewer.user_id, servings=match_servings, limit=100
            )
            matches = {item.recipe.recipe_id: item for item in found}
        except ApplicationError as exc:
            flash(exc.message, "danger")

    _, _, available_tags = RecipeService.get_form_options()
    total_pages = max(1, math.ceil(total / RECIPES_PER_PAGE))
    return render_template(
        "recipes/index.html",
        recipes=recipes, total=total, page=page, total_pages=total_pages,
        sort_orders=VALID_RECIPE_SORT_ORDERS, available_tags=available_tags,
        match_mode=match_mode, matches=matches,  # plus search_values
    )
```

**3. Transactional, idempotent purchase confirmation (`smart_pantry/controllers/shopping.py` and `smart_pantry/services/shopping_service.py`).** The confirmation flow checks CSRF and ownership through `_run()` and locks the list and item rows (`SELECT ... FOR UPDATE`). A retry returns the existing `pantry_item_id` with `HTTP 200`. A new confirmation inserts the pantry lot and updates `ShoppingListItems.purchased_pantry_item_id` in the same transaction, then returns `HTTP 201`.

```python
@shopping_bp.post("/<int:list_id>/items/<int:ingredient_id>/confirm")
@login_required
def confirm(list_id, ingredient_id):
    def action():
        data = _data()
        result = ShoppingService.confirm_purchase(
            _uid(), list_id, ingredient_id,
            storage_location=data.get("storage_location"),
            expiration_date=data.get("expiration_date"),
        )
        payload = {
            "pantry_item_id": result.pantry_item_id,
            "created": result.created,
            "message": (
                "Added to your pantry."
                if result.created
                else "Already in your pantry. Nothing was added twice."
            ),
        }
        return _show_url(list_id), payload, 201 if result.created else 200

    return _run(action, back=_show_url(list_id), message="Added to your pantry.")
```

**4. Cooking feed post creation and authorized media serving (`smart_pantry/controllers/feed.py`).** The upload handler (`_uploads()`) uses Pillow to decode images and re-encode them as WebP without EXIF metadata before `FeedService.create_post()` opens a MySQL transaction. To serve a stored image, `FeedService.image_for_viewer()` first checks in MySQL that the viewer can access the post.

```python
@feed_bp.post("")
@login_required
def create():
    def action():
        images = _uploads()
        alts = request.form.getlist("alt_text")
        post_id = FeedService.create_post(
            _user().user_id,
            _data(),
            images=[(img, alts[i] if i < len(alts) else None) for i, img in enumerate(images)],
        )
        return _post_url(post_id), {"post_id": post_id, "message": "Post shared."}, 201

    return _run(action, back=url_for("feed.index"), message="Post shared.", status=201)


@feed_bp.get("/media/<storage_key>")
@login_required
def media(storage_key):
    """Serve an image only to members who may see its post."""
    key, mime_type = FeedService.image_for_viewer(_user().user_id, storage_key)
    response = send_from_directory(
        current_app.config["FEED_UPLOAD_DIR"], key, mimetype=mime_type, max_age=3600
    )
    response.headers["Cache-Control"] = "private, max-age=3600"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response
```

### 7.3 Application Flow and Functionality

Three representative workflows were tested end to end against the running Flask application backed by MySQL 8.0.46. The results were checked in Google Chrome and against the live database tables.

1. **Flow 1. Pantry-to-recipe matching (`GET /recipes/?match=1` → `recipes.index()` → `Q-02` + `Q-03`).** A search for `"Creamy Strawberry Pilaf #102"` with `match=1&servings=2` calls `RecipeService.search_recipes()` (`Q-02`) and `RecipeService.match_pantry()` (`Q-03`). The matching query uses a common table expression (CTE) and window functions to check Mert Demir’s unexpired lots. Chrome displays the `Ready to cook` and `Uses soon-expiring stock` badges (**Figure 7.1**).
2. **Flow 2. Idempotent purchase confirmation (`POST /shopping-lists/2/items/12/confirm` → `shopping.confirm()` → locked `INSERT PantryItems` + `UPDATE ShoppingListItems`).** Confirming `Red Lentils (300 g)` with `storage_location="Fridge"` returns `HTTP 201` and `pantry_item_id = 103002`. Chrome shows `Red Lentils — 300 g [In pantry]` for `ShoppingLists #2` (**Figure 7.2**). MySQL Workbench shows that the shopping line is linked through `purchased_pantry_item_id = 103002` (**Figure 7.4**).
3. **Flow 3. Verified-cook feed post with a WebP upload, a like, and a comment (`POST /feed`, `POST /feed/1/like`, `POST /feed/1/comments` → `GET /feed/1` and `GET /feed/media/<key>`).** The upload pairs a JPEG with `recipe_id = 2` (`Roasted Tortilla Wrap Bowl #2`) and `consumption_event_id = 2`. Pillow (`core/images.py`) validates the image, strips its EXIF metadata, and saves `01a265c1522c7168bd4b8912cf7559f8.webp` (`19,992` bytes, `900×600`) to `uploads/feed/`. The workflow inserts `FeedPosts` (`post_id = 1`) and `FeedPostImages` (`image_id = 1`, `is_cover = 1`) rows, then records the like in `FeedPostLikes` and the comment in `FeedPostComments` (`comment_id = 1`). The authenticated post view shows the `Verified cook` badge, WebP photo, like count, and comment thread (**Figures 7.3 and 7.5**).

**Figure 7.1 — Flow 1 (`GET /recipes/?q=Creamy+Strawberry+Pilaf+%23102&match=1&servings=2` in Chrome):**

![Chrome recipe match output](images/sec7_3_chrome_recipes_match.png)

**Figure 7.2 — Flow 2 (`GET /shopping-lists/2` after `POST /shopping-lists/2/items/12/confirm` showing `Red Lentils — 300 g [In pantry]`):**

![Chrome shopping list confirmation](images/sec7_3_chrome_shopping_confirm.png)

**Figure 7.3 — Flow 3 (`GET /feed/1` showing `Verified cook` badge, served WebP dish photo, `Liked (1)`, and comment thread):**

![Chrome feed post detail](images/sec7_3_chrome_feed_post.png)

**Figure 7.4 — MySQL Workbench verification of Flow 2 (`ShoppingListItems` row `(2, 12)` linked to `PantryItems #103002`, `Result #2`):**

![MySQL Workbench shopping confirmation DB effect](images/sec7_3_db_effects.png)

**Figure 7.5 — MySQL Workbench verification of Flow 3 (`FeedPosts #1`, `FeedPostImages #1`, `FeedPostLikes`, and `FeedPostComments`, `Result #4`):**

![MySQL Workbench cooking feed DB effect](images/sec7_3_db_effects2.png)



---

## 8. Progress Report and Evidence [5 Points]

*This criterion will be evaluated based on the overall completeness, clarity, organization, and readability of the report, as well as the relevance and adequacy of the SQL queries, code snippets, and screenshots provided throughout the document. The supporting evidence should clearly demonstrate the implementation progress and application functionality.*

*No additional content is required in this section, as this criterion is assessed across the entire report.*

***Please retain this section and its explanatory text in the submitted report without modification.***

---

## 9. Individual Contributions and Development Progress [5 Points]

### 9.1 Individual Contribution Summary

| Member | Assigned tables / FR IDs | Completed work in M3 | Remaining work |
| --- | --- | --- | --- |
| Can Sei Keçeci | `Users`, `UserPreferences`, `UserDietaryTags`, `UserFollows` *(new)*, `FeedPostBookmarks` *(new)* / FR-01–03, FR-19, NFR-01–02 | Implemented authentication & security layer (`core/security.py`, Argon2id hashing, signed `HttpOnly` JWT cookies, CSRF protection, RBAC, centralized error handlers), `UserRepository` & `PreferenceRepository`, `AccountService`, auth & admin controllers/templates (`/auth/*`, `/admin/users`), package refactoring into `smart_pantry`, extended ER design (`docs/er_diagram.md`), and account/security tests. | Implement schema migration and routes for `Users` profile extensions (`username`, `avatar_url`, `bio`), `UserPreferences` unit defaults, `UserFollows`, and `FeedPostBookmarks`. |
| Hamza Çevikbaş | `Units`, `Ingredients`, `PantryItems`, `Allergens` *(new)*, `IngredientAllergens` *(new)* / FR-04–06, NFR-03–04 | Built curated reference catalog (`seed_data.py`), deterministic 14-table functional and 100k/50k benchmark dataset generators (`seed_generator.py`), catalog & pantry repositories/services/controllers/templates (`/ingredients/*`, `/pantry/*`), Q-01 compatible-unit stock aggregation & expiry counts, cross-module security negative suite (`test_security_negative_suite.py`, NFR-03), and p95/EXPLAIN benchmark tooling for NFR-04/NFR-05 (`benchmark.py`). | Implement migrations, repositories, and UI filters for `Allergens`, `IngredientAllergens`, enriched `Ingredients` metadata (variants/nutrition/barcodes), and `PantryItems` lineage/cost attributes. |
| Ahmet Abalı | `Recipes`, `RecipeIngredients`, `RecipeDietaryTags`, `SavedRecipes` *(new)*, `FeedPosts` *(new)* / FR-07–10, FR-20 *(implemented in recipes)*, NFR-05–07 | Implemented complete recipe module (`models/recipe.py`, `repositories/recipe_repository.py`, `services/recipe_service.py`, `controllers/recipes.py`, `templates/recipes/*`) covering draft/publish lifecycle, unit-dimension-validated ingredient lines, dietary tags, Q-02 search, Q-03 pantry-match & expiry ranking, Q-04 shortage preview, admin moderation (`FR-20`), and recipe unit/controller tests. *(Note: `FeedPosts` DDL `004` and base `/feed` CRUD were implemented by Ömer Türk to unblock `005`.)* | Harden published-recipe last-line removal with row locking, and implement migrations and routes for recipe remix lineage/slugs/cook time, `SavedRecipes`, and live pantry-match badges on `FeedPosts`. |
| Ömer Türk | `ShoppingLists`, `ShoppingListItems`, `FeedPostImages` *(new)*, `FeedPostLikes` *(new)*, `FeedPostComments` *(new)* / FR-11–14, NFR-07, NFR-08 | Implemented shopping list CRUD, mixed-unit item merging, Q-04 recipe-shortage handoff, transactional idempotent purchase confirmation (`models/shopping.py`, `repositories/shopping_repository.py`, `services/shopping_service.py`, `controllers/shopping.py`, `templates/shopping/*`, `static/js/shopping.js`), `scripts/backup_restore.py`, and `test_shopping.py`. Added migrations `003`–`005` (`ShoppingLists`/`ShoppingListItems` audit timestamps & `source_recipe_id`, `FeedPosts`, `FeedPostImages`, `FeedPostLikes`, `FeedPostComments`), Pillow EXIF-stripped WebP upload pipeline (`core/images.py`), full cooking feed MVC (`models/feed.py`, `repositories/feed_repository.py`, `services/feed_service.py`, `controllers/feed.py`, `templates/feed/*`, `tests/test_feed.py`), `demo/01_synthetic_data.sql` & `02_queries.sql`, and MySQL 8.0 window-frame/locking fixes across repositories (`fe9fe48`). | Add optional synthetic feed seed rows to `seed_generator.py` and support final integration testing & demo preparation. |
| Selim Efe Aytemur | `DietaryTags`, `ConsumptionEvents`, `ConsumptionItems`, `IngredientDietaryTags` *(new)* / FR-15–18, NFR-09–10 | Created initial Flask site shell, responsive Bulma layout and CSS/JS (`templates/layout.html`, `home.html`, `static/css/site.css`, `navbar.js`), MySQL 8 database foundation (`migrations/001`–`002`, `core/database.py`, `core/migration_runner.py`, `core/identifiers.py` UUIDv7, `manage.py` DB commands), `docs/Database_Implementation.md`, and schema tests (`test_database_foundation.py`, `test_mysql_schema.py`). Implemented the Consumption & Monthly Reporting domain layer (`models/consumption.py`, `repositories/consumption_repository.py`, `services/consumption_service.py`, `tests/test_consumption.py`) covering atomic FIFO cooking/direct deductions (Q-05), correction/deletion with lot restoration, paginated history, and monthly ingredient/recipe reports (Q-06). | Implement Flask controllers & Jinja templates for `/consumption/*` and `/reports`, plus migrations for `ConsumptionEvents` (`corrected_at`, `corrected_by`) and `IngredientDietaryTags`. |

### 9.2 Development Evidence

| Member | GitHub username | Description of contribution |
| --- | --- | --- |
| Can Sei Keçeci | `kececi24` | Implemented JWT/Argon2id/CSRF security and error handling, `UserRepository`, `PreferenceRepository`, `AccountService`, auth/admin blueprints and templates, `smart_pantry` package refactor, repository PR/issue templates, and extended ER diagram (`docs/er_diagram.md`). |
| Hamza Çevikbaş | `itu-itis24-cevikbash23` | Implemented deterministic functional and benchmark seed generators (`seed_data.py`, `seed_generator.py`), catalog & owner-scoped pantry CRUD, Q-01 usable stock aggregation and status counts, cross-module security negative suite, and p95/EXPLAIN benchmark tooling. |
| Ahmet Abalı | `Yucatta` | Implemented recipe models, raw-SQL repository (Q-02 search, Q-03 pantry matching, Q-04 shortages), service, Flask routes, Jinja templates, moderation workflow, and test suites (`test_recipes.py`, `test_recipe_controllers.py`). |
| Ömer Türk | `OmerTurk1` | Implemented shopping list CRUD, mixed-unit item merging, recipe shortage handoff, locked idempotent purchase confirmation, `scripts/backup_restore.py`, migrations `003`–`005` (shopping audit columns & 4 cooking-feed tables), Pillow WebP image pipeline (`core/images.py`), full `/feed` MVC and `test_feed.py`, Workbench demo scripts (`demo/`), and MySQL 8.0 window-frame/locking fixes. |
| Selim Efe Aytemur | `efeaytemur` | Implemented initial Flask app, responsive Bulma layout/CSS/JS, MySQL 8 numbered SQL migrations (`001`–`002`), migration runner, `core/database.py` connection/transaction helpers, RFC 9562 UUIDv7 `BINARY(16)` support, live MySQL schema tests, and the full Consumption/Monthly Reporting models, raw-SQL repository (Q-05, Q-06), transactional service, and `test_consumption.py` (PR #8). |

---

## 10. Pre-Submission Checklist

- [x] All required tables and columns are implemented. *(All 14 Milestone 2 tables plus the 4 core cooking-feed tables; the 6 remaining extended ER tables are scheduled for `006+`, see Section 2.1.)*
- [x] Keys, relationships and integrity constraints are implemented and supported by evidence. *(18 PKs, 34 FKs, 10 UNIQUEs, and 33 CHECKs implemented and verified in Section 3.3 with MySQL Workbench constraint tests in Figures 3.1–3.5.)*
- [x] The database contains sufficient, realistic and consistent data. *(Fixed-seed 9,262-row generator verified offline with 0 issues; live MySQL row counts, joined sample rows, and 0 invariant violations shown in Section 4.3.)*
- [x] The Flask application is organized and configured.
- [x] Flask successfully connects to the relational database and executes raw SQL (no ORM or SQLite). *(Verified via `Q-01`–`Q-06` and Feed SQL queries, live Chrome views, JSON API responses, and Werkzeug request logs in Section 6.3.)*
- [x] The main routes and endpoints support the basic application flow. *(Auth, Admin, Catalog, Pantry, Recipes, Shopping, and Feed flows complete and verified in Section 7.3; Consumption/Reports web routes pending on top of implemented `ConsumptionService`/`ConsumptionRepository`.)*
- [x] Relevant SQL queries, code snippets and screenshots are included. *(All proof outputs and screenshots included in Sections 2.3, 3.3, 4.3, 6.3, and 7.3.)*
- [x] Significant changes from M2 are explained.
- [x] Individual contributions are documented with development evidence.
- [x] Current implementation status and remaining work are clearly stated.
- [x] All guidance text and example rows have been removed.
