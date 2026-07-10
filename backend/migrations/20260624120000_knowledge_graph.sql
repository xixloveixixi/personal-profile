-- Stage 12 / FB-9: 私有学习知识图谱
-- 与 docs/dev-harness/schema.md 已冻结 DDL 一致。

CREATE TABLE IF NOT EXISTS knowledge_node (
  id             BIGINT UNSIGNED PRIMARY KEY AUTO_INCREMENT,
  owner_id       BIGINT UNSIGNED NOT NULL              COMMENT '所属用户，FK sys_user.id',
  node_type      VARCHAR(32)     NOT NULL              COMMENT 'skill/concept/project/goal/weakness/resource',
  name           VARCHAR(128)    NOT NULL              COMMENT '节点名称',
  slug           VARCHAR(160)    NOT NULL              COMMENT '稳定标识，用于初始化幂等 upsert',
  description    TEXT            NULL                  COMMENT '节点说明',
  status         VARCHAR(32)     NOT NULL DEFAULT 'active' COMMENT 'active/archived',
  mastery_level  VARCHAR(32)     NOT NULL DEFAULT 'unknown' COMMENT 'unknown/learning/familiar/proficient',
  importance     INT             NOT NULL DEFAULT 0    COMMENT '重要度，数值越大越优先',
  metadata       JSON            NULL                  COMMENT '扩展元数据，如来源表、来源 ID、外部链接',
  created_at     DATETIME(3)     NOT NULL,
  updated_at     DATETIME(3)     NOT NULL,
  deleted_at     DATETIME(3)     NULL,
  UNIQUE KEY uk_owner_slug (owner_id, slug),
  KEY idx_owner_type_status (owner_id, node_type, status),
  KEY idx_owner_importance (owner_id, importance),
  KEY idx_deleted_at (deleted_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='学习知识图谱节点';

CREATE TABLE IF NOT EXISTS knowledge_edge (
  id              BIGINT UNSIGNED PRIMARY KEY AUTO_INCREMENT,
  owner_id        BIGINT UNSIGNED NOT NULL              COMMENT '所属用户，FK sys_user.id',
  source_node_id  BIGINT UNSIGNED NOT NULL              COMMENT '源节点 ID，应用层关联 knowledge_node.id',
  target_node_id  BIGINT UNSIGNED NOT NULL              COMMENT '目标节点 ID，应用层关联 knowledge_node.id',
  edge_type       VARCHAR(64)     NOT NULL              COMMENT 'depends_on/contains/supports_goal/used_in_project/has_weakness/recommended_resource/next_step/proves',
  weight          INT             NOT NULL DEFAULT 0    COMMENT '权重，数值越大越优先',
  description     TEXT            NULL                  COMMENT '关系说明',
  metadata        JSON            NULL                  COMMENT '扩展元数据',
  created_at      DATETIME(3)     NOT NULL,
  updated_at      DATETIME(3)     NOT NULL,
  deleted_at      DATETIME(3)     NULL,
  UNIQUE KEY uk_owner_edge (owner_id, source_node_id, target_node_id, edge_type),
  KEY idx_owner_source (owner_id, source_node_id, edge_type),
  KEY idx_owner_target (owner_id, target_node_id, edge_type),
  KEY idx_owner_type_weight (owner_id, edge_type, weight),
  KEY idx_deleted_at (deleted_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='学习知识图谱关系';
