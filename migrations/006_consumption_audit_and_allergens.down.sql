-- Rollback for 006_consumption_audit_and_allergens.

DROP TABLE IF EXISTS IngredientDietaryTags;
DROP TABLE IF EXISTS IngredientAllergens;
DROP TABLE IF EXISTS Allergens;

ALTER TABLE DietaryTags
    DROP INDEX uq_dietary_tags_slug,
    DROP FOREIGN KEY fk_dietary_tags_creator,
    DROP INDEX idx_dietary_tags_creator,
    DROP COLUMN created_at,
    DROP COLUMN created_by,
    DROP COLUMN slug;

ALTER TABLE ConsumptionEvents
    DROP FOREIGN KEY fk_consumption_events_corrected_by,
    DROP INDEX idx_consumption_corrected_by,
    DROP COLUMN corrected_by,
    DROP COLUMN corrected_at;
