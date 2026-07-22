-- Stage 13: 脱敏的面试复盘运行追踪。
-- 不保存 prompt、问答正文、简历全文、Notion 正文、密钥或完整模型响应。
CREATE TABLE IF NOT EXISTS interview_review_run (
  id                 BIGINT UNSIGNED PRIMARY KEY AUTO_INCREMENT,
  owner_id           BIGINT UNSIGNED NOT NULL,
  review_id          BIGINT UNSIGNED NOT NULL,
  run_id             VARCHAR(96)     NOT NULL,
  run_type           VARCHAR(32)     NOT NULL,
  status             VARCHAR(32)     NOT NULL DEFAULT 'running',
  prompt_version     VARCHAR(64)     NOT NULL DEFAULT '',
  retrieval_summary  JSON            NULL,
  tool_summary       JSON            NULL,
  tokens_used        INT UNSIGNED    NULL,
  duration_ms        BIGINT UNSIGNED NULL,
  error_type         VARCHAR(64)     NULL,
  error_message      VARCHAR(512)    NULL,
  started_at         DATETIME(3)    NOT NULL,
  finished_at        DATETIME(3)    NULL,
  created_at         DATETIME(3)    NOT NULL,
  updated_at         DATETIME(3)    NOT NULL,
  deleted_at         DATETIME(3)    NULL,
  UNIQUE KEY uk_owner_run (owner_id, run_id),
  KEY idx_owner_review_started (owner_id, review_id, started_at),
  KEY idx_owner_status (owner_id, status, updated_at),
  KEY idx_deleted_at (deleted_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='面试复盘运行追踪';
