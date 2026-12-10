-- Milestone 3 / 004: main-menu cooking feed posts (docs/er_diagram.md).
-- Table owner: Ahmet Abalı. Written by Ömer Türk so that the feed interaction
-- tables in 005 (FeedPostImages, FeedPostLikes, FeedPostComments) can reference it.
--
-- FR-19: a member's posts disappear with the account (ON DELETE CASCADE), while
-- recipe and consumption links fall back to NULL when those rows are removed.

CREATE TABLE FeedPosts (
    post_id INT UNSIGNED NOT NULL AUTO_INCREMENT,
    author_id BINARY(16) NOT NULL,
    recipe_id INT UNSIGNED NULL,
    consumption_event_id INT UNSIGNED NULL,
    caption TEXT NULL,
    rating TINYINT UNSIGNED NULL,
    actual_prep_minutes SMALLINT UNSIGNED NULL,
    visibility ENUM('public', 'private') NOT NULL DEFAULT 'public',
    status ENUM('active', 'hidden') NOT NULL DEFAULT 'active',
    moderated_by BINARY(16) NULL,
    moderation_reason VARCHAR(255) NULL,
    created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    updated_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
    PRIMARY KEY (post_id),
    INDEX idx_feed_posts_status_created (status, visibility, created_at),
    INDEX idx_feed_posts_author_created (author_id, created_at),
    INDEX idx_feed_posts_recipe (recipe_id),
    INDEX idx_feed_posts_moderated_by (moderated_by),
    CONSTRAINT uq_feed_posts_consumption_event UNIQUE (consumption_event_id),
    CONSTRAINT chk_feed_posts_rating CHECK (rating IS NULL OR rating BETWEEN 1 AND 5),
    CONSTRAINT chk_feed_posts_prep_minutes CHECK (
        actual_prep_minutes IS NULL OR actual_prep_minutes > 0
    ),
    CONSTRAINT fk_feed_posts_author FOREIGN KEY (author_id)
        REFERENCES Users (user_id) ON UPDATE RESTRICT ON DELETE CASCADE,
    CONSTRAINT fk_feed_posts_recipe FOREIGN KEY (recipe_id)
        REFERENCES Recipes (recipe_id) ON UPDATE RESTRICT ON DELETE SET NULL,
    CONSTRAINT fk_feed_posts_consumption_event FOREIGN KEY (consumption_event_id)
        REFERENCES ConsumptionEvents (event_id) ON UPDATE RESTRICT ON DELETE SET NULL,
    CONSTRAINT fk_feed_posts_moderated_by FOREIGN KEY (moderated_by)
        REFERENCES Users (user_id) ON UPDATE RESTRICT ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
