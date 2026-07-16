-- Agent 可恢复 SSE 事件日志表
-- 与 docs/dev-harness/schema.md 中 agent_stream_event 契约一致。
-- 灌入命令：
--   mysql -u pp_app -p --default-character-set=utf8mb4 personal_profile < backend/migrations/0006_agent_stream_event.sql

CREATE TABLE IF NOT EXISTS agent_stream_event (
  id                BIGINT UNSIGNED PRIMARY KEY AUTO_INCREMENT,
  run_id            VARCHAR(64)     NOT NULL              COMMENT '一次用户消息对应的一次 Agent run',
  conversation_id   BIGINT UNSIGNED NOT NULL              COMMENT '所属对话，FK agent_conversation.id',
  owner_id          BIGINT UNSIGNED NOT NULL              COMMENT '所属用户，FK sys_user.id',
  seq               INT UNSIGNED    NOT NULL              COMMENT 'run 内递增序号，从 1 开始',
  event_type        VARCHAR(32)     NOT NULL              COMMENT 'run_started/token/tool_call/tool_result/done/error',
  payload           JSON            NOT NULL              COMMENT 'SSE data JSON',
  created_at        DATETIME(3)     NOT NULL,
  UNIQUE KEY uk_run_seq (run_id, seq),
  KEY idx_run_created (run_id, created_at),
  KEY idx_conversation (conversation_id),
  KEY idx_owner_run (owner_id, run_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Agent SSE 事件日志';
