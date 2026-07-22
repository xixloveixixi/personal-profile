# 面试复盘列表批量删除设计

## 背景

面试复盘列表当前没有行选择和删除入口。后端已有单条删除接口，但列表页无法批量清理历史复盘。批量删除必须保持单条删除的软删除和行动状态语义。

## 目标与边界

- 在面试复盘列表支持选择当前页的多条记录并批量删除。
- 所有复盘状态都允许删除：草稿、解析中、待分析、失败和已完成。
- 删除必须限定当前 owner，且一批请求要么全部成功，要么全部不修改。
- 复用现有删除语义：复盘、问题和引用软删除；该复盘的 pending 行动改为 `expired`；accepted/rejected 行动保留。
- 不提供跨分页全选，也不改变现有筛选、分页和详情页行为。

## 方案

### API

新增 `POST /api/private/learning/interview-reviews/batch-delete`。

请求：

```json
{ "ids": [41, 42, 43] }
```

约束：`ids` 不得为空，最多 50 个 ID。服务端去重后校验所有 ID 都属于当前 owner 且尚未被软删除；校验不通过时返回现有 `40400`，不执行任何删除。

成功响应：

```json
{ "ids": [41, 42, 43], "count": 3 }
```

鉴权沿用当前 private 路由组的 Bearer Token + owner role。使用 POST 是为了明确承载 JSON 请求体，并避免不同客户端对 DELETE 请求体的兼容差异。

### 后端事务

在 `InterviewReviewRepo` 增加按 owner 批量删除方法，并让现有单条删除调用同一个批量内部实现，避免两种入口的语义漂移。事务步骤：

1. 查询并锁定当前 owner 的全部目标复盘，校验数量与请求 ID 数量一致。
2. 将这些复盘的 pending `interview_review_action` 更新为 `expired` 并写入 `resolved_at`。
3. 软删除 owner-scoped 的 `interview_review_question` 和 `interview_review_citation`。
4. 软删除 `interview_review` 主记录。

运行追踪记录继续遵循现有单条删除行为，不额外扩大本次功能范围。

### 前端交互

- 在 Ant Design `Table` 启用 `rowSelection`，选择键使用复盘 ID。
- 工具区增加带删除图标的“批量删除”按钮；无选择时禁用。
- 点击后使用确认弹窗显示选择数量，确认文案明确这是不可恢复的列表删除操作。
- 删除期间按钮和表格保持 loading，避免重复提交。
- 成功后清空选择、显示成功提示并刷新当前列表；当前页被删空时回退到上一页。
- 失败时保留选择，显示统一 API 错误，不隐藏未成功的记录。

## 验证

- Go repository/handler 测试覆盖：空 ID、超过上限、跨 owner/缺失 ID 的整批回滚、全部状态删除、pending 行动过期、accepted/rejected 行动保留，以及单条删除回归。
- `npm run type-check` 验证前端类型。
- `npm run build` 验证 Next.js 构建。
- `npm run harness:check` 和 `git diff --check` 验证 Harness 与补丁质量。
- 浏览器手测：登录、列表多选、确认删除、筛选/分页刷新、失败保留选择和删除后页面回退。
