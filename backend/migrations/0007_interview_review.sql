-- Stage 13 / FB-10: 面试复盘数据层
-- 与 docs/dev-harness/schema.md 已冻结 DDL 一致。

CREATE TABLE IF NOT EXISTS interview_review (
  id                    BIGINT UNSIGNED PRIMARY KEY AUTO_INCREMENT,
  owner_id              BIGINT UNSIGNED NOT NULL,
  title                 VARCHAR(128)    NOT NULL,
  company               VARCHAR(128)    NOT NULL DEFAULT '',
  position              VARCHAR(128)    NOT NULL DEFAULT '',
  interview_round       VARCHAR(64)     NOT NULL DEFAULT '',
  interview_date        DATE            NULL,
  status                VARCHAR(32)     NOT NULL DEFAULT 'draft',
  failure_stage         VARCHAR(32)     NULL,
  failure_message       VARCHAR(512)    NULL,
  jd_summary            TEXT            NULL,
  resume_summary        JSON            NULL,
  report_payload        JSON            NULL,
  knowledge_status      VARCHAR(32)     NOT NULL DEFAULT 'not_used',
  knowledge_snapshot_at DATETIME(3)     NULL,
  analysis_version      VARCHAR(64)     NOT NULL DEFAULT '',
  created_at            DATETIME(3)     NOT NULL,
  updated_at            DATETIME(3)     NOT NULL,
  deleted_at            DATETIME(3)     NULL,
  KEY idx_owner_date (owner_id, interview_date, id),
  KEY idx_owner_status_updated (owner_id, status, updated_at),
  KEY idx_deleted_at (deleted_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='私有面试复盘';

CREATE TABLE IF NOT EXISTS interview_review_question (
  id                          BIGINT UNSIGNED PRIMARY KEY AUTO_INCREMENT,
  owner_id                    BIGINT UNSIGNED NOT NULL,
  review_id                   BIGINT UNSIGNED NOT NULL,
  sort_order                  INT             NOT NULL DEFAULT 0,
  question                    TEXT            NOT NULL,
  answer                      LONGTEXT        NOT NULL,
  analysis_payload            JSON            NULL,
  reference_answer            LONGTEXT        NULL,
  reference_answer_generated_at DATETIME(3)   NULL,
  created_at                  DATETIME(3)     NOT NULL,
  updated_at                  DATETIME(3)     NOT NULL,
  deleted_at                  DATETIME(3)     NULL,
  KEY idx_review_sort (review_id, sort_order, id),
  KEY idx_owner_review (owner_id, review_id),
  KEY idx_deleted_at (deleted_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='面试复盘逐题问答';

CREATE TABLE IF NOT EXISTS interview_review_citation (
  id                    BIGINT UNSIGNED PRIMARY KEY AUTO_INCREMENT,
  owner_id              BIGINT UNSIGNED NOT NULL,
  review_id             BIGINT UNSIGNED NOT NULL,
  question_id           BIGINT UNSIGNED NULL,
  scope_key             VARCHAR(128)    NOT NULL,
  source_type           VARCHAR(32)     NOT NULL,
  source_key            VARCHAR(128)    NOT NULL,
  source_title          VARCHAR(255)    NOT NULL DEFAULT '',
  source_url            VARCHAR(1024)   NULL,
  notion_page_id        VARCHAR(64)     NULL,
  source_last_edited_at DATETIME(3)     NULL,
  content_hash          CHAR(64)        NULL,
  retrieved_at          DATETIME(3)     NOT NULL,
  created_at            DATETIME(3)     NOT NULL,
  updated_at            DATETIME(3)     NOT NULL,
  deleted_at            DATETIME(3)     NULL,
  UNIQUE KEY uk_review_scope_source (review_id, scope_key, source_key),
  KEY idx_owner_review (owner_id, review_id),
  KEY idx_question (question_id),
  KEY idx_notion_page (owner_id, notion_page_id),
  KEY idx_deleted_at (deleted_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='面试复盘来源引用';

SET @stage13_add_review_column = (
  SELECT IF(
    COUNT(*) = 0 AND EXISTS (
      SELECT 1
      FROM information_schema.tables
      WHERE table_schema = DATABASE()
        AND table_name = 'knowledge_suggestion'
    ),
    'ALTER TABLE knowledge_suggestion ADD COLUMN source_interview_review_id BIGINT UNSIGNED NULL COMMENT ''source interview_review id'' AFTER source_message_id',
    'SELECT 1'
  )
  FROM information_schema.columns
  WHERE table_schema = DATABASE()
    AND table_name = 'knowledge_suggestion'
    AND column_name = 'source_interview_review_id'
);
PREPARE stage13_stmt FROM @stage13_add_review_column;
EXECUTE stage13_stmt;
DEALLOCATE PREPARE stage13_stmt;

SET @stage13_add_review_index = (
  SELECT IF(
    COUNT(*) = 0 AND EXISTS (
      SELECT 1
      FROM information_schema.tables
      WHERE table_schema = DATABASE()
        AND table_name = 'knowledge_suggestion'
    ),
    'ALTER TABLE knowledge_suggestion ADD KEY idx_owner_review_status (owner_id, source_interview_review_id, status)',
    'SELECT 1'
  )
  FROM information_schema.statistics
  WHERE table_schema = DATABASE()
    AND table_name = 'knowledge_suggestion'
    AND index_name = 'idx_owner_review_status'
);
PREPARE stage13_stmt FROM @stage13_add_review_index;
EXECUTE stage13_stmt;
DEALLOCATE PREPARE stage13_stmt;
