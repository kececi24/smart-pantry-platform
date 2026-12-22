-- Rollback for migration 009: drop covering performance indexes.

ALTER TABLE RecipeIngredients
    DROP INDEX idx_recipe_ingredients_match_cover;

ALTER TABLE PantryItems
    DROP INDEX idx_pantry_user_expiry_cover,
    DROP INDEX idx_pantry_user_agg_cover;
