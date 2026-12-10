-- Revert 003: remove shopping audit columns and recipe lineage.

ALTER TABLE ShoppingListItems
    DROP FOREIGN KEY fk_shopping_items_source_recipe;

ALTER TABLE ShoppingListItems
    DROP INDEX idx_shopping_items_source_recipe,
    DROP COLUMN updated_at,
    DROP COLUMN created_at,
    DROP COLUMN source_recipe_id;

ALTER TABLE ShoppingLists
    DROP COLUMN updated_at;
