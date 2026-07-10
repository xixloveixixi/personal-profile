-- knowledge graph 种子数据
-- 执行方式：mysql -u pp_app -p personal_profile --default-character-set=utf8mb4 < backend/migrations/seed_006_knowledge_graph.sql
-- 幂等：节点使用 uk_owner_slug，关系使用 uk_owner_edge

DELETE FROM knowledge_edge WHERE owner_id = 1;
DELETE FROM knowledge_node WHERE owner_id = 1;

INSERT INTO knowledge_node (
  owner_id, node_type, name, slug, description, status, mastery_level, importance, metadata, created_at, updated_at
) VALUES
(1, 'goal', '成为 AI Agent 应用工程师', 'goal-career-ai-agent-engineer', '聚焦 LLM 应用工程、工具调用、评测与上线能力', 'active', 'unknown', 90, JSON_OBJECT('source', 'manual'), NOW(3), NOW(3)),
(1, 'skill', 'Python', 'skill-python', 'FastAPI、工具调用与 Agent 服务开发基础', 'active', 'learning', 85, JSON_OBJECT('source', 'manual'), NOW(3), NOW(3)),
(1, 'skill', 'Go', 'skill-go', 'Gin + GORM 后端能力', 'active', 'familiar', 80, JSON_OBJECT('source', 'manual'), NOW(3), NOW(3)),
(1, 'project', 'personal-profile', 'project-personal-profile', '当前全栈学习工作台与 Learning Coach 项目', 'active', 'proficient', 88, JSON_OBJECT('source', 'manual'), NOW(3), NOW(3)),
(1, 'weakness', '后端 API 基础薄弱', 'weakness-backend-api', '需要补强 API 设计、鉴权和数据建模稳定性', 'active', 'unknown', 70, JSON_OBJECT('source', 'manual'), NOW(3), NOW(3)),
(1, 'resource', 'FastAPI 官方教程', 'resource-fastapi-docs', '用于补强 Python API 与服务设计', 'active', 'unknown', 65, JSON_OBJECT('source', 'manual'), NOW(3), NOW(3));

SET @kg_goal_id = (SELECT id FROM knowledge_node WHERE owner_id = 1 AND slug = 'goal-career-ai-agent-engineer' LIMIT 1);
SET @kg_python_id = (SELECT id FROM knowledge_node WHERE owner_id = 1 AND slug = 'skill-python' LIMIT 1);
SET @kg_go_id = (SELECT id FROM knowledge_node WHERE owner_id = 1 AND slug = 'skill-go' LIMIT 1);
SET @kg_project_id = (SELECT id FROM knowledge_node WHERE owner_id = 1 AND slug = 'project-personal-profile' LIMIT 1);
SET @kg_weakness_id = (SELECT id FROM knowledge_node WHERE owner_id = 1 AND slug = 'weakness-backend-api' LIMIT 1);
SET @kg_resource_id = (SELECT id FROM knowledge_node WHERE owner_id = 1 AND slug = 'resource-fastapi-docs' LIMIT 1);

INSERT INTO knowledge_edge (
  owner_id, source_node_id, target_node_id, edge_type, weight, description, metadata, created_at, updated_at
) VALUES
(1, @kg_python_id, @kg_goal_id, 'supports_goal', 90, 'Python 是 Agent 应用工程的核心编程能力', JSON_OBJECT('source', 'manual'), NOW(3), NOW(3)),
(1, @kg_go_id, @kg_goal_id, 'supports_goal', 80, 'Go 支撑平台与后端工程能力', JSON_OBJECT('source', 'manual'), NOW(3), NOW(3)),
(1, @kg_project_id, @kg_python_id, 'proves', 75, 'personal-profile 已包含 Python Agent 服务', JSON_OBJECT('source', 'manual'), NOW(3), NOW(3)),
(1, @kg_python_id, @kg_weakness_id, 'has_weakness', 70, '当前 Python 服务能力仍需巩固', JSON_OBJECT('source', 'manual'), NOW(3), NOW(3)),
(1, @kg_python_id, @kg_resource_id, 'recommended_resource', 65, '优先阅读官方教程补基础', JSON_OBJECT('source', 'manual'), NOW(3), NOW(3)),
(1, @kg_python_id, @kg_go_id, 'next_step', 60, '先补 Python Agent，再巩固 Go 平台能力', JSON_OBJECT('source', 'manual'), NOW(3), NOW(3));
