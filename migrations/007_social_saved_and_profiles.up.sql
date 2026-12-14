-- Milestone 3+ / 007: member profiles, unit defaults, social graph, saved
-- recipes, and feed bookmarks (docs/er_diagram.md).

ALTER TABLE Users
    ADD COLUMN username VARCHAR(40) NULL AFTER user_id,
    ADD COLUMN avatar_url VARCHAR(255) NULL AFTER password_hash,
    ADD COLUMN bio VARCHAR(300) NULL AFTER avatar_url,
    ADD CONSTRAINT uq_users_username UNIQUE (username),
    ADD CONSTRAINT chk_users_username_len CHECK (
        username IS NULL OR CHAR_LENGTH(TRIM(username)) >= 2
    );

ALTER TABLE UserPreferences
    ADD COLUMN default_mass_unit_id INT UNSIGNED NULL AFTER preferred_sort_order,
    ADD COLUMN default_volume_unit_id INT UNSIGNED NULL AFTER default_mass_unit_id,
    ADD INDEX idx_user_prefs_mass_unit (default_mass_unit_id),
    ADD INDEX idx_user_prefs_volume_unit (default_volume_unit_id),
    ADD CONSTRAINT fk_user_prefs_mass_unit FOREIGN KEY (default_mass_unit_id)
        REFERENCES Units (unit_id) ON UPDATE RESTRICT ON DELETE SET NULL,
    ADD CONSTRAINT fk_user_prefs_volume_unit FOREIGN KEY (default_volume_unit_id)
        REFERENCES Units (unit_id) ON UPDATE RESTRICT ON DELETE SET NULL;

CREATE TABLE UserFollows (
    follower_id BINARY(16) NOT NULL,
    followee_id BINARY(16) NOT NULL,
    created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    PRIMARY KEY (follower_id, followee_id),
    INDEX idx_user_follows_followee (followee_id, created_at),
    CONSTRAINT chk_user_follows_no_self CHECK (follower_id <> followee_id),
    CONSTRAINT fk_user_follows_follower FOREIGN KEY (follower_id)
        REFERENCES Users (user_id) ON UPDATE RESTRICT ON DELETE CASCADE,
    CONSTRAINT fk_user_follows_followee FOREIGN KEY (followee_id)
        REFERENCES Users (user_id) ON UPDATE RESTRICT ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE SavedRecipes (
    user_id BINARY(16) NOT NULL,
    recipe_id INT UNSIGNED NOT NULL,
    source_post_id INT UNSIGNED NULL,
    created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    PRIMARY KEY (user_id, recipe_id),
    INDEX idx_saved_recipes_recipe (recipe_id),
    INDEX idx_saved_recipes_source_post (source_post_id),
    CONSTRAINT fk_saved_recipes_user FOREIGN KEY (user_id)
        REFERENCES Users (user_id) ON UPDATE RESTRICT ON DELETE CASCADE,
    CONSTRAINT fk_saved_recipes_recipe FOREIGN KEY (recipe_id)
        REFERENCES Recipes (recipe_id) ON UPDATE RESTRICT ON DELETE CASCADE,
    CONSTRAINT fk_saved_recipes_source_post FOREIGN KEY (source_post_id)
        REFERENCES FeedPosts (post_id) ON UPDATE RESTRICT ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE FeedPostBookmarks (
    user_id BINARY(16) NOT NULL,
    post_id INT UNSIGNED NOT NULL,
    created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    PRIMARY KEY (user_id, post_id),
    INDEX idx_feed_bookmarks_post (post_id),
    CONSTRAINT fk_feed_bookmarks_user FOREIGN KEY (user_id)
        REFERENCES Users (user_id) ON UPDATE RESTRICT ON DELETE CASCADE,
    CONSTRAINT fk_feed_bookmarks_post FOREIGN KEY (post_id)
        REFERENCES FeedPosts (post_id) ON UPDATE RESTRICT ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
