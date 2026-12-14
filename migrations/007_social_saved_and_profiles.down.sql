-- Rollback for 007_social_saved_and_profiles.

DROP TABLE IF EXISTS FeedPostBookmarks;
DROP TABLE IF EXISTS SavedRecipes;
DROP TABLE IF EXISTS UserFollows;

ALTER TABLE UserPreferences
    DROP FOREIGN KEY fk_user_prefs_volume_unit,
    DROP FOREIGN KEY fk_user_prefs_mass_unit,
    DROP INDEX idx_user_prefs_volume_unit,
    DROP INDEX idx_user_prefs_mass_unit,
    DROP COLUMN default_volume_unit_id,
    DROP COLUMN default_mass_unit_id;

ALTER TABLE Users
    DROP CHECK chk_users_username_len,
    DROP INDEX uq_users_username,
    DROP COLUMN bio,
    DROP COLUMN avatar_url,
    DROP COLUMN username;
