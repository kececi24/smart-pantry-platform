-- Milestone 3 / 005: feed post images, likes and comments (docs/er_diagram.md).
-- Owner: Ömer Türk (FeedPostImages, FeedPostLikes, FeedPostComments).
--
-- Image bytes live outside InnoDB (uploads/feed/); rows keep only the generated
-- storage key and validated metadata. All three tables cascade from FeedPosts and
-- Users so that deleting a post or an account (FR-19) needs no extra statements.

CREATE TABLE FeedPostImages (
    image_id INT UNSIGNED NOT NULL AUTO_INCREMENT,
    post_id INT UNSIGNED NOT NULL,
    storage_key VARCHAR(64) NOT NULL,
    mime_type VARCHAR(20) NOT NULL,
    file_size_bytes INT UNSIGNED NOT NULL,
    width SMALLINT UNSIGNED NOT NULL,
    height SMALLINT UNSIGNED NOT NULL,
    alt_text VARCHAR(255) NULL,
    display_order TINYINT UNSIGNED NOT NULL,
    is_cover TINYINT UNSIGNED NOT NULL DEFAULT 0,
    -- VIRTUAL, not STORED: MySQL forbids ON DELETE CASCADE on the base column of a
    -- stored generated column. The unique index still allows one cover per post.
    cover_post_id INT UNSIGNED GENERATED ALWAYS AS (IF(is_cover = 1, post_id, NULL)) VIRTUAL,
    uploaded_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    PRIMARY KEY (image_id),
    CONSTRAINT uq_feed_images_storage_key UNIQUE (storage_key),
    CONSTRAINT uq_feed_images_post_order UNIQUE (post_id, display_order),
    CONSTRAINT uq_feed_images_cover UNIQUE (cover_post_id),
    CONSTRAINT chk_feed_images_mime CHECK (mime_type IN ('image/jpeg', 'image/png', 'image/webp')),
    CONSTRAINT chk_feed_images_size CHECK (file_size_bytes > 0 AND file_size_bytes <= 5242880),
    CONSTRAINT chk_feed_images_dimensions CHECK (width > 0 AND height > 0),
    CONSTRAINT chk_feed_images_order CHECK (display_order BETWEEN 1 AND 4),
    CONSTRAINT chk_feed_images_is_cover CHECK (is_cover IN (0, 1)),
    CONSTRAINT fk_feed_images_post FOREIGN KEY (post_id)
        REFERENCES FeedPosts (post_id) ON UPDATE RESTRICT ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE FeedPostLikes (
    post_id INT UNSIGNED NOT NULL,
    user_id BINARY(16) NOT NULL,
    created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    PRIMARY KEY (post_id, user_id),
    INDEX idx_feed_likes_user_created (user_id, created_at),
    CONSTRAINT fk_feed_likes_post FOREIGN KEY (post_id)
        REFERENCES FeedPosts (post_id) ON UPDATE RESTRICT ON DELETE CASCADE,
    CONSTRAINT fk_feed_likes_user FOREIGN KEY (user_id)
        REFERENCES Users (user_id) ON UPDATE RESTRICT ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE FeedPostComments (
    comment_id INT UNSIGNED NOT NULL AUTO_INCREMENT,
    post_id INT UNSIGNED NOT NULL,
    author_id BINARY(16) NOT NULL,
    parent_comment_id INT UNSIGNED NULL,
    body TEXT NOT NULL,
    is_deleted TINYINT UNSIGNED NOT NULL DEFAULT 0,
    created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    updated_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
    PRIMARY KEY (comment_id),
    INDEX idx_feed_comments_post_created (post_id, created_at),
    INDEX idx_feed_comments_author (author_id),
    INDEX idx_feed_comments_parent (parent_comment_id),
    CONSTRAINT chk_feed_comments_body CHECK (
        CHAR_LENGTH(TRIM(body)) BETWEEN 1 AND 1000
    ),
    CONSTRAINT chk_feed_comments_is_deleted CHECK (is_deleted IN (0, 1)),
    CONSTRAINT fk_feed_comments_post FOREIGN KEY (post_id)
        REFERENCES FeedPosts (post_id) ON UPDATE RESTRICT ON DELETE CASCADE,
    CONSTRAINT fk_feed_comments_author FOREIGN KEY (author_id)
        REFERENCES Users (user_id) ON UPDATE RESTRICT ON DELETE CASCADE,
    CONSTRAINT fk_feed_comments_parent FOREIGN KEY (parent_comment_id)
        REFERENCES FeedPostComments (comment_id) ON UPDATE RESTRICT ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
