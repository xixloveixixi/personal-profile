SET NAMES utf8mb4;
-- about_timeline 增量种子：百度在线网络技术（北京）有限公司实习经历
-- 数据来源：本地后台已公开的时间线条目。
-- 幂等：按 owner_id + entry_id 唯一索引 upsert。

INSERT INTO about_timeline (
  owner_id, entry_id, entry_type, title, organization, location,
  start_date, end_date, description, achievements, technologies,
  is_public, sort_order, created_at, updated_at
) VALUES (
  1,
  '实习',
  'work',
  '前端开发实习生(AI应用方向)',
  '百度在线网络技术（北京）有限公司',
  '北京',
  '2026-03-30',
  '2026-07-31',
  '',
  '["DataBuilder｜百度胜算","1、基于 OpenSpec、Codex、Subagent 及可复用研发 Skill，建立规格驱动的 AI 辅助研发 SOP，将复杂 PRD 转化为代码上下文、API 接口契约、能力规格和阶段任务，结合人工决策、分阶段实现、独立 Review 与联调验证，应用于 6+ 项需求并实现按期交付。","2、参与 Skill 工程化实践，推动 API Mock 数据生成、iAPI 接口维护和 Git 规范化提交 3 个 Skill 落地，配套输出使用说明与 Demo 并在团队内推广复用；缩短接口联调与契约同步周期，提升代码提交规范性和研发交付效率。","DataAgent｜企业数据分析智能体","1、设计并实现数据分析 Agent 的可靠 ReAct 执行机制，引入工具名纠错、重复调用检测、失败恢复、人工确认/结果校验及引用溯源；在故障场景测试中，将 Agent 可靠完成率由 16.7% 提升至 91.7%，工具调用异常恢复率由 10.0% 提升至 90.0%。","2、基于 Go goroutine + Channel 搭建生产者—消费者模式的非阻塞 SSE 管线，解耦 Agent 推理执行与 HTTP 响应写入，支持思考、工具调用和最终结果的多阶段增量推送，使首事件响应耗时缩短约 35%。","3、设计基于 sessionId 的多会话 SSE 事件路由机制，结合 pending queue、Tab 状态快照和请求级 AbortController，解决多 Tab 并发分析下的事件跨会话污染、后台结果恢复及请求取消隔离问题。"]',
  '[]',
  1,
  3,
  NOW(3),
  NOW(3)
)
ON DUPLICATE KEY UPDATE
  entry_type = VALUES(entry_type),
  title = VALUES(title),
  organization = VALUES(organization),
  location = VALUES(location),
  start_date = VALUES(start_date),
  end_date = VALUES(end_date),
  description = VALUES(description),
  achievements = VALUES(achievements),
  technologies = VALUES(technologies),
  is_public = VALUES(is_public),
  sort_order = VALUES(sort_order),
  updated_at = NOW(3);
