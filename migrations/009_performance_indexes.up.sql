-- Migration 009: Covering secondary indexes for NFR-04 / NFR-05 scale benchmarks.
-- Keeps all 24 domain tables unchanged while enabling index-only scans on
-- PantryItems (Q-01 aggregation, expiring pagination, search/location) and
-- RecipeIngredients (Q-03 paginated recipe matching).

ALTER TABLE PantryItems
    ADD INDEX idx_pantry_user_agg_cover (
        user_id,
        ingredient_id,
        unit_id,
        expiration_date,
        remaining_quantity
    ),
    ADD INDEX idx_pantry_user_expiry_cover (
        user_id,
        expiration_date,
        remaining_quantity,
        created_at,
        ingredient_id,
        storage_location
    );

ALTER TABLE RecipeIngredients
    ADD INDEX idx_recipe_ingredients_match_cover (
        recipe_id,
        unit_id,
        ingredient_id,
        required_quantity
    );
