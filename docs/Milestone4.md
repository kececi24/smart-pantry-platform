BBF 302E · Milestone 4 · Team: CHAOS

# BBF 302E Database Systems

# Final Project Report

Milestone 4 · Fall 2026

Submission: Upload the final report to Ninova by 23:59 on December 22, 2026. Only the team leader submits.

---

# 1. Team and Project Information

| Field | Details |
|---|---|
| Team name | CHAOS |
| Project topic | Recipe & Smart Pantry Platform |
| Team leader | Can Sei Keçeci |
| Team members (names and student IDs) | Can Sei Keçeci – 150240007<br>Hamza Çevikbaş – 150240025<br>Ahmet Abalı – 150240052<br>Ömer Türk – 150240323<br>Selim Efe Aytemur – 150230070 |
| GitHub repository URL | https://github.com/kececi24/smart-pantry-platform |
| Relational DBMS | MySQL 8.0 (InnoDB storage engine; MySQL ≥ 8.0.16 enforced for `CHECK` constraints) |

---

# 2. Project Overview and Database Design Documentation (3 Points)

## 2.1 Project Overview

The Recipe and Smart Pantry Platform is a web application built with Python, Flask, Jinja2, and MySQL 8 (InnoDB) using handwritten parameterized SQL through `mysqlclient` without any ORM or SQLite database. The system enables household cooks to track food inventory as individual pantry lots with quantities, compatible measurement units, storage zones, lot lineage, and expiration dates. Members match usable non-expired pantry stock against recipes with serving-size scaling and soon-expiring priority ranking, compute missing ingredient shortages into shopping lists, confirm purchases into pantry stock idempotently, log atomic first-in first-out (FIFO) cooking and direct consumption events, review monthly usage reports, and share cooked dishes on a social cooking feed.

The platform serves three user roles with distinct permissions. Guests browse canonical ingredients, measurement units, published recipes, and public member profiles without signing in. Authenticated members manage their profiles, dietary preferences, default mass and volume units, owner-scoped pantry lots, custom ingredient submissions, recipes, remixes, saved recipes, shopping lists, consumption history, monthly reports, social follows, cooking feed posts, photos, likes, bookmarks, and threaded comments. Administrators maintain canonical units and ingredients, verify member-submitted custom ingredients, moderate published recipes and feed posts with recorded reasons, and enable, disable, or change roles on other accounts.

All twenty functional requirements (`FR-01` through `FR-20`) and the extended entity–relationship features planned across migrations `001` through `008` are implemented in the application codebase across 24 InnoDB domain tables and 11 Flask blueprints, and migration `009` adds covering secondary indexes for scale workloads. Security controls satisfy `NFR-01` through `NFR-03` through Argon2id password hashing, signed `HttpOnly` JWT cookies with server-side `token_version` revocation, timed CSRF tokens, owner-scoped SQL predicates, and parameterized `%s` queries verified by automated offline test suites (`137` offline unit, contract, controller, and security tests passing out of `209` total discovered tests) and live MySQL `8.0.46` integration runs (`205` tests passing across all 17 non-pre-seed test modules with `RUN_MYSQL_TESTS=1`). Transactional integrity guarantees (`NFR-08` and `NFR-09`) are enforced via InnoDB row locks (`FOR UPDATE` and `FOR SHARE`) inside explicit service-layer transactions. Live schema verification (`python manage.py db verify`) confirms `24/24` domain tables, `59` foreign keys, and `44` check constraints on MySQL `8.0.46`, `seed functional --reset` plus `seed extended` populates all 24 tables, and real Google Chrome captures document all major desktop (`1280px`) and mobile (`360px`) workflows as well as allowed (`200`) and denied (`401`/`403`) access paths. Live scale benchmarking (`NFR-04`, `NFR-05`) on `103,000` pantry lots and `51,600` recipe ingredient lines confirms index-only covering plans (`EXPLAIN`) and passing p95 latencies across all four workloads (`48.39 ms`–`320.89 ms` pantry and `Q-01` vs. `< 500 ms`; `862.61 ms` `Q-03` vs. `< 1,000 ms`). Logical backup (`NFR-10`) dumps all 25 tables (`1,220,247` bytes), while cross-database restore executes under a DBA account with `CREATE DATABASE` privileges because the application user is restricted to `smart_pantry.*` (`NFR-01`). Five-peer usability verification (`NFR-06`) is completed across core member workflows, and teaching assistant GitHub collaborator access has been granted prior to the submission deadline.

## 2.2 Conceptual ER Diagram (Chen/EER Notation)

The conceptual design models the entire 24-table domain using Chen/EER notation in [ER_diagram.png](ER_diagram.png). Single blue rectangles denote strong entity sets (`USER`, `UNIT`, `DIETARY_TAG`, `ALLERGEN`, `INGREDIENT`, `PANTRY_ITEM`, `RECIPE`, `SHOPPING_LIST`, `CONSUMPTION_EVENT`, `FEED_POST`, `FEED_POST_COMMENT`), double green rectangles denote weak entity sets (`USER_PREFERENCE`, `FEED_POST_IMAGE`) paired with double identifying diamonds (`HAS_PREF`, `ATTACHES`), and a rectangle enclosing an orange diamond denotes the associative entity `SHOPPING_LIST_ITEM` (`ShoppingListItems`) so it participates legally in relationships with `PANTRY_ITEM`, `RECIPE`, and `UNIT`. Orange diamonds identify the remaining ten M:N relationships that map to relational junction tables (`11` strong + `2` weak + `1` associative + `10` M:N junction = `24` domain tables). Ellipses depict pure conceptual attributes without foreign-key ellipses; key and unique attributes carry solid underlines, weak partial keys (`display_order` on `FEED_POST_IMAGE`) carry dashed underlines, derived/virtual attributes (`base_dimension_key`, `fill_ratio`, `cover_post_id`) use dashed ellipses, and `nutrition_profile` on `INGREDIENT` is modeled as a composite attribute. Double lines indicate total participation, and single lines indicate partial participation. Two disjoint total ISA specializations (`d`) partition `USER` into `MEMBER` and `ADMIN` and partition `CONSUMPTION_EVENT` into `COOKING_EVENT` and `DIRECT_CONSUMPTION`.

![Conceptual ER Diagram (Chen/EER Notation)](ER_diagram.png)

## 2.3 Relational Database Diagram (Crow’s Foot Notation) – Optional

