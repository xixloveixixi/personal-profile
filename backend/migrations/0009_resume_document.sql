-- Stage 13 / FB-10: 当前用户简历元数据。
-- 简历文件和 SQLite 向量缓存由 Agent storage adapter 管理；本表保存 MySQL 业务状态。

CREATE TABLE IF NOT EXISTS resume_document (
  id                BIGINT UNSIGNED PRIMARY KEY AUTO_INCREMENT,
  owner_id          BIGINT UNSIGNED NOT NULL,
  version           INT             NOT NULL DEFAULT 1,
  original_filename VARCHAR(255)    NOT NULL,
  storage_key       VARCHAR(512)    NOT NULL,
  mime_type         VARCHAR(128)    NOT NULL DEFAULT 'application/pdf',
  file_size_bytes   BIGINT UNSIGNED NOT NULL,
  sha256            CHAR(64)        NOT NULL,
  status            VARCHAR(32)     NOT NULL DEFAULT 'processing',
  chunk_count       INT             NOT NULL DEFAULT 0,
  failure_message   VARCHAR(512)    NULL,
  created_at        DATETIME(3)     NOT NULL,
  updated_at        DATETIME(3)     NOT NULL,
  deleted_at        DATETIME(3)     NULL,
  UNIQUE KEY uk_resume_owner (owner_id),
  UNIQUE KEY uk_resume_storage (storage_key),
  KEY idx_resume_status (owner_id, status),
  KEY idx_resume_deleted_at (deleted_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='当前用户简历元数据';
