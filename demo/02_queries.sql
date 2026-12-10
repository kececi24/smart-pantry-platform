-- DEMO 2/2: all 16 queries. Run 01_synthetic_data.sql first.
-- Run the WHOLE file. ROLLBACK at the end undoes every change,
-- so you can run it again and again.
-- Where the code has %s, real values are written here.

USE shopping_demo;
SET SQL_SAFE_UPDATES = 0;   -- turns off Workbench safe updates, for this connection only
SET @me = UUID_TO_BIN('01900000-0000-7000-8000-000000000001');    -- Deniz
SET @other = UUID_TO_BIN('01900000-0000-7000-8000-000000000002'); -- Ekin

START TRANSACTION;

-- ---------- LISTS (FR-11) ----------

-- 1) lists_for_user: my open lists with their counts
-- Expected: 3 Empty list (0, NULL, 0) | 2 Weekend (2, 0, 0) | 1 Weekly shop (4, 2, 1)
SELECT '1 lists_for_user' AS query_name;
SELECT l.list_id, l.title, l.status, l.created_at,
       COUNT(i.ingredient_id) AS item_count,
       SUM(i.is_purchased) AS purchased_count,
       COUNT(i.purchased_pantry_item_id) AS confirmed_count
FROM ShoppingLists l
LEFT JOIN ShoppingListItems i ON i.list_id = l.list_id
WHERE l.user_id = @me AND l.status = 'open'
GROUP BY l.list_id, l.title, l.status, l.created_at
ORDER BY l.created_at DESC, l.list_id DESC;

-- 2) get_list: one list, locked
-- Expected: Weekly shop, open
SELECT '2 get_list' AS query_name;
SELECT list_id, title, status, created_at
FROM ShoppingLists
WHERE list_id = 1 AND user_id = @me
FOR UPDATE;

-- Another user's list (5 belongs to Ekin). Expected: no rows
SELECT '2b get_list, another user''s list' AS query_name;
SELECT list_id, title, status, created_at
FROM ShoppingLists
WHERE list_id = 5 AND user_id = @me;

-- 3) insert_list: new list
-- Expected: New demo list, open
SELECT '3 insert_list' AS query_name;
INSERT INTO ShoppingLists (user_id, title) VALUES (@me, 'New demo list');
SET @new_list = LAST_INSERT_ID();
SELECT title, status FROM ShoppingLists WHERE list_id = @new_list;

-- 4) update_list: change title and status
-- Expected: Renamed list, archived
SELECT '4 update_list' AS query_name;
UPDATE ShoppingLists SET title = 'Renamed list', status = 'archived'
WHERE list_id = @new_list AND user_id = @me;
SELECT title, status FROM ShoppingLists WHERE list_id = @new_list;

-- 5) delete_list: delete a list. Its items go too, the pantry lot stays.
-- Expected: lists_left 0, items_left 0, pantry_left 1
SELECT '5 delete_list' AS query_name;
DELETE FROM ShoppingLists WHERE list_id = 4 AND user_id = @me;
SELECT (SELECT COUNT(*) FROM ShoppingLists WHERE list_id = 4) AS lists_left,
       (SELECT COUNT(*) FROM ShoppingListItems WHERE list_id = 4) AS items_left,
       (SELECT COUNT(*) FROM PantryItems WHERE pantry_item_id = 12) AS pantry_left;

-- ---------- ITEMS (FR-12) ----------

-- 6) items_for_list: the items of a list
-- Expected: Rice 1 kg | Flour 1 kg (in pantry, lot 11) | Milk 500 ml (bought) | Tomato 400 g
SELECT '6 items_for_list' AS query_name;
SELECT i.list_id, i.ingredient_id, g.name AS ingredient_name,
       i.unit_id, u.symbol AS unit_symbol, u.base_multiplier,
       i.quantity, i.is_purchased, i.purchased_pantry_item_id
FROM ShoppingListItems i
JOIN ShoppingLists l ON l.list_id = i.list_id
JOIN Ingredients g ON g.ingredient_id = i.ingredient_id
JOIN Units u ON u.unit_id = i.unit_id
WHERE i.list_id = 1 AND l.user_id = @me
ORDER BY i.ingredient_id;

-- 7) lock_item: one item, locked
-- Expected: Tomato 400 g
SELECT '7 lock_item' AS query_name;
SELECT i.list_id, i.ingredient_id, g.name AS ingredient_name,
       i.unit_id, u.symbol AS unit_symbol, u.base_multiplier,
       i.quantity, i.is_purchased, i.purchased_pantry_item_id
