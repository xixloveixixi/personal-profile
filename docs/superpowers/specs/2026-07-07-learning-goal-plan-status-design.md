# 学习目标状态由学习计划完成情况驱动设计

## 背景

当前学习目标 `learning_goal` 有 `progress_percent` 字段，学习计划 `learning_plan` 通过 `goal_id` 可选绑定目标。任务完成后系统会更新计划的 `completed_tasks`、`total_tasks` 和 `status`，但不会反向更新目标进度或状态。

这会带来两个事实源：目标上的手动进度百分比，以及计划/任务上的真实完成情况。后续维护时容易出现目标显示 80%，但所有计划已经完成，或者计划未完成但目标进度被手动改成 100% 的不一致。

## 目标

- 移除学习目标的进度百分比字段，不再在目标层维护 `progressPercent / progress_percent`。
- 保留学习目标状态字段 `status`，用于表达 `not_started / active / completed / paused`。
- 学习目标状态由绑定的学习计划状态自动聚合更新。
- 同一学习目标下所有有效关联计划都完成后，目标自动变为 `completed`。

## 不做什么

- 不新增目标进度百分比的替代落库字段。
- 不在本次实现中新增目标详情页的统计字段，例如 `completedPlans / totalPlans`。
- 不重做学习计划、任务和进度记录的现有接口结构。
- 不一次性改造周复盘、知识图谱或 AI 教练的业务流，只处理受 `progressPercent` 字段影响的契约边界。

## 数据模型

`learning_goal.progress_percent` 将从 schema、migration、Go model、DTO、前端类型和 AI suggestion payload 边界中移除。

`learning_plan.goal_id` 继续作为目标与计划的绑定关系。该字段可为空，空值表示独立计划，不参与任何目标状态计算。

有效关联计划定义为：

- `goal_id = <目标 id>`
- 未软删除
- `status != archived`

`archived` 计划不参与完成判断。`draft` 和 `active` 都视为未完成计划。

## 状态聚合规则

当某个计划的目标绑定或计划状态发生变化时，系统重新计算相关学习目标状态。

规则如下：

- 目标没有有效关联计划：不自动改为 `completed`，保持当前状态。
- 目标存在有效关联计划，且所有有效关联计划都是 `completed`：目标自动改为 `completed`。
- 目标存在有效关联计划，且至少一个有效关联计划不是 `completed`：
  - 如果目标当前是 `completed`，自动改回 `active`。
  - 如果目标当前是 `paused`，保持 `paused`，不强行恢复。
  - 如果目标当前是 `not_started` 或 `active`，保持原状态。

## 触发点

需要在这些后端操作后同步目标状态：

- 创建计划，且传入 `goalId`。
- 更新计划状态。
- 更新计划绑定的 `goalId`，需要同时重算旧目标和新目标。
- 删除计划。
- 任务完成、取消完成、创建或删除导致计划状态自动变化后。

同步逻辑应集中在后端服务或 repository 辅助方法中，不散落在每个 handler 分支里。

## API 契约

学习目标相关接口不再接收或返回 `progressPercent`：

- `GET /api/private/learning/goals`
- `POST /api/private/learning/goals`
- `PUT /api/private/learning/goals/:id`

AI suggestion 中 `goal_update` 的允许字段也移除 `progressPercent`。旧 payload 如果仍包含 `progressPercent`，应按未知字段拒绝，避免继续写入已废弃概念。

学习计划接口继续保留 `goalId`、`totalTasks`、`completedTasks` 和 `status`。

## 前端影响

前端 `LearningGoal` 类型删除 `progressPercent`。目标列表、目标表单、目标详情或相关展示中不再展示和编辑目标进度百分比。

如果页面仍需要表达进展，本次只展示目标状态和关联计划/任务现有信息，不新增计算进度 UI。

## 验收标准

- 数据库迁移后 `learning_goal` 不再包含 `progress_percent`。
- 学习目标接口响应中不再出现 `progressPercent`。
- 创建一个目标并绑定两个计划时，只有两个计划都完成后目标状态才变为 `completed`。
- 任一绑定计划从 `completed` 改回未完成状态后，如果目标原状态是 `completed`，目标自动改回 `active`。
- `archived` 计划不影响目标完成判断。
- `paused` 目标不会因为关联计划未完成而被自动改回 `active`。
- Go 测试或 curl 验收覆盖目标状态自动同步主路径。
