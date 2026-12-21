# Extended ER Diagram & Relational Design Notes

> **Status:** Implemented across migrations `001`–`008` covering all 24 domain tables (the 14 baseline Milestone 2 tables plus the 10 Extended ER / Cooking Feed tables: `FeedPosts`, `FeedPostImages`, `FeedPostLikes`, `FeedPostComments`, `Allergens`, `IngredientAllergens`, `IngredientDietaryTags`, `UserFollows`, `SavedRecipes`, and `FeedPostBookmarks`).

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

## Key Design Decisions & Constraints

1. **Identifier Alignment (`BINARY(16)` UUIDv7)**
   - `Users.user_id` and all foreign keys referencing `Users(user_id)` use `BINARY(16)` UUIDv7 to match `migrations/001_initial_schema.up.sql` and `docs/Database_Implementation.md`.
2. **1NF Allergen & Dietary Normalization**
   - Multi-valued MySQL `SET` columns on `Ingredients` are replaced with `Allergens`, `IngredientAllergens(ingredient_id, allergen_id, relation_type)`, and `IngredientDietaryTags(ingredient_id, tag_id)` so dietary and allergen filtering use indexed joins without violating First Normal Form.
3. **Image Storage Contract (`FeedPostImages`, `Recipes.cover_image_url`, `Users.avatar_url`, `Ingredients.image_url`)**
   - Binary image payloads are stored outside InnoDB (local `uploads/` directory in development; S3/MinIO/R2 object storage in deployment).
   - `FeedPostImages` stores the relative `storage_key` (generated UUIDv7 filename after server-side Pillow validation, EXIF stripping, and WebP/JPEG re-encoding) plus `mime_type`, `file_size_bytes`, `width`, and `height`.
   - `cover_post_id` is a `VIRTUAL` generated column (`IF(is_cover = 1, post_id, NULL)`) with a `UNIQUE` constraint so at most one image per post can be marked as cover while permitting `ON DELETE CASCADE` from `FeedPosts` (MySQL forbids `ON DELETE CASCADE` on the base column of a `STORED` generated column).
   - `FeedPosts ||--o{ FeedPostImages` supports both photo-attached posts and text-only cook updates.
4. **Live Pantry-Match & Verified-Cook Feed Integration**
   - Each `FeedPost` links to `Recipes` (allowing feed queries to join the viewer's `PantryItems` and display live "Cookable with your pantry" / shortage counts directly on feed cards) and optionally links `1:1` to `ConsumptionEvents` (marking the post as a **Verified Cook**).
   - `SavedRecipes` (with optional `source_post_id`) and `FeedPostBookmarks` let members bookmark posts and queue linked recipes directly into meal planning and shopping-shortage generation.
5. **Account & Recipe Deletion Safety (`FR-19`) and Integrity Checks**
   - `FeedPosts.recipe_id`, `SavedRecipes.source_post_id`, `PantryItems.source_recipe_id`, `ShoppingListItems.source_recipe_id`, `Recipes.parent_recipe_id`, and `ConsumptionEvents.recipe_id` are nullable with `ON DELETE SET NULL` so deleting a recipe or author account (`FR-19`) does not fail when other members reference it.
   - `UserFollows` enforces `CHECK (follower_id <> followee_id)`.
   - `FeedPosts` enforces `CHECK (rating IS NULL OR rating BETWEEN 1 AND 5)` and `CHECK (actual_prep_minutes IS NULL OR actual_prep_minutes > 0)`; service rules verify that any linked `consumption_event_id` belongs to `author_id` and matches `recipe_id`.