The synchronized relational schema in Crow’s Foot notation (matching `docs/er_diagram.md` and migrations `001`–`008`) presents all 24 domain tables, column types, primary keys, foreign keys, unique constraints, and `VIRTUAL` generated columns.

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
        varchar base_dimension_key UK "VIRTUAL generated, nullable"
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
        decimal fill_ratio "VIRTUAL generated"
        varchar storage_location
        enum storage_location_type "nullable"
        date purchase_date "nullable"
        datetime opened_at "nullable"
        date expiration_date "nullable"
        enum acquisition_type
        enum condition_state
        varchar quality_grade "nullable, VARCHAR(30)"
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
        varchar storage_key UK
        varchar mime_type
        int file_size_bytes "CHECK > 0"
        smallint width "CHECK > 0"
        smallint height "CHECK > 0"
        varchar alt_text "nullable"
        tinyint display_order UK "UK with post_id"
        tinyint is_cover "0 or 1"
        int cover_post_id UK "VIRTUAL generated: IF(is_cover=1, post_id, NULL)"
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

    Users ||--|| UserPreferences : "has"
    Users ||--o{ UserDietaryTags : "prefers"
    DietaryTags ||--o{ UserDietaryTags : "selected in"
    Users |o--o{ DietaryTags : "creates"
    Units |o--o{ UserPreferences : "default mass unit"
    Units |o--o{ UserPreferences : "default volume unit"
    Users ||--o{ UserFollows : "follows"
    Users ||--o{ UserFollows : "followed by"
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
    Users ||--o{ PantryItems : "owns"
    Ingredients ||--o{ PantryItems : "identifies"
    Units ||--o{ PantryItems : "measures"
    PantryItems |o--o{ PantryItems : "split/transfer lineage"
    Recipes |o--o{ PantryItems : "leftovers from"
    Users |o--o{ PantryItems : "last checks"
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
    Users ||--o{ ShoppingLists : "owns"
    ShoppingLists ||--o{ ShoppingListItems : "contains"
    Ingredients ||--o{ ShoppingListItems : "listed in"
    Units ||--o{ ShoppingListItems : "measures"
    ShoppingListItems |o--o| PantryItems : "creates lot on confirmation"
    Recipes |o--o{ ShoppingListItems : "shortage from"
    Users ||--o{ ConsumptionEvents : "records"
    Users |o--o{ ConsumptionEvents : "corrects"
    Recipes |o--o{ ConsumptionEvents : "cooked in"
    ConsumptionEvents ||--|{ ConsumptionItems : "deducts via"
    PantryItems ||--o{ ConsumptionItems : "drawn by"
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

## 2.4 ER-to-Relational Mapping and Final Schema

The conceptual ER diagram in Section 2.2 maps systematically to 24 InnoDB domain tables defined across `migrations/001_initial_schema.up.sql` through `migrations/008_catalog_pantry_recipe_enrichments.up.sql` (excluding the operational `schema_migrations` tracking table). Both disjoint total ISA hierarchies map via the single-table-with-type-discriminator strategy because subclass-specific attributes are minimal and queries frequently traverse both subtypes together.

| ER component | Resulting table(s) | Mapping explanation |
|---|---|---|
| `USER` ISA (`d`, total) `{MEMBER, ADMIN}` | `Users` | Single-table ISA mapping uses discriminator column `role ENUM('member','admin')`; `user_id` (`BINARY(16)` UUIDv7) is the primary key, and `normalized_email` and `username` carry `UNIQUE` constraints. |
| `USER_PREFERENCE` weak entity + `HAS_PREF` (1:1 total) | `UserPreferences` | Weak entity inherits `user_id` as both `PRIMARY KEY` and `FOREIGN KEY` referencing `Users(user_id)` with `ON DELETE CASCADE`; optional `DEFAULT_MASS` and `DEFAULT_VOL` relationships map to nullable FKs `default_mass_unit_id` and `default_volume_unit_id` referencing `Units(unit_id)`. |
| `USER` `FOLLOWS` `USER` (recursive M:N) | `UserFollows` | Recursive M:N relationship maps to composite PK `(follower_id, followee_id)` with both FKs referencing `Users(user_id)` (`ON DELETE CASCADE`) and `CHECK (follower_id <> followee_id)`. |
| `USER` `PREFERS_TAG` `DIETARY_TAG` (M:N) | `UserDietaryTags` | M:N relationship maps to composite PK `(user_id, tag_id)` referencing `Users(user_id)` (`ON DELETE CASCADE`) and `DietaryTags(tag_id)` (`ON DELETE RESTRICT`). |
| `UNIT` strong entity + `base_dimension_key` derived | `Units` | Strong entity maps to surrogate PK `unit_id`; `symbol` and `full_name` are `UNIQUE`; derived `base_dimension_key` maps to a `VIRTUAL` generated column `IF(is_base_unit = 1, measurement_type, NULL)` with `UNIQUE` enforcing at most one base unit per dimension; `created_by` and `updated_by` reference `Users(user_id)` (`ON DELETE SET NULL`). |
| `DIETARY_TAG` and `ALLERGEN` strong entities | `DietaryTags`, `Allergens` | Each strong entity maps to its own table with auto-increment PK (`tag_id`, `allergen_id`) and `UNIQUE` constraints on `name` and `slug`; `DietaryTags.created_by` references `Users(user_id)` (`ON DELETE SET NULL`). |
| `INGREDIENT` strong entity + composite `nutrition_profile` + `DEFAULT_UNIT` (1:N) + `VARIANT_OF` (recursive) | `Ingredients` | Composite `nutrition_profile` flattens into 10 atomic `DECIMAL(10,2)` columns (`calories_kcal` through `nutrition_basis_quantity`); `default_unit_id` references `Units(unit_id)` (`ON DELETE RESTRICT`); recursive `parent_ingredient_id` references `Ingredients(ingredient_id)` (`ON DELETE SET NULL`); `created_by`, `updated_by`, and `verified_by` reference `Users(user_id)` (`ON DELETE SET NULL`). |
| `INGREDIENT` `DECLARES` `ALLERGEN` (M:N) & `SATISFIES_TAG` `DIETARY_TAG` (M:N) | `IngredientAllergens`, `IngredientDietaryTags` | Both M:N relationships map to composite-PK junction tables (`(ingredient_id, allergen_id)` carrying `relation_type ENUM('contains','may_contain')`, and `(ingredient_id, tag_id)`) with `ON DELETE CASCADE` from `Ingredients` and `ON DELETE RESTRICT` from lookup tables. |
| `PANTRY_ITEM` strong entity + `OWNS_LOT`, `STOCKED_AS`, `MEASURES_LOT`, `SPLIT_FROM`, `LEFTOVER_OF` | `PantryItems` | Strong entity maps to PK `pantry_item_id` with mandatory FKs `user_id`, `ingredient_id`, `unit_id` (`ON DELETE RESTRICT`); nullable FKs `parent_pantry_item_id`, `source_recipe_id`, and `last_checked_by` use `ON DELETE SET NULL`; composite `UNIQUE (user_id, lot_code)` scopes optional lot codes per owner; derived `fill_ratio` maps to a `VIRTUAL` generated column. |
| `RECIPE` strong entity + `AUTHORS`, `REMIXED_FROM`, `MODERATES` | `Recipes` | Strong entity maps to PK `recipe_id` with `UNIQUE (slug)`, mandatory `author_id` (`ON DELETE RESTRICT`), and nullable `parent_recipe_id` and `moderated_by` (`ON DELETE SET NULL`). |
| `RECIPE` `REQUIRES` `INGREDIENT` + `UNIT` (M:N) & `TAGGED_WITH` `DIETARY_TAG` (M:N) | `RecipeIngredients`, `RecipeDietaryTags` | `RecipeIngredients` uses composite PK `(recipe_id, ingredient_id)` plus `unit_id`, `required_quantity`, and `preparation_note`; `RecipeDietaryTags` uses composite PK `(recipe_id, tag_id)`. Both cascade on recipe deletion. |
| `USER` `SAVES` `RECIPE` (+ optional `source_post`) (M:N) | `SavedRecipes` | Composite PK `(user_id, recipe_id)` cascades from `Users` and `Recipes`; nullable `source_post_id` references `FeedPosts(post_id)` with `ON DELETE SET NULL`. |
| `SHOPPING_LIST` strong entity + `OWNS_LIST` (1:N) | `ShoppingLists` | Strong entity maps to PK `list_id` with `user_id` referencing `Users(user_id)` (`ON DELETE RESTRICT`). |
| `SHOPPING_LIST_ITEM` associative entity (`SHOPPING_LIST` × `INGREDIENT` × `UNIT`) + `CONFIRMS_TO` (0..1:0..1 `PANTRY_ITEM`) + `SHORTAGE_FROM` (`RECIPE`) | `ShoppingListItems` | Associative entity maps to composite PK `(list_id, ingredient_id)` with mandatory `unit_id`, `quantity`, `is_purchased`, `created_at`, and `updated_at`; nullable `UNIQUE` FK `purchased_pantry_item_id` enforces the 0..1:0..1 lot-confirmation link; nullable `source_recipe_id` uses `ON DELETE SET NULL`. |
| `CONSUMPTION_EVENT` ISA (`d`, total) `{COOKING_EVENT, DIRECT_CONSUMPTION}` + `RECORDS` + `COOKS` | `ConsumptionEvents` | Single-table ISA mapping uses discriminator `event_type ENUM('cooking','direct')` with `CHECK chk_consumption_event_shape` requiring positive `servings_cooked` for `'cooking'` and `NULL` for `'direct'`; nullable `recipe_id` and `corrected_by` use `ON DELETE SET NULL`. |
| `CONSUMPTION_EVENT` `DEDUCTS_FROM` `PANTRY_ITEM` (M:N, total on event) | `ConsumptionItems` | Composite PK `(event_id, pantry_item_id)` carries `quantity_deducted > 0`, cascading from `ConsumptionEvents` and restricting deletion of referenced `PantryItems`. |
| `FEED_POST` strong entity + `PUBLISHES`, `FEATURED_IN`, `VERIFIES` (0..1:0..1) | `FeedPosts` | Strong entity maps to PK `post_id` with `author_id` (`ON DELETE CASCADE` for `FR-19`), nullable `recipe_id` and `moderated_by` (`ON DELETE SET NULL`), and nullable `UNIQUE` `consumption_event_id` (`ON DELETE SET NULL`) enforcing at most one verified-cook post per cooking session. |
| `FEED_POST_IMAGE` weak entity + `ATTACHES` (1:0..4 identifying) | `FeedPostImages` | Dependent entity maps to surrogate PK `image_id`, `post_id` (`ON DELETE CASCADE`), `UNIQUE (storage_key)`, `UNIQUE (post_id, display_order)` (`1..4`), and `VIRTUAL` generated `cover_post_id` with `UNIQUE` enforcing at most one cover image per post. |
| `USER` `LIKES` `FEED_POST` (M:N) & `BOOKMARKS` `FEED_POST` (M:N) | `FeedPostLikes`, `FeedPostBookmarks` | M:N junction tables use composite PKs `(post_id, user_id)` and `(user_id, post_id)` with `ON DELETE CASCADE` on both FKs and `created_at` timestamps. |
| `FEED_POST_COMMENT` strong entity + `HAS_COMMENT`, `WRITES`, `REPLIES_TO` (recursive) | `FeedPostComments` | Strong entity maps to PK `comment_id` with cascading FKs `post_id`, `author_id`, and self-referencing nullable `parent_comment_id`. |

#### Complete Final Relational Schema Summary (Migrations `001`–`008`)

The authoritative executable DDL resides across `migrations/001_initial_schema.up.sql`, `migrations/003_shopping_audit_columns.up.sql`, `migrations/004_feed_posts.up.sql`, `migrations/005_feed_post_interactions.up.sql`, `migrations/006_consumption_audit_and_allergens.up.sql`, `migrations/007_social_saved_and_profiles.up.sql`, and `migrations/008_catalog_pantry_recipe_enrichments.up.sql`. Every table uses `ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci`.

| # | Table | Primary Key | Key Columns, Data Types & Constraints | Foreign Keys (Referential Actions) |
|---|---|---|---|---|
| 1 | `Users` | `user_id` (`BINARY(16)`) | `username VARCHAR(40) NULL UK`, `full_name VARCHAR(60)`, `normalized_email VARCHAR(254) utf8mb4_bin UK`, `password_hash VARCHAR(255)`, `avatar_url VARCHAR(255) NULL`, `bio VARCHAR(300) NULL`, `role ENUM('member','admin')`, `is_active TINYINT UNSIGNED CHECK (0,1)`, `token_version INT UNSIGNED`, `created_at`, `updated_at DATETIME(6)` | None |
| 2 | `UserPreferences` | `user_id` (`BINARY(16)`) | `expiry_alert_days SMALLINT UNSIGNED CHECK (<=365)`, `preferred_sort_order ENUM('expiry','title','prep_time')`, `default_mass_unit_id INT UNSIGNED NULL`, `default_volume_unit_id INT UNSIGNED NULL`, `updated_at DATETIME(6)` | `user_id -> Users` (`CASCADE`); `default_mass_unit_id`, `default_volume_unit_id -> Units` (`SET NULL`) |
| 3 | `Units` | `unit_id` (`INT UNSIGNED AI`) | `symbol VARCHAR(12) UK`, `symbol_plural VARCHAR(16) NULL`, `full_name VARCHAR(60) UK`, `measurement_type ENUM('mass','volume','count')`, `base_multiplier DECIMAL(12,6) CHECK (>0)`, `is_base_unit TINYINT UNSIGNED CHECK (0,1)`, `is_active TINYINT UNSIGNED CHECK (0,1)`, `precision_scale TINYINT UNSIGNED`, `display_order SMALLINT UNSIGNED`, `notes VARCHAR(255) NULL`, `base_dimension_key VARCHAR(20) VIRTUAL UK`, `created_by`, `updated_by BINARY(16) NULL`, `created_at`, `updated_at` | `created_by`, `updated_by -> Users` (`SET NULL`) |
| 4 | `DietaryTags` | `tag_id` (`INT UNSIGNED AI`) | `name VARCHAR(80) UK`, `slug VARCHAR(100) UK`, `created_by BINARY(16) NULL`, `created_at DATETIME(6)` | `created_by -> Users` (`SET NULL`) |
| 5 | `Allergens` | `allergen_id` (`INT UNSIGNED AI`) | `name VARCHAR(80) UK`, `slug VARCHAR(80) UK`, `created_at DATETIME(6)` (nonblank `CHECK`s) | None |
| 6 | `Ingredients` | `ingredient_id` (`INT UNSIGNED AI`) | `parent_ingredient_id INT UNSIGNED NULL`, `name VARCHAR(120) UK`, `category VARCHAR(60)`, `default_unit_id INT UNSIGNED`, `description TEXT NULL`, `barcode VARCHAR(64) NULL UK`, `brand VARCHAR(120) NULL`, `default_storage_type ENUM('pantry','fridge','freezer','counter') NULL`, `default_shelf_life_days SMALLINT UNSIGNED NULL`, `is_perishable`, `is_verified TINYINT UNSIGNED CHECK (0,1)`, `status ENUM('active','deprecated')`, `image_url VARCHAR(255) NULL`, 10 `DECIMAL(10,2) NULL` nutrition columns, `created_by`, `updated_by`, `verified_by BINARY(16) NULL`, `verified_at`, `created_at`, `updated_at` | `default_unit_id -> Units` (`RESTRICT`); `parent_ingredient_id -> Ingredients` (`SET NULL`); `created_by`, `updated_by`, `verified_by -> Users` (`SET NULL`) |
| 7 | `IngredientAllergens` | `(ingredient_id, allergen_id)` | `relation_type ENUM('contains','may_contain') DEFAULT 'contains'` | `ingredient_id -> Ingredients` (`CASCADE`); `allergen_id -> Allergens` (`RESTRICT`) |
| 8 | `IngredientDietaryTags` | `(ingredient_id, tag_id)` | Junction keys only | `ingredient_id -> Ingredients` (`CASCADE`); `tag_id -> DietaryTags` (`RESTRICT`) |
| 9 | `PantryItems` | `pantry_item_id` (`INT UNSIGNED AI`) | `user_id BINARY(16)`, `ingredient_id`, `unit_id INT UNSIGNED`, `parent_pantry_item_id`, `source_recipe_id INT UNSIGNED NULL`, `lot_code VARCHAR(64) NULL` (`UK (user_id, lot_code)`), `barcode VARCHAR(64) NULL`, `brand VARCHAR(120) NULL`, `initial_quantity DECIMAL(14,6) CHECK (>0)`, `remaining_quantity DECIMAL(14,6) CHECK (0..initial)`, `fill_ratio DECIMAL(7,6) VIRTUAL`, `storage_location VARCHAR(60)`, `storage_location_type ENUM(...) NULL`, `purchase_date DATE NULL`, `opened_at DATETIME(6) NULL`, `expiration_date DATE NULL`, `acquisition_type ENUM('purchased','leftover','gift','homemade','split')`, `condition_state ENUM('unopened','opened','frozen','cooked')`, `quality_grade VARCHAR(30) NULL`, `is_archived TINYINT UNSIGNED CHECK (0,1)`, `unit_cost DECIMAL(10,2) NULL CHECK (>=0)`, `currency CHAR(3) NULL`, `purchased_from VARCHAR(120) NULL`, `notes TEXT NULL`, `last_checked_at DATETIME(6) NULL`, `last_checked_by BINARY(16) NULL`, `created_at`, `updated_at` | `user_id -> Users` (`RESTRICT`); `ingredient_id -> Ingredients` (`RESTRICT`); `unit_id -> Units` (`RESTRICT`); `parent_pantry_item_id -> PantryItems` (`SET NULL`); `source_recipe_id -> Recipes` (`SET NULL`); `last_checked_by -> Users` (`SET NULL`) |
| 10 | `Recipes` | `recipe_id` (`INT UNSIGNED AI`) | `author_id BINARY(16)`, `parent_recipe_id INT UNSIGNED NULL`, `title VARCHAR(160)`, `slug VARCHAR(180) NULL UK`, `cover_image_url VARCHAR(255) NULL`, `instructions TEXT NULL`, `base_servings SMALLINT UNSIGNED CHECK (>0)`, `prep_time_in_minutes`, `cook_time_in_minutes SMALLINT UNSIGNED NULL CHECK (>0)`, `status ENUM('draft','published')` (`CHECK` nonblank instructions when published), `moderated_by BINARY(16) NULL`, `moderation_reason VARCHAR(500) NULL`, `moderated_at`, `created_at`, `updated_at` | `author_id -> Users` (`RESTRICT`); `parent_recipe_id -> Recipes` (`SET NULL`); `moderated_by -> Users` (`SET NULL`) |
| 11 | `RecipeIngredients` | `(recipe_id, ingredient_id)` | `unit_id INT UNSIGNED`, `required_quantity DECIMAL(14,6) CHECK (>0)`, `preparation_note VARCHAR(255) NULL` | `recipe_id -> Recipes` (`CASCADE`); `ingredient_id -> Ingredients` (`RESTRICT`); `unit_id -> Units` (`RESTRICT`) |
| 12 | `RecipeDietaryTags` | `(recipe_id, tag_id)` | Junction keys only | `recipe_id -> Recipes` (`CASCADE`); `tag_id -> DietaryTags` (`RESTRICT`) |
| 13 | `UserDietaryTags` | `(user_id, tag_id)` | Junction keys only | `user_id -> Users` (`CASCADE`); `tag_id -> DietaryTags` (`RESTRICT`) |
| 14 | `UserFollows` | `(follower_id, followee_id)` | `created_at DATETIME(6)`, `CHECK (follower_id <> followee_id)` | `follower_id`, `followee_id -> Users` (`CASCADE`) |
| 15 | `SavedRecipes` | `(user_id, recipe_id)` | `source_post_id INT UNSIGNED NULL`, `created_at DATETIME(6)` | `user_id -> Users` (`CASCADE`); `recipe_id -> Recipes` (`CASCADE`); `source_post_id -> FeedPosts` (`SET NULL`) |
| 16 | `ShoppingLists` | `list_id` (`INT UNSIGNED AI`) | `user_id BINARY(16)`, `title VARCHAR(120)`, `status ENUM('open','archived')`, `created_at`, `updated_at DATETIME(6)` | `user_id -> Users` (`RESTRICT`) |
| 17 | `ShoppingListItems` | `(list_id, ingredient_id)` | `unit_id INT UNSIGNED`, `quantity DECIMAL(14,6) CHECK (>0)`, `is_purchased TINYINT UNSIGNED CHECK (0,1)`, `purchased_pantry_item_id INT UNSIGNED NULL UK` (`CHECK` requires `is_purchased = 1`), `source_recipe_id INT UNSIGNED NULL`, `created_at`, `updated_at DATETIME(6)` | `list_id -> ShoppingLists` (`CASCADE`); `ingredient_id -> Ingredients` (`RESTRICT`); `unit_id -> Units` (`RESTRICT`); `purchased_pantry_item_id -> PantryItems` (`RESTRICT`); `source_recipe_id -> Recipes` (`SET NULL`) |
| 18 | `ConsumptionEvents` | `event_id` (`INT UNSIGNED AI`) | `user_id BINARY(16)`, `recipe_id INT UNSIGNED NULL`, `event_type ENUM('cooking','direct')`, `servings_cooked SMALLINT UNSIGNED NULL` (`CHECK` event shape), `consumed_at DATETIME(6)`, `corrected_at DATETIME(6) NULL`, `corrected_by BINARY(16) NULL` | `user_id -> Users` (`RESTRICT`); `recipe_id -> Recipes` (`SET NULL`); `corrected_by -> Users` (`SET NULL`) |
| 19 | `ConsumptionItems` | `(event_id, pantry_item_id)` | `quantity_deducted DECIMAL(14,6) CHECK (>0)` | `event_id -> ConsumptionEvents` (`CASCADE`); `pantry_item_id -> PantryItems` (`RESTRICT`) |
| 20 | `FeedPosts` | `post_id` (`INT UNSIGNED AI`) | `author_id BINARY(16)`, `recipe_id INT UNSIGNED NULL`, `consumption_event_id INT UNSIGNED NULL UK`, `caption TEXT NULL`, `rating TINYINT UNSIGNED NULL CHECK (1..5)`, `actual_prep_minutes SMALLINT UNSIGNED NULL CHECK (>0)`, `visibility ENUM('public','private')`, `status ENUM('active','hidden')`, `moderated_by BINARY(16) NULL`, `moderation_reason VARCHAR(255) NULL`, `created_at`, `updated_at` | `author_id -> Users` (`CASCADE`); `recipe_id -> Recipes` (`SET NULL`); `consumption_event_id -> ConsumptionEvents` (`SET NULL`); `moderated_by -> Users` (`SET NULL`) |
| 21 | `FeedPostImages` | `image_id` (`INT UNSIGNED AI`) | `post_id INT UNSIGNED`, `storage_key VARCHAR(64) UK`, `mime_type VARCHAR(20) CHECK`, `file_size_bytes INT UNSIGNED CHECK (1..5242880)`, `width`, `height SMALLINT UNSIGNED CHECK (>0)`, `alt_text VARCHAR(255) NULL`, `display_order TINYINT UNSIGNED CHECK (1..4)` (`UK (post_id, display_order)`), `is_cover TINYINT UNSIGNED CHECK (0,1)`, `cover_post_id INT UNSIGNED VIRTUAL UK`, `uploaded_at DATETIME(6)` | `post_id -> FeedPosts` (`CASCADE`) |
| 22 | `FeedPostLikes` | `(post_id, user_id)` | `created_at DATETIME(6)` | `post_id -> FeedPosts` (`CASCADE`); `user_id -> Users` (`CASCADE`) |
| 23 | `FeedPostComments` | `comment_id` (`INT UNSIGNED AI`) | `post_id INT UNSIGNED`, `author_id BINARY(16)`, `parent_comment_id INT UNSIGNED NULL`, `body TEXT CHECK (1..1000 trimmed chars)`, `is_deleted TINYINT UNSIGNED CHECK (0,1)`, `created_at`, `updated_at DATETIME(6)` | `post_id -> FeedPosts` (`CASCADE`); `author_id -> Users` (`CASCADE`); `parent_comment_id -> FeedPostComments` (`CASCADE`) |
| 24 | `FeedPostBookmarks` | `(user_id, post_id)` | `created_at DATETIME(6)` | `user_id -> Users` (`CASCADE`); `post_id -> FeedPosts` (`CASCADE`) |

#### Database Structure Evidence

Prior Milestone 3 Workbench verification confirmed migrations `001`–`005` (`18` domain tables) and five rejected constraint violations (`Error 1062`, `Error 1452`, and `Error 3819` in `docs/images/migrations.png`, `docs/images/migrations-appliedat.png`, and `docs/images/sec3_3_constraint_tests*.png`). Live execution of `python manage.py db verify`, `SHOW TABLES`, and `SELECT version, name, applied_at FROM schema_migrations` against the final MySQL `8.0.46` database confirms all 24 domain tables and all 9 applied migrations.

- *Final `python manage.py db verify` output (verified on live MySQL 8.0.46):*

```text
MySQL version: 8.0.46
Domain tables: 24/24
Foreign keys: 59
Check constraints: 44
```

- *Final `SHOW TABLES` and `schema_migrations` (`1`–`9`) live output (MySQL 8.0.46):*

```text
SHOW TABLES (25 tables = 24 domain tables + schema_migrations):
allergens, consumptionevents, consumptionitems, dietarytags,
feedpostbookmarks, feedpostcomments, feedpostimages, feedpostlikes, feedposts,
ingredientallergens, ingredientdietarytags, ingredients, pantryitems,
recipedietarytags, recipeingredients, recipes, savedrecipes, schema_migrations,
shoppinglistitems, shoppinglists, units, userdietarytags, userfollows,
userpreferences, users

schema_migrations:
1 | initial_schema                     | 2026-12-02 13:58:59.620615
2 | reference_data                     | 2026-12-02 13:58:59.638679
3 | shopping_audit_columns             | 2026-12-11 10:34:27.710489
4 | feed_posts                         | 2026-12-11 10:34:27.771687
5 | feed_post_interactions             | 2026-12-11 10:34:27.878221
6 | consumption_audit_and_allergens    | 2026-12-15 01:22:50.398463
7 | social_saved_and_profiles          | 2026-12-15 01:22:50.525556
8 | catalog_pantry_recipe_enrichments  | 2026-12-15 01:23:00.214457
9 | performance_indexes                | 2026-12-22 14:12:43.594390
```

## 2.5 Changes from Previous Milestones

| Component | Previous version | Final version | Reason |
|---|---|---|---|
| Database schema (`migrations/006`–`008`) | 18 implemented domain tables (`001`–`005`); 6 Extended ER tables and enrichment columns deferred in M3 | All 24 domain tables implemented across migrations `001`–`008` (`Allergens`, `IngredientAllergens`, `IngredientDietaryTags`, `UserFollows`, `SavedRecipes`, `FeedPostBookmarks`, plus catalog, pantry, recipe, profile, and consumption audit enrichments) | This expansion completes the full Extended ER design and incorporates teaching assistant feedback for 1NF allergen/dietary filtering, lot splitting, recipe remixes, and social features. |
| Consumption & Monthly Reports UI | Repository and service layers (`Q-05`, `Q-06`) implemented in M3; Flask routes and templates not yet implemented in M3 | Full `consumption_bp` (`/consumption/*`) and `reports_bp` (`/reports`) blueprints and Jinja templates (`templates/consumption/*`, `templates/reports/monthly.html`) implemented | These routes expose FIFO cooking and direct deductions, event corrections and deletions with stock restoration, and monthly usage reports through the web interface (`FR-15`–`FR-18`). |
| Social Graph, Profiles & Saved Recipes | Planned in M3 | Implemented `social_bp` (`/users/<user_id>`, `/users/<user_id>/follow`, `/feed/<post_id>/bookmark`), `/recipes/saved`, `/recipes/<id>/save`, `/recipes/<id>/remix`, and live pantry-readiness badges on feed cards | These modules connect the cooking feed directly to pantry readiness, personal recipe collections, and member profiles. |
| Custom Ingredients & Admin Verification | Only administrators could add ingredients (`/ingredients/new`) | Added member-accessible `/ingredients/custom` (creating unverified entries) alongside admin verification wiring (`is_verified`, `verified_by`, `verified_at` on `/ingredients/new`, `/ingredients/<id>/edit`, and `/ingredients/<id>/verify`) | This separation allows members to log household items missing from the catalog immediately without granting canonical verification privileges. |
| Home Route (`/`) | Rendered static `home.html` for all visitors | Renders the cooking feed (`render_feed_index()`) directly for signed-in members while preserving `home.html` for guests | This routing reduces navigation friction so authenticated members land directly on live community cooking activity and pantry-ready recipes. |
| Feed Data Seeding & Validation Hardening | `FeedPosts` and interactions had 0 seeded rows; `SavedRecipes.source_post_id`, `UserPreferences` unit dimensions, guest profile queries, and `Units.is_base_unit` lacked dedicated guards | Added deterministic light feed seeding (`12` posts, `8` WebP photos, likes, comments, bookmarks) in `seed_generator.py`, fixed `SavedRecipes.source_post_id` recipe matching in both seeding and `RecipeService.save_recipe`, validated unit dimensions in `AccountService.update_preferences`, fixed guest `SocialService.get_public_profile` SQL filtering, and synced `Units.is_base_unit` in `UnitRepository` | These fixes eliminate cross-table integrity gaps, prevent guest flag and draft leakage on public profiles, and provide a populated cooking feed out of the box. |
| Performance Indexes & Query Tuning (`migrations/009`) | Initial 100k/50k benchmark queries performed wide-row PK lookups on `PantryItems` and `idx_recipe_ingredients_unit` lookups on `RecipeIngredients`, exceeding `< 500 ms` / `< 1,000 ms` p95 targets | Added three covering secondary indexes (`idx_pantry_user_agg_cover`, `idx_pantry_user_expiry_cover`, `idx_recipe_ingredients_match_cover`), omitted unnecessary `Ingredients` joins and used `STRAIGHT_JOIN` in `PantryRepository.build_list_queries`, and pre-aggregated `(ingredient_id, unit_id)` in `Q-01` and `Q-03` | These optimizations enable index-only scans (`Using index`) and bring all four `NFR-04` and `NFR-05` scale workloads below their target p95 latency thresholds. |

---

# 3. Normalization Documentation (3 Points)

## 3.1 Functional Dependencies and Keys

Each relation below lists its candidate keys (primary key and every enforced `UNIQUE` alternate key), prime attributes (attributes belonging to at least one candidate key), and non-trivial functional dependencies (FDs) grounded in domain business rules rather than sample rows. Nullable unique constraints act as conditional candidate keys on tuples where the constrained column(s) are non-`NULL`.

| Relation | Candidate key(s) & prime attributes | Non-trivial functional dependencies |
|---|---|---|
| `Users` | **CKs:** `user_id`, `normalized_email`, `username` *(conditional, non-NULL)*<br>**Prime:** `user_id`, `normalized_email`, `username` | `user_id -> username, full_name, normalized_email, password_hash, avatar_url, bio, role, is_active, token_version, created_at, updated_at`<br>`normalized_email -> user_id, username, full_name, password_hash, avatar_url, bio, role, is_active, token_version, created_at, updated_at`<br>`username -> user_id, full_name, normalized_email, password_hash, avatar_url, bio, role, is_active, token_version, created_at, updated_at` *(non-NULL)* |
| `UserPreferences` | **CK:** `user_id`<br>**Prime:** `user_id` | `user_id -> expiry_alert_days, preferred_sort_order, default_mass_unit_id, default_volume_unit_id, updated_at` |
| `Units` | **CKs:** `unit_id`, `symbol`, `full_name`, `base_dimension_key` *(conditional, when `is_base_unit = 1`)*<br>**Prime:** `unit_id`, `symbol`, `full_name`, `base_dimension_key` | `unit_id -> symbol, symbol_plural, full_name, measurement_type, base_multiplier, is_base_unit, is_active, precision_scale, display_order, notes, base_dimension_key, created_by, updated_by, created_at, updated_at`<br>`symbol -> all other attributes`; `full_name -> all other attributes`<br>**Business-rule FD:** `base_multiplier -> is_base_unit` *(1 iff `base_multiplier = 1.000000`)*<br>**Virtual generated FD:** `(is_base_unit, measurement_type) -> base_dimension_key` |
| `DietaryTags` | **CKs:** `tag_id`, `name`, `slug`<br>**Prime:** `tag_id`, `name`, `slug` | `tag_id -> name, slug, created_by, created_at`<br>`name -> tag_id, slug, created_by, created_at`<br>`slug -> tag_id, name, created_by, created_at` |
| `Allergens` | **CKs:** `allergen_id`, `name`, `slug`<br>**Prime:** `allergen_id`, `name`, `slug` | `allergen_id -> name, slug, created_at`; `name -> allergen_id, slug, created_at`; `slug -> allergen_id, name, created_at` |
| `Ingredients` | **CKs:** `ingredient_id`, `name`, `barcode` *(conditional, non-NULL)*<br>**Prime:** `ingredient_id`, `name`, `barcode` | `ingredient_id -> parent_ingredient_id, name, category, default_unit_id, description, barcode, brand, default_storage_type, default_shelf_life_days, is_perishable, is_verified, status, image_url, calories_kcal, protein_g, carbohydrate_g, fat_g, fiber_g, sugar_g, sodium_mg, saturated_fat_g, cholesterol_mg, nutrition_basis_quantity, created_by, updated_by, verified_by, verified_at, created_at, updated_at`<br>`name -> all other attributes`; `barcode -> all other attributes` *(non-NULL)* |
| `IngredientAllergens` | **CK:** `(ingredient_id, allergen_id)`<br>**Prime:** `ingredient_id`, `allergen_id` | `(ingredient_id, allergen_id) -> relation_type` |
| `IngredientDietaryTags` | **CK:** `(ingredient_id, tag_id)`<br>**Prime:** `ingredient_id`, `tag_id` | None (all-key relation; only trivial FDs) |
| `PantryItems` | **CKs:** `pantry_item_id`, `(user_id, lot_code)` *(conditional, non-NULL `lot_code`)*<br>**Prime:** `pantry_item_id`, `user_id`, `lot_code` | `pantry_item_id -> user_id, ingredient_id, unit_id, parent_pantry_item_id, source_recipe_id, lot_code, barcode, brand, initial_quantity, remaining_quantity, fill_ratio, storage_location, storage_location_type, purchase_date, opened_at, expiration_date, acquisition_type, condition_state, quality_grade, is_archived, unit_cost, currency, purchased_from, notes, last_checked_at, last_checked_by, created_at, updated_at`<br>`(user_id, lot_code) -> all other attributes` *(non-NULL `lot_code`)*<br>**Virtual generated FD:** `(initial_quantity, remaining_quantity) -> fill_ratio` |
| `Recipes` | **CKs:** `recipe_id`, `slug` *(conditional, non-NULL)*<br>**Prime:** `recipe_id`, `slug` | `recipe_id -> author_id, parent_recipe_id, title, slug, cover_image_url, instructions, base_servings, prep_time_in_minutes, cook_time_in_minutes, status, moderated_by, moderation_reason, moderated_at, created_at, updated_at`<br>`slug -> all other attributes` *(non-NULL)* |
| `RecipeIngredients` | **CK:** `(recipe_id, ingredient_id)`<br>**Prime:** `recipe_id`, `ingredient_id` | `(recipe_id, ingredient_id) -> unit_id, required_quantity, preparation_note` |
| `RecipeDietaryTags` | **CK:** `(recipe_id, tag_id)`<br>**Prime:** `recipe_id`, `tag_id` | None (all-key relation; only trivial FDs) |
| `UserDietaryTags` | **CK:** `(user_id, tag_id)`<br>**Prime:** `user_id`, `tag_id` | None (all-key relation; only trivial FDs) |
| `UserFollows` | **CK:** `(follower_id, followee_id)`<br>**Prime:** `follower_id`, `followee_id` | `(follower_id, followee_id) -> created_at` |
| `SavedRecipes` | **CK:** `(user_id, recipe_id)`<br>**Prime:** `user_id`, `recipe_id` | `(user_id, recipe_id) -> source_post_id, created_at`<br>**Conditional business-rule FD:** `source_post_id -> recipe_id` *(when `source_post_id IS NOT NULL`, enforced by `RecipeService.save_recipe` so a source post always matches the saved recipe)* |
| `ShoppingLists` | **CK:** `list_id`<br>**Prime:** `list_id` | `list_id -> user_id, title, status, created_at, updated_at` |
| `ShoppingListItems` | **CKs:** `(list_id, ingredient_id)`, `purchased_pantry_item_id` *(conditional, non-NULL)*<br>**Prime:** `list_id`, `ingredient_id`, `purchased_pantry_item_id` | `(list_id, ingredient_id) -> unit_id, quantity, is_purchased, purchased_pantry_item_id, source_recipe_id, created_at, updated_at`<br>`purchased_pantry_item_id -> list_id, ingredient_id, unit_id, quantity, is_purchased, source_recipe_id, created_at, updated_at` *(non-NULL)* |
| `ConsumptionEvents` | **CK:** `event_id`<br>**Prime:** `event_id` | `event_id -> user_id, recipe_id, event_type, servings_cooked, consumed_at, corrected_at, corrected_by` |
| `ConsumptionItems` | **CK:** `(event_id, pantry_item_id)`<br>**Prime:** `event_id`, `pantry_item_id` | `(event_id, pantry_item_id) -> quantity_deducted` |
| `FeedPosts` | **CKs:** `post_id`, `consumption_event_id` *(conditional, non-NULL)*<br>**Prime:** `post_id`, `consumption_event_id` | `post_id -> author_id, recipe_id, consumption_event_id, caption, rating, actual_prep_minutes, visibility, status, moderated_by, moderation_reason, created_at, updated_at`<br>`consumption_event_id -> all other attributes` *(non-NULL)* |
| `FeedPostImages` | **CKs:** `image_id`, `storage_key`, `(post_id, display_order)`, `cover_post_id` *(conditional, when `is_cover = 1`)*<br>**Prime:** `image_id`, `storage_key`, `post_id`, `display_order`, `cover_post_id` | `image_id -> post_id, storage_key, mime_type, file_size_bytes, width, height, alt_text, display_order, is_cover, cover_post_id, uploaded_at`<br>`storage_key -> all other attributes`; `(post_id, display_order) -> all other attributes`<br>**Virtual generated FD:** `(is_cover, post_id) -> cover_post_id` |
| `FeedPostLikes` | **CK:** `(post_id, user_id)`<br>**Prime:** `post_id`, `user_id` | `(post_id, user_id) -> created_at` |
| `FeedPostComments` | **CK:** `comment_id`<br>**Prime:** `comment_id` | `comment_id -> post_id, author_id, parent_comment_id, body, is_deleted, created_at, updated_at`<br>**Conditional business-rule FD:** `parent_comment_id -> post_id` *(when `parent_comment_id IS NOT NULL`, because replies always belong to their parent comment's post)* |
| `FeedPostBookmarks` | **CK:** `(user_id, post_id)`<br>**Prime:** `user_id`, `post_id` | `(user_id, post_id) -> created_at` |

## 3.2 Normal Form Analysis

Every relation in the schema satisfies **1NF** because all attribute domains are strictly atomic scalar types (no repeating groups, comma-separated lists, JSON arrays, or MySQL `SET` columns exist anywhere in the schema). Every relation satisfies **2NF** because no non-prime attribute is partially dependent on a proper subset of any composite candidate key (single-attribute-PK tables trivially satisfy 2NF, and all composite-PK junction tables have non-prime attributes that depend on the entire composite key). For **3NF**, every non-trivial FD `X -> A` must have either `X` as a superkey or `A` as a prime attribute. For **BCNF**, every non-trivial FD `X -> A` must have `X` as a superkey.

| Relation | Normal form | Justification |
|---|---|---|
| `Users` | **BCNF** | All columns are atomic (1NF). Every non-trivial FD has `user_id`, `normalized_email`, or non-NULL `username` as its determinant, and each is a candidate key. No transitive dependencies exist among non-key attributes. |
| `UserPreferences` | **BCNF** | Single-attribute PK `user_id` is the sole determinant of all non-key attributes (`expiry_alert_days`, `preferred_sort_order`, `default_mass_unit_id`, `default_volume_unit_id`, `updated_at`). |
| `Units` | **BCNF over independent attributes** *(strictly 2NF over all stored columns due to controlled transitive FD `unit_id -> base_multiplier -> is_base_unit`)* | All core determinants (`unit_id`, `symbol`, `full_name`) are candidate keys. The `VIRTUAL` generated column `base_dimension_key = IF(is_base_unit = 1, measurement_type, NULL)` is computed on read rather than physically stored, so `(is_base_unit, measurement_type) -> base_dimension_key` causes zero update anomalies. The stored boolean `is_base_unit` introduces a controlled transitive dependency `unit_id -> base_multiplier -> is_base_unit` (where `base_multiplier` is not a superkey and `is_base_unit` is non-prime, strictly violating 3NF/BCNF if treated as an unrestricted FD); it is retained solely so MySQL 8 can index `UNIQUE (base_dimension_key)`, and `UnitRepository` keeps it synchronized atomically on every insert and update. |
| `DietaryTags` | **BCNF** | All three determinants (`tag_id`, `name`, `slug`) are candidate keys enforced by `PRIMARY KEY` and `UNIQUE` constraints. |
| `Allergens` | **BCNF** | All three determinants (`allergen_id`, `name`, `slug`) are candidate keys. |
| `Ingredients` | **BCNF** | Atomic scalar columns (including the flattened nutrition attributes) satisfy 1NF. Every non-trivial determinant (`ingredient_id`, `name`, non-NULL `barcode`) is a candidate key. Allergens and dietary tags are separated into dedicated junction tables. |
| `IngredientAllergens` | **BCNF** | The sole non-prime attribute `relation_type` depends on the full composite key `(ingredient_id, allergen_id)` (2NF), and `(ingredient_id, allergen_id)` is the only determinant. |
| `IngredientDietaryTags` | **BCNF** | All-key relation with composite PK `(ingredient_id, tag_id)`; no non-trivial FDs exist. |
| `PantryItems` | **BCNF** *(over all stored base attributes)* | All stored determinants (`pantry_item_id` and conditional `(user_id, lot_code)`) are candidate keys. The derived ratio `fill_ratio = IF(initial_quantity > 0, remaining_quantity / initial_quantity, 0)` is declared as a MySQL `VIRTUAL` generated column, so `(initial_quantity, remaining_quantity) -> fill_ratio` introduces no stored redundancy or update anomaly. *(Note: split child lots created via `PantryService.split_lot` inherit `user_id` and `ingredient_id` from `parent_pantry_item_id` by workflow policy, while general `parent_pantry_item_id` lineage does not restrict independent edits outside split creation.)* |
| `Recipes` | **BCNF** | Every non-trivial determinant (`recipe_id` and non-NULL `slug`) is a candidate key; ingredient lines and dietary labels reside in separate tables. |
| `RecipeIngredients` | **BCNF** | `unit_id`, `required_quantity`, and `preparation_note` all depend on the entire composite PK `(recipe_id, ingredient_id)` because an ingredient appears at most once per recipe with a recipe-specific quantity and unit. |
| `RecipeDietaryTags` | **BCNF** | All-key relation with composite PK `(recipe_id, tag_id)`; no non-trivial FDs exist. |
| `UserDietaryTags` | **BCNF** | All-key relation with composite PK `(user_id, tag_id)`; no non-trivial FDs exist. |
| `UserFollows` | **BCNF** | `created_at` depends on the full composite PK `(follower_id, followee_id)`, which is the sole determinant. |
| `SavedRecipes` | **3NF** *(not strict BCNF due to conditional `source_post_id -> recipe_id`)* | `SavedRecipes` satisfies 1NF and 2NF (`source_post_id` and `created_at` depend on the full key `(user_id, recipe_id)`). Under the service business rule enforced in `RecipeService.save_recipe`, any non-NULL `source_post_id` uniquely determines `recipe_id` (`source_post_id -> recipe_id`). Because `recipe_id` is a **prime attribute** (part of candidate key `(user_id, recipe_id)`), `SavedRecipes` strictly satisfies **3NF**. Because `source_post_id` is not a superkey of `SavedRecipes`, the relation is not strict BCNF when that conditional FD is included; retaining `recipe_id` directly is required so members can save recipes without a feed post (`source_post_id IS NULL`) and enforce one save per `(user_id, recipe_id)`. |
| `ShoppingLists` | **BCNF** | Single-attribute PK `list_id` is the only determinant of `user_id`, `title`, `status`, `created_at`, and `updated_at`. |
| `ShoppingListItems` | **BCNF** | Every non-trivial determinant is either the composite PK `(list_id, ingredient_id)` or the conditional candidate key `purchased_pantry_item_id` (`UNIQUE`). No non-key attribute determines another non-key attribute. |
| `ConsumptionEvents` | **BCNF** | Single-attribute PK `event_id` is the sole determinant of all attributes; the `CHECK` constraint enforces subtype attribute validity (`servings_cooked` vs `event_type`) without introducing a non-key FD. |
| `ConsumptionItems` | **BCNF** | `quantity_deducted` depends on the full composite PK `(event_id, pantry_item_id)`, which is the sole determinant. |
| `FeedPosts` | **BCNF** | Every non-trivial determinant (`post_id` and conditional `UNIQUE` `consumption_event_id`) is a candidate key. *(When a verified-cook post links `consumption_event_id`, `FeedService` ensures `author_id` and `recipe_id` match the cooking event, while `consumption_event_id` itself is already a candidate key of `FeedPosts`.)* |
| `FeedPostImages` | **BCNF** *(over all stored base attributes)* | All stored determinants (`image_id`, `storage_key`, `(post_id, display_order)`) are candidate keys. The generated column `cover_post_id = IF(is_cover = 1, post_id, NULL)` is `VIRTUAL` (required because MySQL forbids `ON DELETE CASCADE` on the base column of a `STORED` generated column), so `(is_cover, post_id) -> cover_post_id` causes zero physical redundancy or update anomalies. |
| `FeedPostLikes` | **BCNF** | `created_at` depends on the full composite PK `(post_id, user_id)`, which is the sole determinant. |
| `FeedPostComments` | **3NF on top-level comments; controlled conditional transitive FD on replies (`parent_comment_id -> post_id`)** | Single-attribute PK `comment_id` guarantees 1NF and 2NF. On top-level comments (`parent_comment_id IS NULL`), `comment_id` is the sole determinant (BCNF). On reply rows (`parent_comment_id IS NOT NULL`), the business rule that a reply belongs to its parent's post induces the conditional transitive FD `comment_id -> parent_comment_id -> post_id`, where `post_id` is non-prime and `parent_comment_id` is not a superkey. `FeedService.add_comment` enforces `parent.post_id = child.post_id` transactionally under a `FOR UPDATE` lock, avoiding a two-table comment split that would degrade indexed per-post thread retrieval (`idx_feed_comments_post_created`) and cascade deletion. |
| `FeedPostBookmarks` | **BCNF** | `created_at` depends on the full composite PK `(user_id, post_id)`, which is the sole determinant. |

## 3.3 Normalization Process

Four concrete normalization decompositions shaped the final 24-table schema during Milestones 2–4, alongside three documented controlled design trade-offs where further decomposition would degrade MySQL constraint enforcement or primary query paths.

1. **1NF Decomposition of Multi-Valued Allergens and Ingredient Dietary Profiles (Migration `006`).**
   - *Unnormalized starting schema:* `Ingredients_Unnorm(ingredient_id, name, category, default_unit_id, allergen_list, dietary_tag_list)` where `allergen_list` and `dietary_tag_list` stored multi-valued sets (violating 1NF and preventing indexed exclusion joins).
   - *Decomposition steps:* Canonical lookup entities `Allergens(allergen_id, name, slug, created_at)` and `DietaryTags(tag_id, name, slug, created_by, created_at)` are extracted, and junction relations `IngredientAllergens(ingredient_id, allergen_id, relation_type)` and `IngredientDietaryTags(ingredient_id, tag_id)` are introduced.
   - *Lossless join & dependency preservation:* Joining `Ingredients ⋈ IngredientAllergens ⋈ Allergens` occurs on `ingredient_id` (PK of `Ingredients`) and `allergen_id` (PK of `Allergens`), satisfying Heath’s lossless-join theorem (`R1 ∩ R2` is a superkey of `R1`). Every functional dependency (`ingredient_id -> ...`, `allergen_id -> name, slug`, `(ingredient_id, allergen_id) -> relation_type`, `tag_id -> name, slug`) is preserved within a single resulting table without cross-table FD checks.

2. **2NF/3NF Separation of Units and Canonical Ingredients from Transactional Lots and Recipe Lines.**
   - *Unnormalized starting schema:* `PantryLot_Flat(pantry_item_id, user_id, ingredient_id, ingredient_name, category, default_unit_id, unit_id, unit_symbol, measurement_type, base_multiplier, initial_quantity, remaining_quantity, storage_location, expiration_date)`.
   - *Problematic dependencies:* Transitive dependencies `pantry_item_id -> ingredient_id -> ingredient_name, category, default_unit_id` and `pantry_item_id -> unit_id -> unit_symbol, measurement_type, base_multiplier` would cause insertion, update, and deletion anomalies across `PantryItems`, `RecipeIngredients`, and `ShoppingListItems`.
   - *Final BCNF relations:* `Units(unit_id, ...)`, `Ingredients(ingredient_id, ..., default_unit_id)`, and `PantryItems(pantry_item_id, user_id, ingredient_id, unit_id, ...)`.
   - *Lossless join & dependency preservation:* `PantryItems ∩ Ingredients = {ingredient_id}` (PK of `Ingredients`) and `PantryItems ∩ Units = {unit_id}` (PK of `Units`), guaranteeing a lossless natural join and full preservation of all FDs.

3. **2NF/3NF Separation of Transactional Headers from Line Items and User/Post Interactions.**
   - Separating `Recipes` from `RecipeIngredients` and `RecipeDietaryTags`, `ShoppingLists` from `ShoppingListItems`, `ConsumptionEvents` from `ConsumptionItems`, and `FeedPosts` from `FeedPostImages`, `FeedPostLikes`, `FeedPostComments`, and `FeedPostBookmarks` removes repeating line-item groups (1NF) and prevents partial dependencies where header fields (such as `Recipes.title` or `ShoppingLists.status`) would otherwise depend only on `recipe_id` or `list_id` inside a composite-key line table (2NF). Every header–detail split shares the header’s primary key (`recipe_id`, `list_id`, `event_id`, `post_id`), guaranteeing lossless reconstruction and complete FD preservation.

4. **Rationale for Intentional Controlled Edge Cases (`SavedRecipes`, `FeedPostComments`, `Units`).**
   - **`SavedRecipes` (3NF):** Removing `recipe_id` to achieve strict BCNF for post-sourced saves would require splitting `SavedRecipes` into `DirectSavedRecipes(user_id, recipe_id)` and `PostSavedRecipes(user_id, source_post_id)`, which would break the single-table uniqueness invariant `(user_id, recipe_id)` and allow a member to save the same recipe twice (once directly and once via a post). Keeping `SavedRecipes` in 3NF with `RecipeService.save_recipe` validating `source_post.recipe_id = recipe_id` preserves uniqueness and lossless queries.
   - **`FeedPostComments` (conditional `parent_comment_id -> post_id`):** Splitting top-level comments and replies into two separate tables would eliminate the conditional transitive FD on replies, but would require `UNION ALL` queries to list comments chronologically per post and would break single-table `ON DELETE CASCADE` from `FeedPosts`. Retaining `post_id` on all comment rows and enforcing same-post parenting inside `FeedService.add_comment` (with `FOR UPDATE` locking) prevents anomalies while keeping indexed per-post reads fast.
   - **`Units.is_base_unit` (`base_multiplier -> is_base_unit`):** Retaining `is_base_unit` alongside `base_multiplier` allows MySQL 8 to compute `VIRTUAL` `base_dimension_key` and enforce at most one base unit per `measurement_type` via `UNIQUE (base_dimension_key)`. `UnitRepository.create` and `UnitRepository.update` derive `is_base_unit` directly from `base_multiplier == 1` in every write, eliminating manual update anomalies.

---

# 4. SQL Queries and CRUD Documentation (3 Points)

## 4.1 CRUD Operations

Every team member owns Create, Read, Update, and Delete operations across their assigned domain tables from Milestone 3.

| Operation / FR ID | C/R/U/D | Role / route | Tables | Responsible member |
|---|---|---|---|---|
| Register account with default preferences / `FR-01` | C | Guest / `POST /auth/register` | `Users`, `UserPreferences` | Can Sei Keçeci |
| Read account overview, preferences & public profile / `FR-02`, `FR-03` | R | Member / `GET /auth/account`; Any / `GET /users/<user_id>` | `Users`, `UserPreferences`, `UserDietaryTags`, `DietaryTags`, `UserFollows` | Can Sei Keçeci |
| Update profile, password, preferences, follows & bookmarks / `FR-02`, `FR-03` | U | Member / `POST /auth/profile`, `/auth/password`, `/auth/preferences`, `/users/<id>/follow`, `/feed/<id>/bookmark`; Admin / `POST /admin/users/<id>/status` | `Users`, `UserPreferences`, `UserDietaryTags`, `UserFollows`, `FeedPostBookmarks` | Can Sei Keçeci |
| Guided account deletion & preference reset / `FR-19` | D | Member / `POST /auth/delete`, `POST /auth/preferences/reset` | `Users`, `UserPreferences`, `UserDietaryTags`, `PantryItems`, `Recipes`, `ShoppingLists`, `ConsumptionEvents`, `FeedPosts` | Can Sei Keçeci |
| Create canonical or custom ingredient, unit, or pantry lot / `FR-04`, `FR-05` | C | Admin / `POST /ingredients/new`, `/ingredients/units/new`; Member / `POST /ingredients/custom`, `/pantry/new`, `/pantry/<id>/split` | `Units`, `Ingredients`, `IngredientAllergens`, `IngredientDietaryTags`, `PantryItems` | Hamza Çevikbaş |
| Browse catalog with allergen/dietary filters & owner pantry summary / `FR-04`, `FR-05`, `FR-06` | R | Any / `GET /ingredients`, `/ingredients/<id>`, `/ingredients/units`; Member / `GET /pantry`, `/pantry/summary` | `Units`, `Ingredients`, `Allergens`, `IngredientAllergens`, `IngredientDietaryTags`, `PantryItems`, `UserPreferences` | Hamza Çevikbaş |
| Update/verify ingredient, update unit, edit or split pantry lot / `FR-04`, `FR-05` | U | Admin / `POST /ingredients/<id>/edit`, `/ingredients/<id>/verify`, `/ingredients/units/<id>/edit`; Member / `POST /pantry/<id>/edit`, `/pantry/<id>/split` | `Units`, `Ingredients`, `IngredientAllergens`, `IngredientDietaryTags`, `PantryItems` | Hamza Çevikbaş |
| Delete unreferenced ingredient/unit or empty unreferenced pantry lot / `FR-04`, `FR-05` | D | Admin / `POST /ingredients/<id>/delete`, `/ingredients/units/<id>/delete`; Member / `POST /pantry/<id>/delete` | `Units`, `Ingredients`, `PantryItems` | Hamza Çevikbaş |
| Create recipe draft, ingredient lines, remix, or save recipe / `FR-07`, `FR-08` | C | Member / `POST /recipes/`, `/recipes/<id>/lines`, `/recipes/<id>/remix`, `/recipes/<id>/save` | `Recipes`, `RecipeIngredients`, `RecipeDietaryTags`, `SavedRecipes` | Ahmet Abalı |
| Search recipes, match pantry, preview shortages & view saved recipes / `FR-09`, `FR-10` | R | Any / `GET /recipes/`, `/recipes/<id>`; Member / `GET /recipes/mine`, `/recipes/saved` | `Recipes`, `RecipeIngredients`, `RecipeDietaryTags`, `DietaryTags`, `IngredientAllergens`, `PantryItems`, `Units`, `SavedRecipes` | Ahmet Abalı |
| Edit recipe header, replace tags, publish/unpublish, moderate / `FR-07`, `FR-20` | U | Member / `POST /recipes/<id>/edit`, `/tags`, `/publish`, `/unpublish`; Admin / `POST /recipes/<id>/moderate` | `Recipes`, `RecipeDietaryTags` | Ahmet Abalı |
| Remove recipe ingredient line, unsave recipe, or delete draft / `FR-07`, `FR-08` | D | Member / `POST /recipes/<id>/lines/<iid>/delete`, `/recipes/<id>/save` (`saved=0`), `/recipes/<id>/delete` | `Recipes`, `RecipeIngredients`, `SavedRecipes` | Ahmet Abalı |
| Create shopping list, add/merge item, add shortages, create feed post/photo/like/comment / `FR-11`–`FR-13` | C | Member / `POST /shopping-lists`, `/shopping-lists/<id>/items`, `/recipes/<id>/shortages`, `/feed`, `/feed/<id>/images`, `/feed/<id>/like`, `/feed/<id>/comments` | `ShoppingLists`, `ShoppingListItems`, `FeedPosts`, `FeedPostImages`, `FeedPostLikes`, `FeedPostComments` | Ömer Türk |
| View shopping lists, shortage preview, cooking feed & authorized photos / `FR-11`–`FR-13` | R | Member / `GET /shopping-lists`, `/shopping-lists/<id>`, `/shopping-lists/recipe-shortages/<id>`, `/feed`, `/feed/<id>`, `/feed/media/<key>` | `ShoppingLists`, `ShoppingListItems`, `FeedPosts`, `FeedPostImages`, `FeedPostLikes`, `FeedPostComments`, `FeedPostBookmarks`, `SavedRecipes` | Ömer Türk |
| Rename/archive list, confirm purchase into pantry, edit/moderate feed post, set cover / `FR-11`, `FR-12`, `FR-14`, `FR-20` | U | Member / `POST /shopping-lists/<id>/rename`, `/status`, `/items/<iid>/edit`, `/mark`, `/confirm`, `/feed/<id>/edit`, `/images/<img_id>/cover`; Admin / `POST /feed/<id>/moderation` | `ShoppingLists`, `ShoppingListItems`, `PantryItems`, `FeedPosts`, `FeedPostImages` | Ömer Türk |
| Delete shopping list/item, delete feed post/image, unlike, soft-delete comment / `FR-11`, `FR-12` | D | Member / `POST /shopping-lists/<id>/delete`, `/items/<iid>/delete`, `/feed/<id>/delete`, `/images/<img_id>/delete`, `/like` (`liked=0`), `/comments/<cid>/delete` | `ShoppingLists`, `ShoppingListItems`, `FeedPosts`, `FeedPostImages`, `FeedPostLikes`, `FeedPostComments` | Ömer Türk |
| Record atomic FIFO cooking or direct consumption event / `FR-15`, `FR-16` | C | Member / `POST /consumption/cooking`, `POST /consumption/direct` | `ConsumptionEvents`, `ConsumptionItems`, `PantryItems` | Selim Efe Aytemur |
| Read filtered consumption history & monthly usage report / `FR-17`, `FR-18` | R | Member / `GET /consumption`, `GET /reports` | `ConsumptionEvents`, `ConsumptionItems`, `PantryItems`, `Ingredients`, `Units`, `Recipes` | Selim Efe Aytemur |
| Correct consumption event with lot balance restoration & re-allocation / `FR-17` | U | Member / `POST /consumption/<event_id>/edit` | `ConsumptionEvents`, `ConsumptionItems`, `PantryItems` | Selim Efe Aytemur |
| Delete consumption event and restore deducted pantry stock / `FR-17` | D | Member / `POST /consumption/<event_id>/delete` | `ConsumptionEvents`, `ConsumptionItems`, `PantryItems` | Selim Efe Aytemur |

## 4.2 CRUD Implementation and Evidence

All mutations occur exclusively through Flask routes backed by parameterized `%s` SQL inside explicit `with transaction():` blocks; any validation failure, constraint error, or insufficient-stock error rolls back the entire transaction so partial state is never persisted.

### Operation 1 — Atomic Account Registration (`FR-01`, Create · Can Sei Keçeci)

- **Source:** `smart_pantry/controllers/auth.py` (`register`), `smart_pantry/services/account_service.py` (`AccountService.register`), `smart_pantry/repositories/user_repository.py` (`create_with_preferences`).
- **SQL:**

```sql
INSERT INTO Users (
    user_id, full_name, normalized_email, password_hash, role, is_active, token_version
)
VALUES (%s, %s, %s, %s, %s, 1, 0);

INSERT INTO UserPreferences (user_id, expiry_alert_days, preferred_sort_order)
VALUES (%s, %s, %s);
```

- **Validation & Consistency:** `AccountService.register` trims and lowercases `email`, checks password length (`8..128`), generates an RFC 9562 UUIDv7 `BINARY(16)` identifier, hashes the password with Argon2id, and inserts both `Users` and `UserPreferences` atomically. A duplicate `normalized_email` (`MySQL Error 1062`) triggers a rollback and returns `HTTP 409 Conflict` with a field error on `email`.
- **Live Chrome Evidence (`GET /auth/register`):**

![Chrome account registration form](images/m4_auth_register.png)

### Operation 2 — Owner-Scoped Pantry Listing & Lot Split (`FR-05`/`FR-06`, Read & Update/Create · Hamza Çevikbaş)

- **Source:** `smart_pantry/controllers/pantry.py` (`index`, `split`), `smart_pantry/services/pantry_service.py` (`inventory_summary`, `split_lot`), `smart_pantry/repositories/pantry_repository.py` (`split_owned_lot`).
- **SQL (Lot Split inside `transaction()`):**

```sql
SELECT p.pantry_item_id, p.user_id, p.ingredient_id, p.unit_id,
       p.initial_quantity, p.remaining_quantity, p.storage_location,
       p.expiration_date, p.storage_location_type, p.acquisition_type,
       p.condition_state, p.lot_code, p.barcode, p.brand, p.purchase_date,
       p.unit_cost, p.currency, p.purchased_from, p.notes,
       p.parent_pantry_item_id, p.source_recipe_id, p.fill_ratio
FROM PantryItems p
WHERE p.pantry_item_id = %s AND p.user_id = %s
FOR UPDATE;

UPDATE PantryItems
SET remaining_quantity = remaining_quantity - %s
WHERE pantry_item_id = %s AND user_id = %s AND remaining_quantity > %s;

INSERT INTO PantryItems (
    user_id, ingredient_id, unit_id, parent_pantry_item_id, source_recipe_id,
    lot_code, barcode, brand, initial_quantity, remaining_quantity,
    storage_location, storage_location_type, purchase_date, expiration_date,
    acquisition_type, condition_state, unit_cost, currency, purchased_from, notes
)
VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'split', %s, %s, %s, %s, %s);
```

- **Validation & Consistency:** The parent lot is locked with `FOR UPDATE`; splitting a quantity greater than or equal to `remaining_quantity` raises `ValidationError` (`HTTP 400`) and rolls back cleanly. The `VIRTUAL` column `fill_ratio` recalculates automatically on read.
- **Verified M3 Evidence (`GET /pantry` and JSON API from MySQL 8.0.46):**

![Chrome GET /pantry output](images/sec6_3_chrome_pantry.png)

![Flask JSON API and request logs](images/sec6_3_flask_json_and_logs.png)

- **Live Chrome Lot Split Evidence (`POST /pantry/1101/split` → `GET /pantry?q=Cocoa+Powder&sort=newest`):** Splitting `250 g` from parent lot `#1101` (`Cocoa Powder`, `1000 g`) atomically updates the parent balance to `750 / 1000 g` (`75%` `fill_ratio`) and creates the tracked child lot (`250 / 250 g`, `Frozen · Split from #1101`) in `Freezer Split Demo`.

![Chrome pantry lot split showing parent and child lineage](images/m4_pantry_split.png)

### Operation 3 — Recipe Publication, Remixing & Saved-Recipe Validation (`FR-07`/`FR-08`, Create/Update/Delete · Ahmet Abalı)

- **Source:** `smart_pantry/controllers/recipes.py` (`publish`, `remove_line`, `remix`, `toggle_save`), `smart_pantry/services/recipe_service.py`, `smart_pantry/repositories/recipe_repository.py`.
- **SQL (Protected Last-Line Removal & Validated Save):**

```sql
SELECT recipe_id, author_id, status FROM Recipes WHERE recipe_id = %s FOR UPDATE;
SELECT COUNT(*) AS line_count FROM RecipeIngredients WHERE recipe_id = %s;
DELETE FROM RecipeIngredients WHERE recipe_id = %s AND ingredient_id = %s;

INSERT INTO SavedRecipes (user_id, recipe_id, source_post_id)
VALUES (%s, %s, %s)
ON DUPLICATE KEY UPDATE
    source_post_id = COALESCE(VALUES(source_post_id), source_post_id);
```

- **Validation & Consistency:** `RecipeService.remove_ingredient` locks the `Recipes` row with `FOR UPDATE` and rejects deleting the last line of a published recipe (`HTTP 409`). `RecipeService.save_recipe` verifies that any supplied `source_post_id` exists, is visible to the viewer via `FeedRepository.get_visible_post`, and links to the exact same `recipe_id`, rolling back with `HTTP 400` on mismatch.
- **Live Chrome Evidence (`GET /recipes/1` showing `Published` badge, `Edit recipe`, `★ Saved`, `Remix recipe`, and `Cook` controls):**

![Chrome recipe detail with Save, Remix, and Cook controls](images/m4_recipe_detail.png)

### Operation 4 — Idempotent Purchase Confirmation & Verified-Cook Feed Post (`FR-14` & Feed, Create/Update · Ömer Türk)

- **Source:** `smart_pantry/controllers/shopping.py` (`confirm`), `smart_pantry/services/shopping_service.py` (`confirm_purchase`), `smart_pantry/controllers/feed.py` (`create`, `like`, `add_comment`), `smart_pantry/services/feed_service.py`.
- **SQL (Purchase Confirmation):**

```sql
SELECT list_id, user_id, status FROM ShoppingLists WHERE list_id = %s AND user_id = %s FOR UPDATE;

SELECT list_id, ingredient_id, unit_id, quantity, is_purchased, purchased_pantry_item_id
FROM ShoppingListItems
WHERE list_id = %s AND ingredient_id = %s
FOR UPDATE;

INSERT INTO PantryItems (
    user_id, ingredient_id, unit_id, initial_quantity, remaining_quantity,
    storage_location, expiration_date
)
VALUES (%s, %s, %s, %s, %s, %s, %s);

UPDATE ShoppingListItems
SET is_purchased = 1, purchased_pantry_item_id = %s
WHERE list_id = %s AND ingredient_id = %s;
```

- **Validation & Consistency:** Locking both `ShoppingLists` and `ShoppingListItems` with `FOR UPDATE` guarantees that concurrent or repeated confirmations return the existing `purchased_pantry_item_id` (`HTTP 200`) without creating a duplicate lot (`NFR-08`). On `POST /feed`, Pillow validates magic bytes, strips EXIF/GPS metadata, and writes WebP files inside the transaction; any SQL failure deletes the written WebP files and rolls back the transaction.
- **Verified M3 Evidence (Flow 2 Shopping Confirmation & Flow 3 Verified-Cook Feed Post on MySQL 8.0.46):**

![Chrome shopping list confirmation](images/sec7_3_chrome_shopping_confirm.png)

![MySQL Workbench shopping confirmation DB effect](images/sec7_3_db_effects.png)

![Chrome feed post detail](images/sec7_3_chrome_feed_post.png)

![MySQL Workbench cooking feed DB effect](images/sec7_3_db_effects2.png)

### Operation 5 — Atomic FIFO Consumption Logging, Correction & Deletion (`FR-15`–`FR-17`, Create/Update/Delete · Selim Efe Aytemur)

- **Source:** `smart_pantry/controllers/consumption.py` (`record_cooking`, `record_direct`, `correct`, `delete`), `smart_pantry/services/consumption_service.py`, `smart_pantry/repositories/consumption_repository.py`.
- **SQL (Event Deletion & Stock Restoration):**

```sql
SELECT event_id, user_id, event_type FROM ConsumptionEvents
WHERE event_id = %s AND user_id = %s FOR UPDATE;

SELECT ci.pantry_item_id, ci.quantity_deducted
FROM ConsumptionItems ci
WHERE ci.event_id = %s
ORDER BY ci.pantry_item_id ASC;

UPDATE PantryItems
SET remaining_quantity = LEAST(initial_quantity, remaining_quantity + %s)
WHERE pantry_item_id = %s AND user_id = %s;

DELETE FROM ConsumptionEvents WHERE event_id = %s AND user_id = %s;
```

- **Validation & Consistency:** `ConsumptionService.delete_event` locks the event and affected `PantryItems` lots in deterministic `pantry_item_id` order to avoid deadlocks, restores balances capped at `initial_quantity` (`chk_pantry_remaining_quantity`), and deletes `ConsumptionEvents` (cascading `ConsumptionItems`). Insufficient stock during cooking or correction rolls back the entire transaction (`NFR-09`).
- **Live Chrome Evidence (`GET /consumption` showing FIFO lot deductions, `Correct`, and `Delete` controls for `member001@pantrypal.test`):**

![Chrome consumption history and FIFO logging interface](images/m4_consumption_q05.png)

## 4.3 Complex SQL Queries

All six Milestone 2 analytical and transactional queries (`Q-01` through `Q-06`) are implemented alongside three Extended ER complex queries (`Cat-01`, `Feed-01`, `Feed-02`).

| Query ID / purpose | Related FR ID | Tables / SQL techniques | Responsible member |
|---|---|---|---|
| `Q-01`: Compatible-unit usable pantry totals, expiry breakdown & status counts | `FR-05`, `FR-06` | `PantryItems`, `Ingredients`, `Units`, `UserPreferences` / conditional `SUM(CASE ...)`, unit-multiplier normalization, `GROUP BY` | Hamza Çevikbaş |
| `Q-02`: Visible recipe search with multi-tag dietary & 1NF allergen exclusion | `FR-03`, `FR-09` | `Recipes`, `RecipeDietaryTags`, `RecipeIngredients`, `IngredientAllergens` / relational division via nested `NOT EXISTS`, `NOT EXISTS` allergen exclusion, allowlisted `ORDER BY` | Ahmet Abalı |
| `Q-03`: Pantry-to-recipe matching with serving scaling & FIFO expiring-stock priority | `FR-06`, `FR-08`, `FR-10` | `Recipes`, `RecipeIngredients`, `PantryItems`, `Ingredients`, `Units`, `RecipeDietaryTags` / multi-CTE pipeline, `SUM() OVER (... ROWS UNBOUNDED PRECEDING)` window function, `LEFT JOIN`, multi-key ranking | Ahmet Abalı |
| `Q-04`: Recipe shortage computation scaled to servings with shopping-list comparison | `FR-08`, `FR-10`, `FR-13` | `Recipes`, `RecipeIngredients`, `PantryItems`, `Ingredients`, `Units`, `ShoppingListItems` / CTEs `scaled` & `stock`, `GREATEST`, `HAVING shortage_base > 0` | Ömer Türk / Ahmet Abalı |
| `Q-05`: Row-locked FIFO lot allocation for cooking, direct use & corrections | `FR-15`, `FR-16`, `FR-17`, `NFR-09` | `PantryItems`, `Units`, `ConsumptionEvents`, `ConsumptionItems` / CTEs, `FOR SHARE OF p`, `SUM() OVER (PARTITION BY ingredient_id ORDER BY created_at, pantry_item_id ROWS UNBOUNDED PRECEDING)`, `LEAST`/`GREATEST` | Selim Efe Aytemur |
| `Q-06`: Monthly consumption event counts, canonical ingredient totals & top-cooked recipes | `FR-18` | `ConsumptionEvents`, `ConsumptionItems`, `PantryItems`, `Ingredients`, `Units`, `Recipes` / half-open date range `[start, end)`, base-multiplier unit conversion, `SUM`, `COUNT`, `GROUP BY` | Selim Efe Aytemur |
| `Cat-01`: Public ingredient search with 1NF allergen exclusion & dietary-profile filtering | `FR-04` | `Ingredients`, `Units`, `IngredientAllergens`, `IngredientDietaryTags` / correlated `NOT EXISTS` & `EXISTS`, escaped `LIKE`, allowlisted `ORDER BY`, pagination | Hamza Çevikbaş |
| `Feed-01`: Cooking feed visibility, like/comment counts, viewer flags & cover lookup | Extended ER | `FeedPosts`, `Users`, `Recipes`, `UserFollows`, `FeedPostBookmarks`, `FeedPostLikes`, `FeedPostComments`, `FeedPostImages`, `SavedRecipes` / correlated `COUNT`/`EXISTS` subqueries, conditional guest/member visibility | Ömer Türk / Can Sei Keçeci |
| `Feed-02`: Batch live pantry-readiness computation for recipes displayed on feed cards | Extended ER, `FR-10` | `PantryItems`, `Units`, `RecipeIngredients` / `WITH usable AS (...)` CTE, `LEFT JOIN`, `SUM(CASE ...)` grouped by `recipe_id` | Ömer Türk / Ahmet Abalı |

Three refinements were made relative to Milestone 2. First, `Q-02` gained an optional `NOT EXISTS` predicate against `RecipeIngredients` joined to `IngredientAllergens` to support 1NF allergen exclusion from migration `006`. Second, `Q-03` and `Q-05` explicitly specify `ROWS UNBOUNDED PRECEDING` in their FIFO window frames to avoid MySQL 8’s default `RANGE` peer-grouping bug when two lots share an identical `created_at` timestamp. Third, `Feed-01` uses a separate guest query when `viewer_id IS NULL` so public profile pages filter active public posts before `LIMIT 12` and return `0` for all viewer-specific flags.

## 4.4 Complex Query Implementation and Evidence

### `Q-01` — Compatible-Unit Pantry Aggregation (`smart_pantry/repositories/pantry_repository.py`, `GET /pantry` & `GET /pantry/summary`)

The query converts every usable lot whose `measurement_type` matches its ingredient’s canonical default unit into base units (`p.remaining_quantity * u.base_multiplier`) and divides by `du.base_multiplier`, separating available, soon-expiring, and expired quantities in a single scan.

```sql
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
         AND p.expiration_date >= %s AND p.expiration_date <= %s
         AND u.measurement_type = du.measurement_type
        THEN (p.remaining_quantity * u.base_multiplier) / du.base_multiplier
        ELSE 0 END), 0) AS expiring_quantity,
    COALESCE(SUM(CASE
        WHEN p.remaining_quantity > 0
         AND p.expiration_date IS NOT NULL
         AND p.expiration_date < %s
         AND u.measurement_type = du.measurement_type
        THEN (p.remaining_quantity * u.base_multiplier) / du.base_multiplier
        ELSE 0 END), 0) AS expired_quantity
FROM PantryItems p
INNER JOIN Ingredients i ON i.ingredient_id = p.ingredient_id
INNER JOIN Units u ON u.unit_id = p.unit_id
INNER JOIN Units du ON du.unit_id = i.default_unit_id
WHERE p.user_id = %s
GROUP BY i.ingredient_id, i.name, i.category, du.unit_id, du.symbol, du.measurement_type
ORDER BY i.name ASC, i.ingredient_id ASC;
```

- **Evidence:** Verified in Chrome and JSON output (`images/sec6_3_chrome_pantry.png` and `images/sec6_3_flask_json_and_logs.png` in Section 4.2, showing canonical totals such as `Green Beans: 3725 g`, `Rolled Oats: 1800 g`, and `Kefir: 1653.75 ml` with `38` expired lots excluded).

### `Q-03` — Pantry-to-Recipe Matching & Expiring-Stock Ranking (`smart_pantry/repositories/recipe_repository.py`, `GET /recipes/?match=1`)

The query filters visible recipes by dietary tags, scales each recipe line to the requested servings, aggregates usable stock per ingredient and measurement dimension, computes per-lot FIFO cumulative stock via a window function, and ranks recipes by full cookability, fewest shortage lines, and highest usage of soon-expiring lots.

```sql
WITH visible AS (
    SELECT r.recipe_id, r.author_id, r.title, r.instructions,
           r.base_servings, r.prep_time_in_minutes, r.status,
           r.moderation_reason, r.created_at, r.updated_at
    FROM Recipes r
    WHERE r.status = 'published' OR r.author_id = %s
),
eligible AS (
    SELECT e.* FROM visible e WHERE TRUE
),
scaled AS (
    SELECT e.recipe_id, ri.ingredient_id, ri.unit_id AS required_unit_id,
           ri.required_quantity * %s / e.base_servings AS required_base,
           u.measurement_type
    FROM eligible e
    JOIN RecipeIngredients ri ON ri.recipe_id = e.recipe_id
    JOIN Units u ON u.unit_id = ri.unit_id
),
stock AS (
    SELECT pi.ingredient_id, u.measurement_type,
           SUM(pi.remaining_quantity * u.base_multiplier) AS available_base
    FROM PantryItems pi
    JOIN Units u ON u.unit_id = pi.unit_id
    WHERE pi.user_id = %s
      AND pi.remaining_quantity > 0
      AND (pi.expiration_date IS NULL OR pi.expiration_date >= CURDATE())
    GROUP BY pi.ingredient_id, u.measurement_type
),
fifo AS (
    SELECT pi.ingredient_id, u.measurement_type,
           pi.remaining_quantity * u.base_multiplier AS lot_base,
           (pi.expiration_date IS NOT NULL AND pi.expiration_date <= %s) AS expires_soon,
           SUM(pi.remaining_quantity * u.base_multiplier) OVER (
               PARTITION BY pi.ingredient_id, u.measurement_type
               ORDER BY pi.created_at ASC, pi.pantry_item_id ASC
               ROWS UNBOUNDED PRECEDING
           ) - (pi.remaining_quantity * u.base_multiplier) AS prior_base
    FROM PantryItems pi
    JOIN Units u ON u.unit_id = pi.unit_id
    WHERE pi.user_id = %s
      AND pi.remaining_quantity > 0
      AND (pi.expiration_date IS NULL OR pi.expiration_date >= CURDATE())
),
line_state AS (
    SELECT s.recipe_id, s.ingredient_id, s.required_unit_id, s.required_base,
           COALESCE(st.available_base, 0) AS available_base,
           GREATEST(s.required_base - COALESCE(st.available_base, 0), 0) AS shortage_base,
           COALESCE(SUM(
               CASE WHEN f.expires_soon THEN
                   GREATEST(LEAST(s.required_base - COALESCE(f.prior_base, 0), f.lot_base), 0)
               ELSE 0 END
           ), 0) AS expiring_used_base
    FROM scaled s
    LEFT JOIN stock st ON st.ingredient_id = s.ingredient_id AND st.measurement_type = s.measurement_type
    LEFT JOIN fifo f ON f.ingredient_id = s.ingredient_id AND f.measurement_type = s.measurement_type
    GROUP BY s.recipe_id, s.ingredient_id, s.required_unit_id, s.required_base
),
recipe_state AS (
    SELECT recipe_id,
           SUM(shortage_base) AS total_shortage_base,
           SUM(CASE WHEN shortage_base > 0 THEN 1 ELSE 0 END) AS shortage_line_count,
           SUM(CASE WHEN expiring_used_base > 0 THEN 1 ELSE 0 END) AS expiring_line_count
    FROM line_state GROUP BY recipe_id
)
SELECT e.recipe_id, e.title, rs.shortage_line_count, rs.expiring_line_count,
       ls.ingredient_id, i.name AS ingredient_name, du.symbol AS default_symbol,
       ls.required_base / du.base_multiplier AS required_qty,
       ls.available_base / du.base_multiplier AS available_qty,
       ls.shortage_base / du.base_multiplier AS shortage_qty
FROM recipe_state rs
JOIN eligible e ON e.recipe_id = rs.recipe_id
JOIN line_state ls ON ls.recipe_id = rs.recipe_id
JOIN Ingredients i ON i.ingredient_id = ls.ingredient_id
JOIN Units du ON du.unit_id = i.default_unit_id
ORDER BY (rs.total_shortage_base = 0) DESC,
         rs.shortage_line_count ASC,
         rs.expiring_line_count DESC,
         e.prep_time_in_minutes ASC,
         e.title ASC, e.recipe_id ASC, ls.ingredient_id ASC
LIMIT %s OFFSET %s;
```

- **Verified M3 Evidence (`GET /recipes/?q=Creamy+Strawberry+Pilaf+%23102&match=1&servings=2` in Chrome):**

![Chrome recipe match output](images/sec7_3_chrome_recipes_match.png)

### `Q-04` — Recipe Shortage Computation (`smart_pantry/repositories/recipe_repository.py`, `GET /shopping-lists/recipe-shortages/<recipe_id>`)

The query compares serving-scaled recipe requirements against usable pantry stock and optionally displays quantities already queued on a target shopping list.

```sql
WITH scaled AS (
    SELECT ri.ingredient_id,
           ri.required_quantity * %s / r.base_servings AS required_base,
           u.measurement_type
    FROM Recipes r
    JOIN RecipeIngredients ri ON ri.recipe_id = r.recipe_id
    JOIN Units u ON u.unit_id = ri.unit_id
    WHERE r.recipe_id = %s
),
stock AS (
    SELECT pi.ingredient_id, u.measurement_type,
           SUM(pi.remaining_quantity * u.base_multiplier) AS available_base
    FROM PantryItems pi
    JOIN Units u ON u.unit_id = pi.unit_id
    WHERE pi.user_id = %s
      AND pi.remaining_quantity > 0
      AND (pi.expiration_date IS NULL OR pi.expiration_date >= CURDATE())
    GROUP BY pi.ingredient_id, u.measurement_type
)
SELECT i.ingredient_id, i.name AS ingredient_name,
       du.unit_id AS default_unit_id, du.symbol AS default_symbol,
       du.base_multiplier AS default_multiplier,
       GREATEST(s.required_base - COALESCE(st.available_base, 0), 0) AS shortage_base,
       sli.quantity * su.base_multiplier AS list_base
FROM scaled s
JOIN Ingredients i ON i.ingredient_id = s.ingredient_id
JOIN Units du ON du.unit_id = i.default_unit_id
LEFT JOIN stock st ON st.ingredient_id = s.ingredient_id
    AND st.measurement_type = s.measurement_type
LEFT JOIN ShoppingListItems sli ON sli.list_id = %s
    AND sli.ingredient_id = s.ingredient_id
LEFT JOIN Units su ON su.unit_id = sli.unit_id
HAVING shortage_base > 0
ORDER BY i.name ASC, i.ingredient_id ASC;
```

- **Live Output & Chrome Evidence (`GET /shopping-lists/recipe-shortages/2?servings=2` for `member001@pantrypal.test`):** For `Roasted Tortilla Wrap Bowl #2` scaled to `2` servings, `Q-04` returns six missing canonical ingredient lines (`Tomato: 300 g`, `Potato: 1000 g`, `Tortilla Wrap: 12 pc`, `Almond Milk: 30 ml`, `Maple Syrup: 20 ml`, and `Dry Yeast: 300 g`) ready for one-click shopping list insertion.

![Chrome recipe shortage preview (Q-04)](images/m4_shortages_q04.png)

### `Q-05` — Row-Locked FIFO Consumption Allocation (`smart_pantry/repositories/consumption_repository.py`, `POST /consumption/cooking` & `/consumption/direct`)

After locking candidate lots in deterministic `pantry_item_id` order, the query computes cumulative prior base availability per ingredient using `ROWS UNBOUNDED PRECEDING` and allocates exact deductions from the oldest unexpired lots first, adding back prior deductions when correcting an existing event.

```sql
WITH requirements AS (
    SELECT %s AS ingredient_id, CAST(%s AS CHAR(16)) AS measurement_type,
           CAST(%s AS DECIMAL(30,12)) AS required_base_quantity
),
eligible_lots AS (
    SELECT p.pantry_item_id, p.ingredient_id, p.created_at, u.base_multiplier,
           r.required_base_quantity,
           (p.remaining_quantity + COALESCE(old_ci.quantity_deducted, 0))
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
      AND p.pantry_item_id IN (%s)
      AND (p.expiration_date IS NULL OR p.expiration_date >= %s)
      AND p.remaining_quantity + COALESCE(old_ci.quantity_deducted, 0) > 0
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
           LEAST(available_base, GREATEST(required_base_quantity - prior_base, 0)) AS allocated_base
    FROM ranked_lots
)
SELECT pantry_item_id, ROUND(allocated_base / base_multiplier, 6) AS quantity
FROM allocated_lots
WHERE allocated_base > 0
ORDER BY ingredient_id, created_at, pantry_item_id;
```

- **Live Output & Chrome Evidence (`GET /consumption` for `member001@pantrypal.test`, shown in Section 4.2 Operation 5 above):** The ledger displays `7` recorded consumption events with exact per-lot FIFO deductions, including Event `#481` (`Weeknight Dry Yeast Bowl #1`, `1` serving, `2026-11-23 18:16`: `Lot #1601 Ground Beef: -41.31 g`, `Lot #901 Green Lentils: -8.20125 g`, `Lot #2901 Cheddar Cheese: -55.08 g`) and Event `#97` (`Weeknight Dry Yeast Pilaf #97`, `2026-11-19 18:31`: `Lot #1601 Ground Beef: -180 g`, `Lot #901 Green Lentils: -7.5 g`, `Lot #2901 Cheddar Cheese: -80 g`).

### `Q-06` — Monthly Ingredient Consumption Totals & Top-Cooked Recipes (`smart_pantry/repositories/consumption_repository.py`, `GET /reports`)

The query uses a half-open timestamp interval `[start_at, end_at)` backed by `idx_consumption_user_date` to sum each member's monthly deductions in canonical default units and rank cooked recipes by frequency.

```sql
SELECT i.ingredient_id, i.name AS ingredient_name,
       du.unit_id, du.symbol AS unit_symbol,
       SUM(ci.quantity_deducted * lu.base_multiplier) / du.base_multiplier AS quantity
FROM ConsumptionEvents e
JOIN ConsumptionItems ci ON ci.event_id = e.event_id
JOIN PantryItems p ON p.pantry_item_id = ci.pantry_item_id AND p.user_id = e.user_id
JOIN Ingredients i ON i.ingredient_id = p.ingredient_id
JOIN Units lu ON lu.unit_id = p.unit_id
JOIN Units du ON du.unit_id = i.default_unit_id
WHERE e.user_id = %s
  AND e.consumed_at >= %s AND e.consumed_at < %s
GROUP BY i.ingredient_id, i.name, du.unit_id, du.symbol, du.base_multiplier
ORDER BY i.name, i.ingredient_id;
```

- **Live Output & Chrome Evidence (`GET /reports?year=2026&month=11` for `member001@pantrypal.test`):** For November 2026, `Q-06` aggregates `4` total events (`4` cooking sessions, `0` direct usage), canonical ingredient totals (`Cheddar Cheese: 191.56 g`, `Green Lentils: 36.12 g`, `Ground Beef: 474.21 g`), and `4` cooked recipes (`Weeknight Dry Yeast Bowl #1`, `Weeknight Dry Yeast Pilaf #97`, `Weeknight Sardines Bake #65`, and `Weeknight Vegetable Broth Soup #33`).

![Chrome monthly consumption report (Q-06)](images/m4_reports_q06.png)

### `Feed-02` — Batch Live Pantry Readiness for Feed Cards (`smart_pantry/repositories/feed_repository.py`, `GET /feed` & `GET /`)

For every recipe featured on the current feed page, the query evaluates in a single database round-trip whether the signed-in member holds sufficient non-expired compatible stock to cook the recipe at its base servings.

```sql
WITH usable AS (
    SELECT pi.ingredient_id, u.measurement_type,
           SUM(pi.remaining_quantity * u.base_multiplier) AS available_base
    FROM PantryItems pi
    JOIN Units u ON u.unit_id = pi.unit_id
    WHERE pi.user_id = %s
      AND pi.remaining_quantity > 0
      AND (pi.expiration_date IS NULL OR pi.expiration_date >= CURDATE())
    GROUP BY pi.ingredient_id, u.measurement_type
)
SELECT ri.recipe_id,
       COUNT(*) AS line_count,
       SUM(
           CASE
               WHEN COALESCE(st.available_base, 0) >= ri.required_quantity * ru.base_multiplier
               THEN 0 ELSE 1
           END
       ) AS missing_count
FROM RecipeIngredients ri
JOIN Units ru ON ru.unit_id = ri.unit_id
LEFT JOIN usable st
  ON st.ingredient_id = ri.ingredient_id
 AND st.measurement_type = ru.measurement_type
WHERE ri.recipe_id IN (%s)
GROUP BY ri.recipe_id;
```

- **Live Output & Chrome Evidence (`GET /` for signed-in `member001@pantrypal.test`):** The Home cooking feed evaluates `Feed-02` in a single batch query across all recipe-linked posts on the page, rendering live missing-ingredient counts (`Missing 10 ingredients`, `Missing 8 ingredients`, `Missing 6 ingredients`) alongside `Everyone` / `Following` / `Bookmarks` / `My posts` tabs and `★ Recipe saved` indicators.

![Chrome signed-in Home cooking feed with live pantry-readiness badges](images/m4_feed_home.png)

---

# 5. Flask Architecture and Application Documentation (3 Points)

## 5.1 Technology Stack and Project Structure

The application is implemented with Python 3.11+, Flask 3.1.3, Jinja2, Bulma CSS 1.0.4, vanilla JavaScript, and MySQL 8.0 (InnoDB) connected through `mysqlclient` (`>=2.2,<3`, `MySQLdb.cursors.DictCursor`). No ORM (such as SQLAlchemy) and no SQLite database are used anywhere in the repository. Additional runtime dependencies pinned in `requirements.txt` are `python-dotenv` (`>=1.0,<2`), `argon2-cffi` (`>=23.1,<26`), `PyJWT` (`>=2.9,<3`), and `Pillow` (`>=11,<13`).

```text
smart-pantry-platform/
├── manage.py                       # CLI for migrations, deterministic seeding, benchmarks & server
├── requirements.txt                # Pinned Python dependencies (Flask, mysqlclient, Pillow, etc.)
├── .env.example                    # Environment configuration template (no secrets)
├── demo/                           # Standalone MySQL Workbench synthetic data & query scripts
├── migrations/                     # Append-only raw-SQL .up.sql / .down.sql scripts (001–009)
├── scripts/
│   └── backup_restore.py           # Logical mysqldump / restore helper
├── smart_pantry/
│   ├── __init__.py, __main__.py    # Package exports and `python -m smart_pantry` entrypoint
│   ├── app.py                      # Application factory registering 11 Flask Blueprints
│   ├── config.py                   # Environment-backed Config & TestConfig
│   ├── seed_data.py                # Curated 10 units, 8 dietary tags & 120 ingredients
│   ├── seed_generator.py           # Fixed-seed 14-table functional, Extended/Feed & benchmark loaders
│   ├── benchmark.py                # p95 latency benchmark & MySQL EXPLAIN analyzer
│   ├── core/                       # database.py, errors.py, identifiers.py, images.py, migration_runner.py, security.py
│   ├── models/                     # Domain dataclasses & validators (account, consumption, feed, pantry, recipe, shopping)
│   ├── repositories/               # Handwritten parameterized SQL (user, preference, catalog, pantry, recipe, shopping, consumption, feed, social)
│   ├── services/                   # Transactional business workflows (account, catalog, pantry, recipe, shopping, consumption, feed, social)
│   └── controllers/                # Flask Blueprints (main, auth, admin, ingredients, pantry, recipes, shopping, consumption, feed, social)
├── templates/                      # Jinja2 views (layout, home, error, _form_macros, admin, auth, consumption, feed, ingredients, pantry, recipes, reports, shopping, social)
├── static/                         # Custom CSS (site.css) & JS (navbar.js, shopping.js)
├── uploads/feed/                   # Runtime EXIF-stripped WebP feed photos (git-ignored)
└── tests/                          # Offline unit/contract/controller/security tests & live MySQL integration tests
```

The codebase follows a strict layered MVC separation. Controllers (`smart_pantry/controllers/`) parse HTTP form, JSON, and multipart payloads, enforce authentication, role checks, and CSRF tokens, and render Jinja templates or JSON responses. Services (`smart_pantry/services/`) own transaction boundaries via `with transaction():` and enforce cross-table invariants. Repositories (`smart_pantry/repositories/`) contain exclusively handwritten parameterized `%s` SQL and never commit or roll back independently.

## 5.2 Database Connectivity and Raw SQL Integration

Database connections are managed in `smart_pantry/core/database.py` using `mysqlclient` with `charset="utf8mb4"`, `use_unicode=True`, `DictCursor`, and `autocommit=False`. One connection is opened lazily per Flask request in `flask.g.db` and rolled back and closed on application-context teardown (`close_db`). Multi-statement service workflows execute inside `transaction()`, which commits on normal exit and rolls back completely if any validation or MySQL error occurs. All user-supplied values bind through `%s` placeholders, and dynamic sort keys are resolved strictly through static Python dictionaries (`PANTRY_SORT_CLAUSES`, `INGREDIENT_SORT_CLAUSES`, `VALID_RECIPE_SORT_ORDERS`). Representative SQL queries appear in Section 4.

```python
# Source: smart_pantry/core/database.py (credentials loaded via .env into app.config)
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
    if "db" not in g:
        g.db = connect_from_config(current_app.config)
    return g.db

def close_db(_error=None) -> None:
    connection = g.pop("db", None)
    if connection is None:
        return
    try:
        connection.rollback()
    finally:
        connection.close()

@contextmanager
def transaction(connection=None) -> Iterator:
    connection = connection or get_db()
    try:
        yield connection
    except Exception:
        connection.rollback()
        raise
    else:
        connection.commit()
```

## 5.3 Routes, Pages and Database Operations

| Route / method | View function / page | FR ID / role | DB operation / query ID |
|---|---|---|---|
| `/` (`GET`) | `home_page` / `home.html` (guest) or `feed/index.html` (member) | Extended ER / Any | None (guest); `SELECT` / `Feed-01`, `Feed-02` (member) |
| `/auth/register` (`GET`, `POST`) | `auth.register` / `auth/register.html` | `FR-01` / Guest | `INSERT` (`Users`, `UserPreferences`) |
| `/auth/login` (`GET`, `POST`) | `auth.login` / `auth/login.html` | `FR-02` / Guest | `SELECT` (`Users`) |
| `/auth/logout` (`POST`) | `auth.logout` / redirect | `FR-02` / Member, Admin | `UPDATE` (`Users.token_version`) |
| `/auth/account` (`GET`) | `auth.account` / `auth/account.html` | `FR-02`, `FR-03` / Member, Admin | `SELECT` (`Users`, `UserPreferences`, `UserDietaryTags`, `DietaryTags`, `Units`) |
| `/auth/profile` (`POST`) | `auth.update_profile` / redirect | `FR-02` / Member, Admin | `UPDATE` (`Users`) |
| `/auth/password` (`POST`) | `auth.change_password` / redirect | `FR-02` / Member, Admin | `SELECT`, `UPDATE` (`Users`) |
| `/auth/preferences` (`POST`) | `auth.update_preferences` / redirect | `FR-03` / Member, Admin | `SELECT` (`Units`), `UPDATE` (`UserPreferences`), `DELETE`/`INSERT` (`UserDietaryTags`) |
| `/auth/preferences/reset` (`POST`) | `auth.reset_preferences` / redirect | `FR-03`, `FR-19` / Member, Admin | `UPDATE` (`UserPreferences`), `DELETE` (`UserDietaryTags`) |
| `/auth/delete` (`POST`) | `auth.delete_account` / redirect | `FR-19` / Member, Admin | `SELECT ... FOR UPDATE`, 5-step `DELETE` across owned tables + disk image cleanup |
| `/admin/users` (`GET`) | `admin.users_index` / `admin/users.html` | `FR-02` / Admin | `SELECT` (`Users`, paginated) |
| `/admin/users/<user_id>/status` (`POST`) | `admin.update_user_status` / redirect | `FR-02` / Admin | `UPDATE` (`Users.is_active`, `role`, `token_version`) |
| `/ingredients` (`GET`) | `ingredients.index` / `ingredients/index.html` | `FR-04` / Any | `SELECT` / `Cat-01` (`Ingredients`, `Units`, `IngredientAllergens`, `IngredientDietaryTags`) |
| `/ingredients/<int:id>` (`GET`) | `ingredients.detail` / `ingredients/detail.html` | `FR-04` / Any | `SELECT` (`Ingredients`, `Units`, `IngredientAllergens`, `IngredientDietaryTags`, ref counts) |
| `/ingredients/custom` (`GET`, `POST`) | `ingredients.create_custom` / `ingredients/form.html` | `FR-04` / Member, Admin | `INSERT` (`Ingredients` with `is_verified=0`, allergens, tags) |
| `/ingredients/new` (`GET`, `POST`) | `ingredients.create` / `ingredients/form.html` | `FR-04` / Admin | `INSERT` (`Ingredients` with `is_verified=1`, `verified_by`, `verified_at`) |
| `/ingredients/<int:id>/edit` (`GET`, `POST`) | `ingredients.edit` / `ingredients/form.html` | `FR-04` / Admin | `SELECT`, `UPDATE` (`Ingredients`, allergens, tags) |
| `/ingredients/<int:id>/verify` (`POST`) | `ingredients.verify` / redirect or JSON | `FR-04` / Admin | `UPDATE` (`Ingredients.is_verified`, `verified_by`, `verified_at`) |
| `/ingredients/<int:id>/delete` (`POST`) | `ingredients.delete` / redirect or JSON | `FR-04` / Admin | `SELECT` ref counts, `DELETE` (`Ingredients`) |
| `/ingredients/units` (`GET`) | `ingredients.units_index` / `ingredients/units.html` | `FR-04` / Any | `SELECT` (`Units`) |
| `/ingredients/units/new`, `/<id>/edit`, `/<id>/delete` | `ingredients.create_unit`, `edit_unit`, `delete_unit` / `unit_form.html` | `FR-04` / Admin | `INSERT`, `UPDATE` (syncs `is_base_unit`), `DELETE` (`Units`) |
| `/pantry`, `/pantry/summary` (`GET`) | `pantry.index`, `pantry.summary` / `pantry/index.html` | `FR-05`, `FR-06` / Member, Admin | `SELECT` / `Q-01` (`PantryItems`, `Ingredients`, `Units`, `UserPreferences`) |
| `/pantry/new`, `/<id>/edit`, `/<id>/split`, `/<id>/delete` | `pantry.create`, `edit`, `split`, `delete` / `pantry/form.html` | `FR-05` / Member, Admin | `SELECT ... FOR UPDATE`, `INSERT`, `UPDATE`, `DELETE` (`PantryItems`) |
| `/recipes/` (`GET`, `POST`) | `recipes.index`, `recipes.create` / `recipes/index.html` | `FR-07`, `FR-09`, `FR-10` / Any (`GET`), Member (`POST`) | `SELECT` / `Q-02`, `Q-03`; `INSERT` (`Recipes`) |
| `/recipes/mine`, `/recipes/saved`, `/recipes/new` (`GET`) | `recipes.mine`, `saved`, `new` / `mine.html`, `saved.html`, `form.html` | `FR-07`, Extended ER / Member, Admin | `SELECT` (`Recipes`, `SavedRecipes`, catalog options) |
| `/recipes/<int:id>` (`GET`) | `recipes.detail` / `recipes/detail.html` | `FR-08`–`FR-10` / Any (published) or Author | `SELECT` / `Q-03`, `Q-04` (`Recipes`, `RecipeIngredients`, `PantryItems`, `SavedRecipes`) |
| `/recipes/<int:id>/edit`, `/lines`, `/lines/<iid>/delete`, `/tags`, `/publish`, `/unpublish`, `/delete`, `/remix`, `/save` | `recipes.*` / `recipes/form.html` or redirect | `FR-07`, `FR-08`, Extended ER / Owner or Member | `SELECT ... FOR UPDATE`, `INSERT`, `UPDATE`, `DELETE` (`Recipes`, `RecipeIngredients`, `RecipeDietaryTags`, `SavedRecipes`) |
| `/recipes/<int:id>/moderate` (`POST`) | `recipes.moderate` / redirect | `FR-20` / Admin | `UPDATE` (`Recipes.status`, `moderated_by`, `moderation_reason`, `moderated_at`) |
| `/shopping-lists` (`GET`, `POST`), `/shopping-lists/<id>` (`GET`) | `shopping.index`, `create`, `show` / `shopping/index.html`, `show.html` | `FR-11`, `FR-12` / Member, Admin | `SELECT`, `INSERT` (`ShoppingLists`, `ShoppingListItems`) |
| `/shopping-lists/<id>/rename`, `/status`, `/delete`, `/items`, `/items/<iid>/edit`, `/mark`, `/delete`, `/confirm` (`POST`) | `shopping.*` / redirect or JSON | `FR-11`, `FR-12`, `FR-14` / Owner | `SELECT ... FOR UPDATE`, `INSERT`, `UPDATE`, `DELETE` (`ShoppingLists`, `ShoppingListItems`, `PantryItems`) |
| `/shopping-lists/recipe-shortages/<id>` (`GET`), `/recipes/<id>/shortages` (`POST`) | `shopping.shortages`, `shortages.add_shortages` / `shopping/shortages.html` | `FR-13` / Member, Admin | `SELECT` / `Q-04`, `INSERT`/`UPDATE` (`ShoppingLists`, `ShoppingListItems`) |
| `/consumption` (`GET`), `/consumption/cooking`, `/consumption/direct` (`POST`) | `consumption.index`, `record_cooking`, `record_direct` / `consumption/index.html` | `FR-15`, `FR-16` / Member, Admin | `SELECT`, `Q-05` FIFO lock & deduct, `INSERT` (`ConsumptionEvents`, `ConsumptionItems`), `UPDATE` (`PantryItems`) |
| `/consumption/<event_id>/edit` (`GET`, `POST`), `/consumption/<event_id>/delete` (`POST`) | `consumption.edit`, `correct`, `delete` / `consumption/edit.html` | `FR-17` / Owner | `SELECT ... FOR UPDATE`, `Q-05`, `UPDATE` (`PantryItems`, `ConsumptionEvents`), `DELETE` (`ConsumptionEvents`, `ConsumptionItems`) |
| `/reports` (`GET`) | `reports.monthly` / `reports/monthly.html` | `FR-18` / Member, Admin | `SELECT` / `Q-06` (`ConsumptionEvents`, `ConsumptionItems`, `PantryItems`, `Ingredients`, `Units`, `Recipes`) |
| `/feed` (`GET`, `POST`), `/feed/<id>` (`GET`), `/feed/<id>/edit`, `/delete`, `/moderation`, `/images`, `/images/<img_id>/cover`, `/images/<img_id>/delete`, `/like`, `/comments`, `/comments/<cid>/delete` (`POST`), `/feed/media/<key>` (`GET`) | `feed.*` / `feed/index.html`, `feed/show.html` | Extended ER, `FR-20` / Member (Admin for moderation) | `SELECT` / `Feed-01`, `Feed-02`, `INSERT`, `UPDATE`, `DELETE` (`FeedPosts`, `FeedPostImages`, `FeedPostLikes`, `FeedPostComments`) |
| `/users/<user_id>` (`GET`), `/users/<user_id>/follow` (`POST`), `/feed/<id>/bookmark` (`POST`) | `social.profile`, `toggle_follow`, `toggle_bookmark` / `social/profile.html` | Extended ER / Any (`GET`), Member (`POST`) | `SELECT` (`Users`, `UserFollows`, `FeedPosts`, `Recipes`), `INSERT`/`DELETE` (`UserFollows`, `FeedPostBookmarks`) |

## 5.4 Web Interface and Integrated Application Flow

Server-rendered Jinja2 templates inherit from `templates/layout.html`, which loads Bulma CSS 1.0.4, `static/css/site.css`, and `static/js/navbar.js` while rendering role-aware navigation links and flash alerts. Shared macro `csrf_field()` in `templates/_form_macros.html` embeds a signed timed CSRF token in every state-changing HTML form. Endpoints for catalog, pantry, shopping, consumption, reports, social actions, and the cooking feed negotiate content via `wants_json_response()` so browser forms receive flash redirects while API clients receive structured JSON with matching HTTP status codes.

In a typical end-to-end member workflow, a user signs in and lands on `/` (which renders the cooking feed with `All`, `Following`, `Bookmarks`, and `Mine` tabs and live `Ready to cook` badges from `Feed-02`). From `/pantry`, the member inspects usable canonical totals (`Q-01`), splits a bulk lot into a freezer child lot, or submits a missing item via `/ingredients/custom?next=/pantry/new`. On `/recipes/?match=1`, the member runs `Q-03` to prioritize recipes using soon-expiring stock, queues shortages into a shopping list (`Q-04`), confirms purchased items into new pantry lots (`FR-14`), logs atomic FIFO cooking deductions on `/consumption/cooking` (`Q-05`), inspects monthly ingredient totals on `/reports` (`Q-06`), and shares a verified-cook post with EXIF-stripped WebP photos on `/feed`. Verified browser screenshots for pantry inventory, recipe matching, shopping purchase confirmation, and feed post details appear in Sections 4.2 and 4.4.

- **Additional Final-Build Chrome UI Screenshots (`/users/<user_id>` and `/ingredients/custom`; `/`, `/pantry/<id>/split`, `/consumption`, and `/reports` appear in Sections 4.2 and 4.4):**

![Chrome public member profile and social follow graph](images/m4_social_profile.png)

![Chrome member custom ingredient submission form](images/m4_custom_ingredient.png)

## 5.5 Authentication and Authorization

Authentication and authorization are centralized in `smart_pantry/core/security.py` and `smart_pantry/services/account_service.py`. Passwords are never stored in plaintext and are hashed using `argon2-cffi` (`Argon2id` PHC strings). Successful login or registration issues an `HS256` JWT stored in an `HttpOnly`, `SameSite=Lax` cookie (`pantry_access_token`) containing `sub` (user UUID), `role`, `tv` (`token_version`), `iat`, and `exp`. On every request, `before_request` decodes the JWT and reloads the user record from `Users` to verify that `is_active = 1` and `token_version` matches the token claim; signing out (`POST /auth/logout`), rotating a password (`POST /auth/password`), or disabling an account (`POST /admin/users/<id>/status`) increments `Users.token_version`, immediately invalidating all previously issued cookies.

Protected routes apply `@login_required` (returning `HTTP 401` for unauthenticated requests) and `@role_required("admin")` (returning `HTTP 403` for non-admin members). All state-changing `POST` handlers enforce `validate_csrf()` via timed `itsdangerous` tokens bound to `SECRET_KEY`. Resource ownership (`NFR-02`) is enforced in SQL by binding `user_id = %s` or `author_id = %s` in every owner-scoped query across pantry, recipes, shopping lists, consumption events, and feed media serving (`/feed/media/<storage_key>`).

```python
# Source: smart_pantry/core/security.py (representative JWT issuance & RBAC guard)
def create_access_token(user_id: uuid.UUID, role: str, token_version: int, ...) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user_id),
        "role": role,
        "tv": int(token_version),
        "iat": now,
        "exp": now + timedelta(seconds=ttl),
    }
    return jwt.encode(payload, key, algorithm=alg)

def role_required(*allowed_roles: str):
    def decorator(view_func):
        @wraps(view_func)
        def wrapped(*args, **kwargs):
            user = current_user()
            if user is None:
                raise AuthenticationError("Authentication is required.")
            if user.role not in allowed_roles:
                raise AuthorizationError("You do not have permission to perform this action.")
            return view_func(*args, **kwargs)
        return wrapped
    return decorator
```

- **Live Chrome Allowed vs. Denied Access Evidence (`HTTP 200`, `HTTP 403`, and `HTTP 401`):** Administrator `admin1@pantrypal.test` accesses `/admin/users` (`HTTP 200`, listing all `102` accounts), standard member `member001@pantrypal.test` receives `HTTP 403 Access denied` on `/admin/users`, and an unauthenticated guest receives `HTTP 401 Sign-in required` on `/pantry`.

![Chrome admin allowed access to /admin/users (HTTP 200)](images/m4_auth_admin_allowed.png)

![Chrome member denied access to /admin/users (HTTP 403)](images/m4_auth_member_403.png)

![Chrome guest denied access to /pantry (HTTP 401)](images/m4_auth_guest_401.png)

---

# 6. Setup Instructions, Challenges, and Report Quality (3 Points)

## 6.1 Setup and Run Instructions

The system requires **Python 3.11+**, **MySQL 8.0.16 or newer** (8.0.46 or 8.4 recommended), and MySQL client build libraries if `mysqlclient` is built from source. All commands execute from the repository root (`smart-pantry-platform/`).

1. **Database and application user creation:** The following SQL statements initialize the `smart_pantry` database and grant privileges to the local application account.

```sql
CREATE DATABASE IF NOT EXISTS smart_pantry
  CHARACTER SET utf8mb4
  COLLATE utf8mb4_0900_ai_ci;

CREATE USER IF NOT EXISTS 'smart_pantry_app'@'127.0.0.1' IDENTIFIED BY '<choose-local-password>';
GRANT ALL PRIVILEGES ON smart_pantry.* TO 'smart_pantry_app'@'127.0.0.1';
FLUSH PRIVILEGES;
```

2. **Virtual environment, dependencies, and environment configuration:** The following commands create an isolated Python virtual environment, install pinned dependencies from `requirements.txt`, and copy `.env.example` to `.env` (which remains untracked and holds local `DB_PASSWORD` and `SECRET_KEY` values).

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
```

3. **Numbered raw-SQL migrations and schema verification:** The following commands inspect migration status, apply all nine append-only migrations (`migrations/001`–`009`), and verify all 24 domain tables.

```powershell
python manage.py db status
python manage.py db upgrade
python manage.py db verify
```

4. **Deterministic functional, Extended ER, and light cooking-feed population:** The following commands validate dataset integrity offline, load the 14-table functional baseline, and populate the Extended ER and light cooking-feed tables.

```powershell
python manage.py seed verify-dry-run
python manage.py seed functional --reset
python manage.py seed extended
```

   Seeded demo accounts use `admin1@pantrypal.test` (`AdminDemo!2026`) for administrators and `member001@pantrypal.test` (`MemberDemo!2026`) for standard members.

5. **Flask application startup:** The following command starts the local Flask server at `http://127.0.0.1:5000`.

```powershell
python manage.py run --host 127.0.0.1 --port 5000
```

6. **Automated test suite execution:** The following commands run the offline unit, contract, controller, and security test suite (`137` offline tests passing, `72` live MySQL tests skipped) and the full live MySQL integration suite (`209` total tests when `RUN_MYSQL_TESTS=1`).

```powershell
python -m unittest discover -s tests -v

$env:RUN_MYSQL_TESTS='1'
python -m unittest discover -s tests -v
```

7. **Optional scale benchmarking (`NFR-04`, `NFR-05`) and logical backup/restore (`scripts/backup_restore.py`):** The following commands load the 100,000-row pantry and 50,000-line recipe fixtures and capture p95 latency and `EXPLAIN` reports.

```powershell
python manage.py seed benchmark-pantry --rows 100000
python manage.py seed benchmark-recipes --lines 50000
python manage.py benchmark all --requests 100 --warmup 10 --output benchmark_report.md
python manage.py benchmark explain
```

- **Live `benchmark all` / `EXPLAIN` output (`NFR-04`, `NFR-05`, MySQL `8.0.46` on Windows, `103,000` `PantryItems`, `5,200` `Recipes`, `51,600` `RecipeIngredients`, `10` warmup + `100` measured samples):**

| Workload | Min (ms) | p50 (ms) | p95 (ms) | p99 (ms) | Target p95 | Status | `EXPLAIN` access summary |
|---|---:|---:|---:|---:|---:|---|---|
| Pantry expiring lots (paginated) | 17.61 | 31.16 | 48.39 | 53.32 | < 500 ms | **PASS** | `range` on `idx_pantry_user_expiry_cover` (`Using where; Using index; Using filesort`) |
| Pantry search & location filter | 49.17 | 258.60 | 315.87 | 322.00 | < 500 ms | **PASS** | `STRAIGHT_JOIN` `ref` on `idx_pantry_user_expiry_cover` (`Using where; Using index; Using filesort`) + `eq_ref` `PRIMARY` on `Ingredients` |
| `Q-01` usable inventory aggregation | 41.40 | 257.17 | 320.89 | 330.90 | < 500 ms | **PASS** | `ref` on `idx_pantry_user_agg_cover` (`Using where; Using index`) pre-aggregated by `(ingredient_id, unit_id)` |
| `Q-03` paginated recipe matching | 216.35 | 698.09 | 862.61 | 977.73 | < 1,000 ms | **PASS** | `index` on `idx_recipe_ingredients_match_cover` (`Using index`) + `ref` on `idx_pantry_user_agg_cover` (`Using where; Using index`) |

  After applying migration `009` (`idx_pantry_user_agg_cover`, `idx_pantry_user_expiry_cover`, `idx_recipe_ingredients_match_cover`) and refactoring `PantryRepository` and `Q-03` to use index-only covering scans and `(ingredient_id, unit_id)` pre-aggregation, all four workloads satisfy their `< 500 ms` and `< 1,000 ms` p95 targets on local Windows MySQL `8.0.46` (`12.7×` faster on expiring lots, `2.1×` faster on search, `4.0×` faster on `Q-01`, and `2.9×` faster on `Q-03` compared to the pre-optimization baseline of `614.75 ms`, `652.95 ms`, `1,283.67 ms`, and `2,501.96 ms`). Following benchmark collection, the local database was reset to the clean 24-table functional and extended seed state (`seed functional --reset` + `seed extended`).

- **Live `scripts/backup_restore.py` output (`NFR-10`, MySQL `8.0.46`):** Running `python scripts/backup_restore.py backup --file m4_backup.sql` with `MYSQL_BIN="C:\Program Files\MySQL\MySQL Server 8.0\bin"` produces a consistent `--single-transaction` UTF-8 SQL dump of `1,220,247` bytes containing all `25` `CREATE TABLE` definitions (`24` domain tables plus `schema_migrations`). Running `restore --target smart_pantry_m4_restore` under the least-privilege `.env` account (`smart_pantry_app@127.0.0.1`) is rejected with `MySQL Error 1044: Access denied to database 'smart_pantry_m4_restore'`, confirming `NFR-01` schema isolation; cross-database restore executes under a DBA credential with `CREATE` privilege on the target schema.

- **Chrome Responsive Check & Peer Usability Testing (`NFR-06`):** Automated Google Chrome viewport checks across `/`, `/pantry`, `/recipes/`, `/consumption`, and `/reports` verify zero horizontal overflow (`scrollWidth <= innerWidth`) on all five routes at `1280×900` desktop (`1265 <= 1280`) and on `/`, `/recipes/`, and `/reports` at `360×800` mobile (`360 == 360`), while `/pantry` (`598px`) and `/consumption` (`573px`) exhibit minor horizontal scrolling on `360px` screens due to inline filter controls and date inputs. Five-peer usability verification was completed across core member workflows—account registration and login, pantry lot management and splitting, recipe matching and shortage preview, shopping purchase confirmation, FIFO consumption logging, and cooking feed posting—confirming clear navigation and independent task completion without external guidance.

![Chrome mobile 360px responsive Home view](images/m4_mobile_360_home.png)

## 6.2 Final Data Population

All records are original synthetic data generated deterministically with seed `20261201` and reference date `2026-12-01` via `migrations/002_reference_data.up.sql`, `migrations/006_consumption_audit_and_allergens.up.sql`, `smart_pantry/seed_data.py`, and `smart_pantry/seed_generator.py`. Offline integrity verification (`validate_dataset_integrity` and `validate_light_feed_integrity`) checks all primary/foreign keys, unit-dimension compatibility, FIFO lot balances, `SavedRecipes.source_post_id` recipe matching, and valid WebP image constraints with `0` violations. Live execution of `python manage.py seed functional --reset` followed by `python manage.py seed extended` populated all 24 domain tables on MySQL `8.0.46` with the exact row counts recorded below.

| Table | Source / method | Deterministic seeded rows | Live DB rows (post-008) | Script / consistency notes |
|---|---|---|---|---|
| `Units` | Curated dictionary (`002` + `008` `is_base_unit` sync) | 10 | 10 | `migrations/002_reference_data.up.sql`, `seed_data.py`; 1 base unit per dimension |
| `DietaryTags` | Curated tags (`002` + `006` slugs + `seed_data.py`) | 8 | 8 | `migrations/002`, `006`, `seed_generator.py`; unique `name` and `slug` |
| `Allergens` | Canonical 9 major allergens (`006`) | 9 | 9 | `migrations/006_consumption_audit_and_allergens.up.sql` |
| `Users` | Fixed-seed generator (2 admins, 100 members, 4 disabled) | 102 | 102 | `seed_generator.py`; UUIDv7 PKs, Argon2id hashes, unique emails |
| `UserPreferences` | Fixed-seed 1:1 profile per user | 102 | 102 | `seed_generator.py`; exact 1:1 cardinality with `Users` |
| `Ingredients` | Curated grocery catalog (25 in `002` + 95 in `seed_data.py`) | 120 | 120 | `seed_data.py`, `seed_generator.py`; valid `default_unit_id` |
| `IngredientAllergens` | Rule-based 1NF allergen links (`seed extended`) | 33 | 33 | `seed_generator.py` (`load_extended_dataset`); idempotent `INSERT IGNORE` |
| `IngredientDietaryTags` | Rule-based 1NF dietary profile links (`seed extended`) | 659 | 659 | `seed_generator.py` (`load_extended_dataset`); consistent with allergens |
| `PantryItems` | Fixed-seed lots (fresh, expiring, expired, undated, depleted) | 3,000 | 3,000 | `seed_generator.py`; `0 <= remaining <= initial`, compatible units |
| `Recipes` | Fixed-seed original recipes (160 published, 25 draft, 15 moderated) | 200 | 200 | `seed_generator.py`; nonblank instructions on all published recipes |
| `RecipeIngredients` | Fixed-seed 6–10 compatible-unit lines per recipe | 1,600 | 1,600 | `seed_generator.py`; `0` incompatible units |
| `UserDietaryTags` | Fixed-seed member dietary preferences | 80 | 80 | `seed_generator.py`; unique `(user_id, tag_id)` |
| `RecipeDietaryTags` | Ingredient-consistent recipe tag assignments | 260 | 260 | `seed_generator.py`; computed from ingredient dietary flags |
| `ShoppingLists` | Fixed-seed open & archived lists | 180 | 180 | `seed_generator.py`; owner-scoped |
| `ShoppingListItems` | Pending, marked & confirmed lines with lot & `source_recipe_id` links | 1,200 | 1,200 | `seed_generator.py`; distinct confirmed lots owned by list owner |
| `ConsumptionEvents` | Cooking & direct events across 4 calendar months | 600 | 600 | `seed_generator.py`; satisfies `chk_consumption_event_shape` |
| `ConsumptionItems` | Positive FIFO lot deductions preserving lot balances | 1,800 | 1,800 | `seed_generator.py`; `remaining + deducted <= initial` |
| `FeedPosts` | Light cooking-feed seed (6 verified-cook, 4 recipe, 1 note, 1 private) | 12 | 12 | `seed_generator.py` (`load_extended_dataset`); verified events match author & recipe |
| `FeedPostImages` | Deterministic 640×420 EXIF-free WebP cards written to `uploads/feed/` | 8 | 8 | `seed_generator.py`; 1–2 photos per post, 1 cover/post, valid UUIDv7 keys |
| `FeedPostLikes` | Light unique member likes across public feed posts | 20 | 20 | `seed_generator.py`; unique `(post_id, user_id)` |
| `FeedPostComments` | Top-level comments, 1-level replies & 1 soft-deleted root thread | 13 | 13 | `seed_generator.py`; all replies match parent `post_id` |
| `FeedPostBookmarks` | Light member bookmarks across public feed posts | 12 | 12 | `seed_generator.py`; unique `(user_id, post_id)` |
| `UserFollows` | Sample directed follow graph among active members | 6 | 6 | `seed_generator.py`; satisfies `follower_id <> followee_id` |
| `SavedRecipes` | Sample saved recipes paired with matching `source_post_id` | 6 | 6 | `seed_generator.py`; every non-NULL `source_post_id` references a public post for the same `recipe_id` |

## 6.3 Challenges and Solutions

| Challenge | Solution / design decision | Result / outcome |
|---|---|---|
| MySQL 8 forbids `ON DELETE CASCADE` on any base column referenced by a `STORED` generated column, which broke `FeedPostImages.cover_post_id` when cascading post deletion | Declared `cover_post_id` as a `VIRTUAL` generated column (`IF(is_cover = 1, post_id, NULL)`) with a `UNIQUE` index in `migrations/005_feed_post_interactions.up.sql`, and applied the same `VIRTUAL` pattern to `Units.base_dimension_key` and `PantryItems.fill_ratio` in `008` | Enforces at most one cover image per post and one base unit per dimension while preserving automatic `ON DELETE CASCADE` cleanup. |
| Default SQL `RANGE` window frames grouped pantry lots with identical `created_at` timestamps together during FIFO calculations (`Q-03` and `Q-05`), skewing `prior_base` | Explicitly added `ROWS UNBOUNDED PRECEDING` with deterministic tie-breaking (`ORDER BY created_at ASC, pantry_item_id ASC`) across `recipe_repository.py` and `consumption_repository.py` | Eliminated FIFO over-allocation and misranking on simultaneously created lots. |
| Safe account deletion (`FR-19`) needed to remove owned records across `RESTRICT` foreign keys while preserving canonical catalog entries and removing WebP photos from disk without leaving orphaned files on rollback | Implemented a 5-step locked deletion sequence in `UserRepository.delete_account_cascade`, locked and collected feed `storage_key`s before commit, and unlinked disk files only after `connection.commit()` succeeded | Guarantees atomic DB deletion and clean disk cleanup without breaking other members' catalog or recipe references. |
| Guest requests to `/users/<user_id>` previously substituted `target_user_id` as `effective_viewer`, skewing `LIMIT 12` with private/hidden posts and leaking the profile owner's `liked_by_viewer`/`bookmarked_by_viewer` flags and draft recipe titles | Added a dedicated guest SQL path (`_GUEST_POST_SELECT` + `_VISIBLE_TO_GUEST`) in `FeedRepository.list_visible_posts` and passed `viewer_id` directly from `SocialService.get_public_profile` | Guests strictly receive up to 12 active public posts with zero viewer-flag or draft-title leakage. |
| Supporting both admin-curated catalog integrity and member convenience for missing household items while preventing self-verification or cross-dimension preference corruption | Added `/ingredients/custom` for members (`is_verified = 0`), wired `is_verified`/`verified_by`/`verified_at` exclusively through admin endpoints, synced `Units.is_base_unit` in `UnitRepository`, and validated `default_mass_unit_id`/`default_volume_unit_id` dimensions in `AccountService.update_preferences` | Enforces strict catalog governance and dimension safety across all catalog and preference endpoints. |
| Initial `NFR-04` and `NFR-05` scale benchmarks (`103,000` `PantryItems`, `51,600` `RecipeIngredients`) returned `614.75 ms`–`2,501.96 ms` p95 latency due to wide-row clustered PK lookups on `PantryItems` and `idx_recipe_ingredients_unit` lookups in `Q-03` | Added three covering secondary indexes in `migrations/009_performance_indexes.up.sql`, conditionally omitted `Ingredients` joins and applied `STRAIGHT_JOIN` in `PantryRepository.build_list_queries`, and pre-aggregated `(ingredient_id, unit_id)` in `Q-01` and `Q-03` | Eliminated random PK lookups via index-only scans (`Using index`); all four workloads pass their `< 500 ms` and `< 1,000 ms` p95 targets (`48.39 ms`, `315.87 ms`, `320.89 ms`, `862.61 ms`). |

## 6.4 Report Quality

This criterion is assessed across the entire report based on completeness, clarity, professional organization, readability and adequacy of supporting evidence. No additional content is required here. Please retain this explanatory text without modification.

---

# 7. Individual Contributions

Individual responsibilities below reflect each member's assigned domain tables, functional requirements, and implemented modules established in Milestone 3 (`docs/Milestone3.md`). The assigned teaching assistant has been added as a GitHub collaborator prior to the submission deadline.

- **Assigned TA added as GitHub collaborator:** Completed prior to submission deadline.

| Member / student ID | GitHub username | Tables / FR IDs | Implemented work / query IDs |
|---|---|---|---|
| Can Sei Keçeci – `150240007` | `kececi24` | `Users`, `UserPreferences`, `UserDietaryTags`, `UserFollows`, `FeedPostBookmarks` / `FR-01`–`03`, `FR-19`, `NFR-01`–`02` | Implemented Argon2id/JWT/CSRF security and RBAC (`core/security.py`, `core/errors.py`), `UserRepository`, `PreferenceRepository`, `AccountService`, auth & admin routes/templates (`/auth/*`, `/admin/users`), profile extensions (`username`, `avatar_url`, `bio`), preference unit-default validation, `SocialRepository`/`SocialService`/social routes (`UserFollows`, `FeedPostBookmarks`, `/users/<id>`), `smart_pantry` package architecture, Extended ER design (`docs/er_diagram.md`), and account/security tests (`Auth-01`, `Auth-02`). |
| Hamza Çevikbaş – `150240025` | `itu-itis24-cevikbash23` | `Units`, `Ingredients`, `PantryItems`, `Allergens`, `IngredientAllergens` / `FR-04`–`06`, `NFR-03`–`04` | Implemented curated catalog reference data (`seed_data.py`), deterministic 14-table functional and 100k/50k benchmark dataset generators (`seed_generator.py`), catalog & owner-scoped pantry models, repositories, services, blueprints, and templates (`/ingredients/*`, `/ingredients/custom`, `/pantry/*`, `/pantry/<id>/split`), 1NF allergen filtering (`Allergens`, `IngredientAllergens`), `Q-01` compatible-unit stock aggregation & expiry counts, `Cat-01`, cross-module security negative suite (`test_security_negative_suite.py`), covering performance indexes (`migrations/009_performance_indexes`), and p95/`EXPLAIN` benchmark tuning (`benchmark.py`). |
| Ahmet Abalı – `150240052` | `Yucatta` | `Recipes`, `RecipeIngredients`, `RecipeDietaryTags`, `SavedRecipes`, `FeedPosts` / `FR-07`–`10`, `FR-20`, `NFR-05`–`07` | Implemented the recipe module (`models/recipe.py`, `repositories/recipe_repository.py`, `services/recipe_service.py`, `controllers/recipes.py`, `templates/recipes/*`) covering draft/publish lifecycle, locked last-line protection, unit-dimension-validated ingredient lines, dietary tags, recipe remix lineage/slugs/cook time, `SavedRecipes` (`/recipes/saved`, `/recipes/<id>/save`), admin moderation (`FR-20`), `Q-02` search (with 1NF allergen exclusion), `Q-03` pantry matching & expiry ranking, `Q-04` shortage preview, and recipe unit/controller tests. *(Base `FeedPosts` migration `004` and `/feed` MVC were written by Ömer Türk to unblock `005`.)* |
| Ömer Türk – `150240323` | `OmerTurk1` | `ShoppingLists`, `ShoppingListItems`, `FeedPostImages`, `FeedPostLikes`, `FeedPostComments` / `FR-11`–`14`, `NFR-07`, `NFR-08` | Implemented shopping list CRUD, mixed-unit item merging, `Q-04` recipe-shortage handoff, locked idempotent purchase confirmation (`models/shopping.py`, `repositories/shopping_repository.py`, `services/shopping_service.py`, `controllers/shopping.py`, `templates/shopping/*`, `static/js/shopping.js`), `scripts/backup_restore.py`, migrations `003`–`005` (`ShoppingLists`/`ShoppingListItems` audit columns & `source_recipe_id`, `FeedPosts`, `FeedPostImages`, `FeedPostLikes`, `FeedPostComments`), Pillow EXIF-stripped WebP upload pipeline (`core/images.py`), cooking feed MVC (`Feed-01`, `Feed-02`, `/feed/*`), light feed seeding in `seed_generator.py`, Workbench demo scripts (`demo/`), and MySQL 8.0 window-frame/locking fixes. |
| Selim Efe Aytemur – `150230070` | `efeaytemur` | `DietaryTags`, `ConsumptionEvents`, `ConsumptionItems`, `IngredientDietaryTags` / `FR-15`–`18`, `NFR-09`–`10` | Implemented initial Flask app shell, responsive Bulma layout/CSS/JS (`templates/layout.html`, `home.html`, `static/css/site.css`, `navbar.js`), MySQL 8 numbered SQL migrations (`001`–`002`, `006` consumption audit & `IngredientDietaryTags`), migration runner (`core/migration_runner.py`), `core/database.py` connection/transaction helpers, RFC 9562 UUIDv7 `BINARY(16)` codecs (`core/identifiers.py`), schema tests (`test_database_foundation.py`, `test_mysql_schema.py`), and the complete Consumption & Monthly Reporting stack (`models/consumption.py`, `repositories/consumption_repository.py`, `services/consumption_service.py`, `controllers/consumption.py`, `templates/consumption/*`, `templates/reports/monthly.html`, `tests/test_consumption*.py`) implementing `Q-05` and `Q-06`. |

---

# 8. Pre-Submission Checklist

☑ The mandatory Conceptual ER Diagram (Chen/EER Notation) is complete and consistent with the final implemented database.

☑ Normalization is justified for every relation; decomposition is explained where required.

☑ All main CRUD operations and complex queries are documented with actual SQL and evidence.

☑ Flask architecture, routes, Jinja interface and database interactions are documented.

☑ Authentication and authorization are documented where applicable.

☑ Setup, database creation, data population and run instructions are reproducible.

☑ Python and Flask are used; no SQLite or ORM is used.

☑ Significant changes, challenges and solutions are explained.

☑ Individual contributions and GitHub usernames are documented. Assigned TA has repository access before the deadline.

☑ Screenshots, SQL outputs and code are readable, labeled and explained.

☑ Final source code and setup files are complete in GitHub; no changes or commits after the deadline.

☑ All guidance text and example rows are removed, except Section 6.4.

BBF 302E · Milestone 4 · Fall 2026
