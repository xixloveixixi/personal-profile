-- Stage 12 / FB-9: AI 教练上下文待确认建议
-- 与 docs/dev-harness/schema.md 已冻结 DDL 一致。

CREATE TABLE IF NOT EXISTS knowledge_suggestion (
  id                       BIGINT UNSIGNED PRIMARY KEY AUTO_INCREMENT,
  owner_id                 BIGINT UNSIGNED NOT NULL              COMMENT '所属用户，FK sys_user.id',
  suggestion_type          VARCHAR(64)     NOT NULL              COMMENT 'weakness/resource/context_update/edge',
  status                   VARCHAR(32)     NOT NULL DEFAULT 'pending' COMMENT 'pending/accepted/rejected/expired',
  goal_id                  BIGINT UNSIGNED NULL                  COMMENT '关联 learning_goal.id，可空',
  source_conversation_id   BIGINT UNSIGNED NULL                  COMMENT '来源 agent_conversation.id，可空',
  source_message_id        BIGINT UNSIGNED NULL                  COMMENT '来源 agent_message.id，可空',
  title                    VARCHAR(128)    NOT NULL              COMMENT '面向用户的建议标题',
  description              TEXT            NULL                  COMMENT '面向用户的建议说明',
  payload                  JSON            NOT NULL              COMMENT '确认后要写入的结构化内容',
  reason                   TEXT            NULL                  COMMENT 'AI 给出该建议的依据',
  dedupe_key               VARCHAR(191)    NOT NULL              COMMENT '去重键，避免同一上下文重复建议',
  created_at               DATETIME(3)     NOT NULL,
  updated_at               DATETIME(3)     NOT NULL,
  resolved_at              DATETIME(3)     NULL                  COMMENT '确认、拒绝或过期时间',
  deleted_at               DATETIME(3)     NULL,
  UNIQUE KEY uk_owner_dedupe (owner_id, dedupe_key),
  KEY idx_owner_status_created (owner_id, status, created_at),
  KEY idx_owner_goal_status (owner_id, goal_id, status),
  KEY idx_owner_source (owner_id, source_conversation_id, source_message_id),
  KEY idx_deleted_at (deleted_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='AI 教练上下文待确认建议';