FROM ShoppingListItems i
JOIN ShoppingLists l ON l.list_id = i.list_id
JOIN Ingredients g ON g.ingredient_id = i.ingredient_id
JOIN Units u ON u.unit_id = i.unit_id
WHERE i.list_id = 1 AND i.ingredient_id = 14 AND l.user_id = @me
FOR UPDATE OF i;

-- 8) insert_item: add 250 g potato to the list
-- Expected: 250 (unit 1 = g)
SELECT '8 insert_item' AS query_name;
INSERT INTO ShoppingListItems
    (list_id, ingredient_id, unit_id, quantity)
VALUES (1, 17, 1, 250);
SELECT quantity, unit_id, is_purchased FROM ShoppingListItems
WHERE list_id = 1 AND ingredient_id = 17;

-- 9) update_item: change the potato to 2 kg
-- Expected: 2 (unit 2 = kg)
SELECT '9 update_item' AS query_name;
UPDATE ShoppingListItems i
JOIN ShoppingLists l ON l.list_id = i.list_id
SET i.unit_id = 2, i.quantity = 2
WHERE i.list_id = 1 AND i.ingredient_id = 17 AND l.user_id = @me;
SELECT quantity, unit_id, is_purchased FROM ShoppingListItems
WHERE list_id = 1 AND ingredient_id = 17;

-- Try to change another user's item. Expected: changed_rows 0
SELECT '9b update_item, another user''s list' AS query_name;
UPDATE ShoppingListItems i
JOIN ShoppingLists l ON l.list_id = i.list_id
SET i.unit_id = 9, i.quantity = 99
WHERE i.list_id = 5 AND i.ingredient_id = 9 AND l.user_id = @me;
SELECT ROW_COUNT() AS changed_rows;

-- 10) set_purchased: mark the potato as bought
-- Expected: is_purchased 1
SELECT '10 set_purchased' AS query_name;
UPDATE ShoppingListItems i
JOIN ShoppingLists l ON l.list_id = i.list_id
SET i.is_purchased = 1
WHERE i.list_id = 1 AND i.ingredient_id = 17 AND l.user_id = @me;
SELECT quantity, unit_id, is_purchased FROM ShoppingListItems
WHERE list_id = 1 AND ingredient_id = 17;

-- 11) delete_item: remove the potato from the list
-- Expected: items_left 0
SELECT '11 delete_item' AS query_name;
DELETE i
FROM ShoppingListItems i
JOIN ShoppingLists l ON l.list_id = i.list_id
WHERE i.list_id = 1 AND i.ingredient_id = 17 AND l.user_id = @me;
SELECT COUNT(*) AS items_left FROM ShoppingListItems
WHERE list_id = 1 AND ingredient_id = 17;

-- ---------- PURCHASE CONFIRMATION (FR-14) ----------

-- 12) link_lot: link the item to its pantry lot
-- First the milk is added to the pantry. This INSERT belongs to the pantry module.
INSERT INTO PantryItems (user_id, ingredient_id, unit_id, initial_quantity,
                         remaining_quantity, storage_location, expiration_date)
VALUES (@me, 7, 4, 500, 500, 'Fridge', CURDATE() + INTERVAL 5 DAY);
SET @lot = LAST_INSERT_ID();

-- Expected: changed_rows 1
SELECT '12 link_lot, first confirmation' AS query_name;
UPDATE ShoppingListItems i
JOIN ShoppingLists l ON l.list_id = i.list_id
SET i.is_purchased = 1, i.purchased_pantry_item_id = @lot
WHERE i.list_id = 1 AND i.ingredient_id = 7 AND l.user_id = @me
  AND i.purchased_pantry_item_id IS NULL;
SELECT ROW_COUNT() AS changed_rows;

-- The same confirmation again. Expected: changed_rows 0 (no duplicate)
SELECT '12b link_lot, second confirmation' AS query_name;
UPDATE ShoppingListItems i
JOIN ShoppingLists l ON l.list_id = i.list_id
SET i.is_purchased = 1, i.purchased_pantry_item_id = @lot
WHERE i.list_id = 1 AND i.ingredient_id = 7 AND l.user_id = @me
  AND i.purchased_pantry_item_id IS NULL;
SELECT ROW_COUNT() AS changed_rows;

-- ---------- RECIPE SHORTAGES (FR-13, Q-04) ----------

-- 13) get_visible_recipe: a recipe I can see and its ingredient count
-- Expected: Lentil Soup, 5
SELECT '13 get_visible_recipe' AS query_name;
SELECT r.recipe_id, r.title, COUNT(ri.ingredient_id) AS line_count
FROM Recipes r
LEFT JOIN RecipeIngredients ri ON ri.recipe_id = r.recipe_id
WHERE r.recipe_id = 1
  AND (r.status = 'published' OR r.author_id = @me)
