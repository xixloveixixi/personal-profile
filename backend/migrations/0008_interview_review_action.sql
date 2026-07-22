SET NAMES utf8mb4;

-- Stage 13 user-confirmable actions. This table is deliberately separate from
-- knowledge_suggestion so interview review acceptance never enters the graph path.
CREATE TABLE IF NOT EXISTS interview_review_action (
  id                  BIGINT UNSIGNED PRIMARY KEY AUTO_INCREMENT,
  owner_id            BIGINT UNSIGNED NOT NULL,
  review_id           BIGINT UNSIGNED NOT NULL,
  finding_fingerprint VARCHAR(128)    NOT NULL DEFAULT '',
  action_type         VARCHAR(32)     NOT NULL,
  status              VARCHAR(32)     NOT NULL DEFAULT 'pending',
  goal_id             BIGINT UNSIGNED NULL,
  title               VARCHAR(128)    NOT NULL,
  description         TEXT            NULL,
  reason              TEXT            NULL,
  payload             JSON            NOT NULL,
  evidence            JSON            NULL,
  dedupe_key          VARCHAR(128)    NOT NULL,
  resolved_at         DATETIME(3)     NULL,
  created_at          DATETIME(3)     NOT NULL,
  updated_at          DATETIME(3)     NOT NULL,
  deleted_at          DATETIME(3)     NULL,
  UNIQUE KEY uk_owner_dedupe (owner_id, dedupe_key),
  KEY idx_owner_review_status (owner_id, review_id, status),
  KEY idx_owner_goal_status (owner_id, goal_id, status),
  KEY idx_deleted_at (deleted_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='面试复盘待确认训练行动';
