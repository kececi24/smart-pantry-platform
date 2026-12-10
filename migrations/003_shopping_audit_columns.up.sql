-- Milestone 3 / 003: shopping audit columns deferred from 001 and recipe lineage
-- for shortage lines (docs/er_diagram.md, docs/Milestone3.md section 2.4).
-- Owner: Ömer Türk (ShoppingLists, ShoppingListItems).

ALTER TABLE ShoppingLists
    ADD COLUMN updated_at DATETIME(6) NOT NULL
        DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6)
        AFTER created_at;

-- Existing lists have not been edited since creation as far as we know.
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

-- Lines that existed before this migration inherit their list's creation time.
UPDATE ShoppingListItems i
JOIN ShoppingLists l ON l.list_id = i.list_id
SET i.created_at = l.created_at,
    i.updated_at = l.created_at;