GROUP BY r.recipe_id, r.title;

-- Ekin's draft. Expected: no rows
SELECT '13b get_visible_recipe, another user''s draft' AS query_name;
SELECT r.recipe_id, r.title, COUNT(ri.ingredient_id) AS line_count
FROM Recipes r
LEFT JOIN RecipeIngredients ri ON ri.recipe_id = r.recipe_id
WHERE r.recipe_id = 5
  AND (r.status = 'published' OR r.author_id = @me)
GROUP BY r.recipe_id, r.title;

-- 14) has_incompatible_line: does the recipe use a unit that does not fit?
-- Recipe 6 gives milk in grams. Expected: 1
SELECT '14 has_incompatible_line' AS query_name;
SELECT 1
FROM RecipeIngredients ri
JOIN Ingredients g ON g.ingredient_id = ri.ingredient_id
JOIN Units u ON u.unit_id = ri.unit_id
JOIN Units d ON d.unit_id = g.default_unit_id
WHERE ri.recipe_id = 6 AND u.measurement_type <> d.measurement_type
LIMIT 1;

-- 15) recipe_needs (Q-04): lentil soup for 8 servings
-- Expected (required / available / missing):
--   Salt 20/0/20 | Olive Oil 60/20/40 | Red Lentils 800/250/550
--   Onion 300/100/200 | Water 2000/2000/0
SELECT '15 recipe_needs' AS query_name;
WITH needed AS (
    SELECT ri.ingredient_id,
           ROUND(ri.required_quantity * 8 / r.base_servings, 6)
               * u.base_multiplier AS base_quantity
    FROM Recipes r
    JOIN RecipeIngredients ri ON ri.recipe_id = r.recipe_id
    JOIN Units u ON u.unit_id = ri.unit_id
    WHERE r.recipe_id = 1
      AND (r.status = 'published' OR r.author_id = @me)
),
stock AS (
    SELECT p.ingredient_id,
           SUM(p.remaining_quantity * u.base_multiplier) AS base_quantity
    FROM PantryItems p
    JOIN Units u ON u.unit_id = p.unit_id
    JOIN Ingredients g ON g.ingredient_id = p.ingredient_id
    JOIN Units d ON d.unit_id = g.default_unit_id
    WHERE p.user_id = @me
      AND p.remaining_quantity > 0
      AND (p.expiration_date IS NULL OR p.expiration_date >= CURDATE())
      AND u.measurement_type = d.measurement_type
    GROUP BY p.ingredient_id
)
SELECT n.ingredient_id, g.name AS ingredient_name,
       d.unit_id, d.symbol AS unit_symbol, d.base_multiplier,
       n.base_quantity AS required_base,
       COALESCE(s.base_quantity, 0) AS available_base,
       GREATEST(n.base_quantity - COALESCE(s.base_quantity, 0), 0)
           AS missing_base
FROM needed n
JOIN Ingredients g ON g.ingredient_id = n.ingredient_id
JOIN Units d ON d.unit_id = g.default_unit_id
LEFT JOIN stock s ON s.ingredient_id = n.ingredient_id
ORDER BY n.ingredient_id;

-- 16) visible_recipes (NFR-07): recipes that match all my dietary tags
-- Deniz is vegan. Expected: Apple Salad, Lentil Soup, Tomato Pasta
SELECT '16 visible_recipes, Deniz' AS query_name;
SELECT r.recipe_id, r.title
FROM Recipes r
WHERE (r.status = 'published' OR r.author_id = @me)
  AND NOT EXISTS (
      SELECT 1 FROM UserDietaryTags ut
      WHERE ut.user_id = @me
        AND NOT EXISTS (
            SELECT 1 FROM RecipeDietaryTags rt
            WHERE rt.recipe_id = r.recipe_id AND rt.tag_id = ut.tag_id
        )
  )
ORDER BY r.title, r.recipe_id;

-- Ekin has no tags. Expected: 6 recipes
SELECT '16b visible_recipes, Ekin' AS query_name;
SELECT r.recipe_id, r.title
FROM Recipes r
WHERE (r.status = 'published' OR r.author_id = @other)
  AND NOT EXISTS (
      SELECT 1 FROM UserDietaryTags ut
      WHERE ut.user_id = @other
        AND NOT EXISTS (
            SELECT 1 FROM RecipeDietaryTags rt
            WHERE rt.recipe_id = r.recipe_id AND rt.tag_id = ut.tag_id
        )
  )
ORDER BY r.title, r.recipe_id;

ROLLBACK;  -- undo every change
