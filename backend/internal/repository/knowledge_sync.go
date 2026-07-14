package repository

import (
	"crypto/sha1"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"sort"
	"strings"

	"gorm.io/datatypes"
	"gorm.io/gorm"

	"github.com/jiangyixi/personal-profile/backend/internal/model"
)

var ErrInvalidKnowledgeSyncInput = errors.New("invalid knowledge sync input")

type KnowledgeSyncRepo struct {
	db *gorm.DB
}

func NewKnowledgeSyncRepo(db *gorm.DB) *KnowledgeSyncRepo {
	return &KnowledgeSyncRepo{db: db}
}

type KnowledgeSyncInput struct {
	OwnerID uint64
	GoalID  uint64
	Scope   []string
	DryRun  bool
}

type KnowledgeSyncSummary struct {
	Created int `json:"created"`
	Updated int `json:"updated"`
	Skipped int `json:"skipped"`
}

type KnowledgeIntegrityGoal struct {
	ID          uint64 `json:"id"`
	Title       string `json:"title"`
	GraphNodeID uint64 `json:"graphNodeId"`
}

type KnowledgeIntegritySummary struct {
	NodeCount            int `json:"nodeCount"`
	EdgeCount            int `json:"edgeCount"`
	RepairableIssueCount int `json:"repairableIssueCount"`
	BlockingIssueCount   int `json:"blockingIssueCount"`
}

type KnowledgeIntegrityIssue struct {
	Type       string         `json:"type"`
	Severity   string         `json:"severity"`
	Message    string         `json:"message"`
	Repairable bool           `json:"repairable"`
	Evidence   map[string]any `json:"evidence"`
}

type KnowledgeSuggestedAction struct {
	Type     string              `json:"type"`
	Endpoint string              `json:"endpoint"`
	Body     KnowledgeSyncAction `json:"body"`
}

type KnowledgeSyncAction struct {
	GoalID uint64   `json:"goalId"`
	Scope  []string `json:"scope"`
	DryRun bool     `json:"dryRun"`
}

type KnowledgeIntegrityResult struct {
	Goal            KnowledgeIntegrityGoal    `json:"goal"`
	Summary         KnowledgeIntegritySummary `json:"summary"`
	Issues          []KnowledgeIntegrityIssue `json:"issues"`
	SuggestedAction KnowledgeSuggestedAction  `json:"suggestedAction"`
}

type KnowledgeSyncStepAction struct {
	Action   string `json:"action"`
	NodeType string `json:"nodeType,omitempty"`
	EdgeType string `json:"edgeType,omitempty"`
	Slug     string `json:"slug,omitempty"`
	Source   string `json:"source,omitempty"`
	SourceID uint64 `json:"sourceId,omitempty"`
	GoalID   uint64 `json:"goalId,omitempty"`
	PlanID   uint64 `json:"planId,omitempty"`
	TaskID   uint64 `json:"taskId,omitempty"`
}

type KnowledgeSyncResult struct {
	GoalID       uint64                    `json:"goalId"`
	DryRun       bool                      `json:"dryRun"`
	NodeSummary  KnowledgeSyncSummary      `json:"nodeSummary"`
	EdgeSummary  KnowledgeSyncSummary      `json:"edgeSummary"`
	IssuesBefore []KnowledgeIntegrityIssue `json:"issuesBefore"`
	IssuesAfter  []KnowledgeIntegrityIssue `json:"issuesAfter"`
	Actions      []KnowledgeSyncStepAction `json:"actions"`
}

type knowledgeSyncScope struct {
	Plans      bool
	Weaknesses bool
	Resources  bool
	Values     []string
}

type knowledgeTaskWithPlan struct {
	Task model.LearningTask
	Plan model.LearningPlan
}

func (r *KnowledgeSyncRepo) CheckIntegrity(ownerID, goalID uint64) (*KnowledgeIntegrityResult, error) {
	return checkKnowledgeIntegrity(r.db, ownerID, goalID)
}

func (r *KnowledgeSyncRepo) SyncGoal(input KnowledgeSyncInput) (*KnowledgeSyncResult, error) {
	if input.DryRun {
		return syncKnowledgeGoalWithDB(r.db, input)
	}

	var result *KnowledgeSyncResult
	err := r.db.Transaction(func(tx *gorm.DB) error {
		var err error
		result, err = syncKnowledgeGoalWithDB(tx, input)
		return err
	})
	if err != nil {
		return nil, err
	}
	return result, nil
}

func SyncKnowledgeGoalTx(tx *gorm.DB, input KnowledgeSyncInput) (*KnowledgeSyncResult, error) {
	return syncKnowledgeGoalWithDB(tx, input)
}

func syncKnowledgeGoalWithDB(db *gorm.DB, input KnowledgeSyncInput) (*KnowledgeSyncResult, error) {
	scope, err := normalizeKnowledgeSyncScope(input.Scope)
	if err != nil {
		return nil, err
	}
	if input.OwnerID == 0 || input.GoalID == 0 {
		return nil, ErrInvalidKnowledgeSyncInput
	}

	if _, err := findLearningGoalForSync(db, input.OwnerID, input.GoalID); err != nil {
		return nil, err
	}

	before, err := checkKnowledgeIntegrity(db, input.OwnerID, input.GoalID)
	if err != nil {
		return nil, err
	}

	result := &KnowledgeSyncResult{
		GoalID:       input.GoalID,
		DryRun:       input.DryRun,
		IssuesBefore: before.Issues,
		Actions:      []KnowledgeSyncStepAction{},
	}

	if input.DryRun {
		if err := previewKnowledgeSync(db, input, scope, result); err != nil {
			return nil, err
		}
		result.IssuesAfter = before.Issues
		return result, nil
	}

	if err := applyKnowledgeSync(db, input, scope, result); err != nil {
		return nil, err
	}

	after, err := checkKnowledgeIntegrity(db, input.OwnerID, input.GoalID)
	if err != nil {
		return nil, err
	}
	result.IssuesAfter = after.Issues
	return result, nil
}

func applyKnowledgeSync(db *gorm.DB, input KnowledgeSyncInput, scope knowledgeSyncScope, result *KnowledgeSyncResult) error {
	goal, err := findLearningGoalForSync(db, input.OwnerID, input.GoalID)
	if err != nil {
		return err
	}

	nodeRepo := NewKnowledgeNodeRepo(db)
	edgeRepo := NewKnowledgeEdgeRepo(db)
	goalNode, err := syncGoalNode(nodeRepo, goal, result)
	if err != nil {
		return err
	}

	tasks := []knowledgeTaskWithPlan{}
	if scope.Plans || scope.Resources {
		tasks, err = findKnowledgeSyncTasks(db, input.OwnerID, input.GoalID)
		if err != nil {
			return err
		}
	}

	taskNodes := map[uint64]*model.KnowledgeNode{}
	if scope.Plans || scope.Resources {
		for _, item := range tasks {
			taskNode, err := syncTaskNode(nodeRepo, goal.ID, item, result)
			if err != nil {
				return err
			}
			taskNodes[item.Task.ID] = taskNode
			if scope.Plans {
				if _, err := syncEdge(edgeRepo, &model.KnowledgeEdge{
					OwnerID:      input.OwnerID,
					SourceNodeID: taskNode.ID,
					TargetNodeID: goalNode.ID,
					EdgeType:     "supports_goal",
					Weight:       maxKnowledgeImportance(item.Task.Priority),
					Description:  stringPtr("学习任务支撑当前目标"),
					Metadata: model.JSONMapToDatatypesJSON(map[string]any{
						"source":     "learning_task",
						"sourceId":   item.Task.ID,
						"goalId":     goal.ID,
						"planId":     item.Plan.ID,
						"taskId":     item.Task.ID,
						"syncSource": "graph_sync",
					}),
				}, result); err != nil {
					return err
				}
			}
		}
	}

	if scope.Resources {
		if err := syncTaskResources(nodeRepo, edgeRepo, input.OwnerID, goalNode, tasks, taskNodes, result); err != nil {
			return err
		}
		if err := syncAcceptedSuggestionNodes(db, nodeRepo, edgeRepo, input.OwnerID, goalNode, "resource", "recommended_resource", result); err != nil {
			return err
		}
	}

	if scope.Weaknesses {
		if err := syncAcceptedSuggestionNodes(db, nodeRepo, edgeRepo, input.OwnerID, goalNode, "weakness", "has_weakness", result); err != nil {
			return err
		}
		if err := syncExistingGoalScopedNodes(db, edgeRepo, input.OwnerID, goalNode, "weakness", "has_weakness", result); err != nil {
			return err
		}
	}

	return nil
}

func previewKnowledgeSync(db *gorm.DB, input KnowledgeSyncInput, scope knowledgeSyncScope, result *KnowledgeSyncResult) error {
	goal, err := findLearningGoalForSync(db, input.OwnerID, input.GoalID)
	if err != nil {
		return err
	}
	if _, err := findKnowledgeNodeBySlug(db, input.OwnerID, fmt.Sprintf("goal-%d", goal.ID)); errors.Is(err, ErrNotFound) {
		result.NodeSummary.Created++
		result.Actions = append(result.Actions, KnowledgeSyncStepAction{
			Action:   "create_node",
			NodeType: "goal",
			Slug:     fmt.Sprintf("goal-%d", goal.ID),
			Source:   "learning_goal",
			SourceID: goal.ID,
			GoalID:   goal.ID,
		})
	} else if err != nil {
		return err
	} else {
		result.NodeSummary.Updated++
	}

	if scope.Plans || scope.Resources {
		tasks, err := findKnowledgeSyncTasks(db, input.OwnerID, input.GoalID)
		if err != nil {
			return err
		}
		for _, item := range tasks {
			taskSlug := fmt.Sprintf("plan-task-%d", item.Task.ID)
			if _, err := findKnowledgeNodeBySlug(db, input.OwnerID, taskSlug); errors.Is(err, ErrNotFound) {
				result.NodeSummary.Created++
				result.Actions = append(result.Actions, KnowledgeSyncStepAction{
					Action:   "create_node",
					NodeType: inferKnowledgeNodeTypeFromTask(item.Task.TaskType),
					Slug:     taskSlug,
					Source:   "learning_task",
					SourceID: item.Task.ID,
					GoalID:   input.GoalID,
					PlanID:   item.Plan.ID,
					TaskID:   item.Task.ID,
				})
			} else if err != nil {
				return err
			} else {
				result.NodeSummary.Updated++
			}

			if scope.Plans {
				result.EdgeSummary.Created++
				result.Actions = append(result.Actions, KnowledgeSyncStepAction{
					Action:   "upsert_edge",
					EdgeType: "supports_goal",
					Source:   "learning_task",
					SourceID: item.Task.ID,
					GoalID:   input.GoalID,
					PlanID:   item.Plan.ID,
					TaskID:   item.Task.ID,
				})
			}

			if scope.Resources {
				for _, resourceText := range ExtractKnowledgeTaskResources(stringPtrValue(item.Task.Description)) {
					slug := resourceNodeSlug(item.Task.ID, resourceText)
					if _, err := findKnowledgeNodeBySlug(db, input.OwnerID, slug); errors.Is(err, ErrNotFound) {
						result.NodeSummary.Created++
					} else if err != nil {
						return err
					} else {
						result.NodeSummary.Updated++
					}
					result.Actions = append(result.Actions, KnowledgeSyncStepAction{
						Action:   "upsert_resource",
						NodeType: "resource",
						Slug:     slug,
						Source:   "learning_task_resource",
						SourceID: item.Task.ID,
						GoalID:   input.GoalID,
						PlanID:   item.Plan.ID,
						TaskID:   item.Task.ID,
					})
					result.EdgeSummary.Created += 2
				}
			}
		}
	}
	return nil
}

func syncGoalNode(repo *KnowledgeNodeRepo, goal *model.LearningGoal, result *KnowledgeSyncResult) (*model.KnowledgeNode, error) {
	node := &model.KnowledgeNode{
		OwnerID:      goal.OwnerID,
		NodeType:     "goal",
		Name:         goal.Title,
		Slug:         fmt.Sprintf("goal-%d", goal.ID),
		Description:  goal.Description,
		Status:       "active",
		MasteryLevel: "unknown",
		Importance:   maxKnowledgeImportance(goal.Priority),
		Metadata: model.JSONMapToDatatypesJSON(map[string]any{
			"source":     "learning_goal",
			"sourceId":   goal.ID,
			"goalStatus": goal.Status,
			"syncSource": "graph_sync",
		}),
	}
	return syncNode(repo, node, result)
}

func syncTaskNode(repo *KnowledgeNodeRepo, goalID uint64, item knowledgeTaskWithPlan, result *KnowledgeSyncResult) (*model.KnowledgeNode, error) {
	node := &model.KnowledgeNode{
		OwnerID:      item.Task.OwnerID,
		NodeType:     inferKnowledgeNodeTypeFromTask(item.Task.TaskType),
		Name:         item.Task.Title,
		Slug:         fmt.Sprintf("plan-task-%d", item.Task.ID),
		Description:  item.Task.Description,
		Status:       "active",
		MasteryLevel: inferMasteryLevelFromTaskStatus(item.Task.Status),
		Importance:   maxKnowledgeImportance(item.Task.Priority),
		Metadata: model.JSONMapToDatatypesJSON(map[string]any{
			"source":        "learning_task",
			"sourceId":      item.Task.ID,
			"goalId":        goalID,
			"planId":        item.Plan.ID,
			"planStartDate": stringPtrValue(item.Plan.StartDate),
			"planEndDate":   stringPtrValue(item.Plan.EndDate),
			"taskSortOrder": item.Task.SortOrder,
			"taskStatus":    item.Task.Status,
			"taskType":      item.Task.TaskType,
			"dueDate":       stringPtrValue(item.Task.DueDate),
			"syncSource":    "graph_sync",
		}),
	}
	return syncNode(repo, node, result)
}

func syncTaskResources(
	nodeRepo *KnowledgeNodeRepo,
	edgeRepo *KnowledgeEdgeRepo,
	ownerID uint64,
	goalNode *model.KnowledgeNode,
	tasks []knowledgeTaskWithPlan,
	taskNodes map[uint64]*model.KnowledgeNode,
	result *KnowledgeSyncResult,
) error {
	for _, item := range tasks {
		taskNode := taskNodes[item.Task.ID]
		if taskNode == nil {
			var err error
			taskNode, err = syncTaskNode(nodeRepo, goalNodeSourceID(goalNode), item, result)
			if err != nil {
				return err
			}
		}
		for _, resourceText := range ExtractKnowledgeTaskResources(stringPtrValue(item.Task.Description)) {
			resourceNode, err := syncNode(nodeRepo, &model.KnowledgeNode{
				OwnerID:      ownerID,
				NodeType:     "resource",
				Name:         resourceText,
				Slug:         resourceNodeSlug(item.Task.ID, resourceText),
				Description:  stringPtr(resourceText),
				Status:       "active",
				MasteryLevel: "unknown",
				Importance:   maxKnowledgeImportance(item.Task.Priority),
				Metadata: model.JSONMapToDatatypesJSON(map[string]any{
					"source":        "learning_task_resource",
					"sourceId":      item.Task.ID,
					"goalId":        goalNodeSourceID(goalNode),
					"planId":        item.Plan.ID,
					"taskId":        item.Task.ID,
					"text":          resourceText,
					"extractedFrom": "learning_task.description",
					"syncSource":    "graph_sync",
				}),
			}, result)
			if err != nil {
				return err
			}
			meta := model.JSONMapToDatatypesJSON(map[string]any{
				"source":     "learning_task_resource",
				"sourceId":   item.Task.ID,
				"goalId":     goalNodeSourceID(goalNode),
				"planId":     item.Plan.ID,
				"taskId":     item.Task.ID,
				"syncSource": "graph_sync",
			})
			if _, err := syncEdge(edgeRepo, &model.KnowledgeEdge{
				OwnerID:      ownerID,
				SourceNodeID: taskNode.ID,
				TargetNodeID: resourceNode.ID,
				EdgeType:     "recommended_resource",
				Weight:       maxKnowledgeImportance(item.Task.Priority),
				Description:  stringPtr("任务描述中明确推荐的资料"),
				Metadata:     meta,
			}, result); err != nil {
				return err
			}
			if _, err := syncEdge(edgeRepo, &model.KnowledgeEdge{
				OwnerID:      ownerID,
				SourceNodeID: resourceNode.ID,
				TargetNodeID: goalNode.ID,
				EdgeType:     "recommended_resource",
				Weight:       maxKnowledgeImportance(item.Task.Priority),
				Description:  stringPtr("资料支撑当前学习目标"),
				Metadata:     meta,
			}, result); err != nil {
				return err
			}
		}
	}
	return nil
}

func syncAcceptedSuggestionNodes(
	db *gorm.DB,
	nodeRepo *KnowledgeNodeRepo,
	edgeRepo *KnowledgeEdgeRepo,
	ownerID uint64,
	goalNode *model.KnowledgeNode,
	suggestionType string,
	edgeType string,
	result *KnowledgeSyncResult,
) error {
	var suggestions []model.KnowledgeSuggestion
	if err := db.Where("owner_id = ? AND goal_id = ? AND suggestion_type = ? AND status = ?", ownerID, goalNodeSourceID(goalNode), suggestionType, "accepted").
		Order("id ASC").
		Find(&suggestions).Error; err != nil {
		return err
	}
	for i := range suggestions {
		name := suggestions[i].Title
		if parsedName := suggestionPayloadNodeName(suggestions[i].Payload); parsedName != "" {
			name = parsedName
		}
		node, err := syncNode(nodeRepo, &model.KnowledgeNode{
			OwnerID:      ownerID,
			NodeType:     suggestionType,
			Name:         name,
			Slug:         fmt.Sprintf("%s-suggestion-%d", suggestionType, suggestions[i].ID),
			Description:  suggestions[i].Description,
			Status:       "active",
			MasteryLevel: "unknown",
			Importance:   60,
			Metadata: model.JSONMapToDatatypesJSON(map[string]any{
				"source":         "knowledge_suggestion",
				"sourceId":       suggestions[i].ID,
				"suggestionType": suggestionType,
				"goalId":         goalNodeSourceID(goalNode),
				"syncSource":     "graph_sync",
			}),
		}, result)
		if err != nil {
			return err
		}
		if _, err := syncEdge(edgeRepo, &model.KnowledgeEdge{
			OwnerID:      ownerID,
			SourceNodeID: node.ID,
			TargetNodeID: goalNode.ID,
			EdgeType:     edgeType,
			Weight:       70,
			Description:  stringPtr("用户确认的 AI 教练上下文建议"),
			Metadata: model.JSONMapToDatatypesJSON(map[string]any{
				"source":     "knowledge_suggestion",
				"sourceId":   suggestions[i].ID,
				"goalId":     goalNodeSourceID(goalNode),
				"syncSource": "graph_sync",
			}),
		}, result); err != nil {
			return err
		}
	}
	return nil
}

func syncExistingGoalScopedNodes(db *gorm.DB, edgeRepo *KnowledgeEdgeRepo, ownerID uint64, goalNode *model.KnowledgeNode, nodeType, edgeType string, result *KnowledgeSyncResult) error {
	var nodes []model.KnowledgeNode
	if err := db.Where("owner_id = ? AND node_type = ?", ownerID, nodeType).Find(&nodes).Error; err != nil {
		return err
	}
	for i := range nodes {
		meta := knowledgeMetadataMap(nodes[i].Metadata)
		if !metadataSourceIDMatches(meta["goalId"], goalNodeSourceID(goalNode)) {
			continue
		}
		if _, err := syncEdge(edgeRepo, &model.KnowledgeEdge{
			OwnerID:      ownerID,
			SourceNodeID: nodes[i].ID,
			TargetNodeID: goalNode.ID,
			EdgeType:     edgeType,
			Weight:       maxKnowledgeImportance(nodes[i].Importance),
			Description:  stringPtr("图谱同步补齐的目标关系"),
			Metadata: model.JSONMapToDatatypesJSON(map[string]any{
				"source":     "graph_sync",
				"sourceId":   nodes[i].ID,
				"goalId":     goalNodeSourceID(goalNode),
				"syncSource": "graph_sync",
			}),
		}, result); err != nil {
			return err
		}
	}
	return nil
}

func syncNode(repo *KnowledgeNodeRepo, node *model.KnowledgeNode, result *KnowledgeSyncResult) (*model.KnowledgeNode, error) {
	saved, action, err := upsertKnowledgeNode(repo, node, true)
	if err != nil {
		return nil, err
	}
	switch action {
	case "created":
		result.NodeSummary.Created++
	case "updated":
		result.NodeSummary.Updated++
	default:
		result.NodeSummary.Skipped++
	}
	result.Actions = append(result.Actions, KnowledgeSyncStepAction{
		Action:   action + "_node",
		NodeType: node.NodeType,
		Slug:     node.Slug,
		Source:   metadataString(node.Metadata, "source"),
		SourceID: metadataUint(node.Metadata, "sourceId"),
		GoalID:   metadataUint(node.Metadata, "goalId"),
		PlanID:   metadataUint(node.Metadata, "planId"),
		TaskID:   metadataUint(node.Metadata, "taskId"),
	})
	return saved, nil
}

func syncEdge(repo *KnowledgeEdgeRepo, edge *model.KnowledgeEdge, result *KnowledgeSyncResult) (*model.KnowledgeEdge, error) {
	saved, action, err := upsertKnowledgeEdge(repo, edge, true)
	if err != nil {
		return nil, err
	}
	switch action {
	case "created":
		result.EdgeSummary.Created++
	case "updated":
		result.EdgeSummary.Updated++
	default:
		result.EdgeSummary.Skipped++
	}
	result.Actions = append(result.Actions, KnowledgeSyncStepAction{
		Action:   action + "_edge",
		EdgeType: edge.EdgeType,
		Source:   metadataString(edge.Metadata, "source"),
		SourceID: metadataUint(edge.Metadata, "sourceId"),
		GoalID:   metadataUint(edge.Metadata, "goalId"),
		PlanID:   metadataUint(edge.Metadata, "planId"),
		TaskID:   metadataUint(edge.Metadata, "taskId"),
	})
	return saved, nil
}

func checkKnowledgeIntegrity(db *gorm.DB, ownerID, goalID uint64) (*KnowledgeIntegrityResult, error) {
	goal, err := findLearningGoalForSync(db, ownerID, goalID)
	if err != nil {
		return nil, err
	}
	result := &KnowledgeIntegrityResult{
		Goal: KnowledgeIntegrityGoal{
			ID:    goal.ID,
			Title: goal.Title,
		},
		Issues: []KnowledgeIntegrityIssue{},
		SuggestedAction: KnowledgeSuggestedAction{
			Type:     "sync",
			Endpoint: "/api/private/learning/knowledge/sync",
			Body: KnowledgeSyncAction{
				GoalID: goal.ID,
				Scope:  []string{"plans", "weaknesses", "resources"},
				DryRun: false,
			},
		},
	}

	goalNode, err := findKnowledgeNodeBySlug(db, ownerID, fmt.Sprintf("goal-%d", goal.ID))
	if errors.Is(err, ErrNotFound) {
		result.Issues = append(result.Issues, knowledgeIssue("goal_node_missing", "error", "当前目标没有 goal 图谱节点", true, map[string]any{"goalId": goal.ID}))
	} else if err != nil {
		return nil, err
	} else {
		result.Goal.GraphNodeID = goalNode.ID
	}

	tasks, err := findKnowledgeSyncTasks(db, ownerID, goal.ID)
	if err != nil {
		return nil, err
	}
	for _, item := range tasks {
		taskNode, taskNodeErr := findKnowledgeNodeBySlug(db, ownerID, fmt.Sprintf("plan-task-%d", item.Task.ID))
		if errors.Is(taskNodeErr, ErrNotFound) {
			result.Issues = append(result.Issues, knowledgeIssue("plan_task_missing_supports_goal", "warning", "当前目标有计划任务，但缺少任务图谱节点", true, map[string]any{"goalId": goal.ID, "planId": item.Plan.ID, "taskId": item.Task.ID}))
		} else if taskNodeErr != nil {
			return nil, taskNodeErr
		} else if goalNode != nil {
			if _, err := findKnowledgeEdgeUnique(db, ownerID, taskNode.ID, goalNode.ID, "supports_goal"); errors.Is(err, ErrNotFound) {
				result.Issues = append(result.Issues, knowledgeIssue("plan_task_missing_supports_goal", "warning", "当前目标有计划任务，但缺少 supports_goal 关系", true, map[string]any{"goalId": goal.ID, "planId": item.Plan.ID, "taskId": item.Task.ID, "nodeId": taskNode.ID}))
			} else if err != nil {
				return nil, err
			}
		}

		for _, resourceText := range ExtractKnowledgeTaskResources(stringPtrValue(item.Task.Description)) {
			resourceNode, resourceErr := findKnowledgeNodeBySlug(db, ownerID, resourceNodeSlug(item.Task.ID, resourceText))
			if errors.Is(resourceErr, ErrNotFound) {
				result.Issues = append(result.Issues, knowledgeIssue("task_resource_text_not_synced", "warning", "任务描述中存在资料文本，但尚未同步为 resource 节点和 recommended_resource 关系", true, map[string]any{"goalId": goal.ID, "planId": item.Plan.ID, "taskId": item.Task.ID}))
				continue
			}
			if resourceErr != nil {
				return nil, resourceErr
			}
			if taskNodeErr == nil {
				if _, err := findKnowledgeEdgeUnique(db, ownerID, taskNode.ID, resourceNode.ID, "recommended_resource"); errors.Is(err, ErrNotFound) {
					result.Issues = append(result.Issues, knowledgeIssue("task_resource_text_not_synced", "warning", "任务资料节点缺少 task -> resource 推荐关系", true, map[string]any{"goalId": goal.ID, "planId": item.Plan.ID, "taskId": item.Task.ID, "nodeId": resourceNode.ID}))
				} else if err != nil {
					return nil, err
				}
			}
			if goalNode != nil {
				if _, err := findKnowledgeEdgeUnique(db, ownerID, resourceNode.ID, goalNode.ID, "recommended_resource"); errors.Is(err, ErrNotFound) {
					result.Issues = append(result.Issues, knowledgeIssue("task_resource_text_not_synced", "warning", "任务资料节点缺少 resource -> goal 推荐关系", true, map[string]any{"goalId": goal.ID, "planId": item.Plan.ID, "taskId": item.Task.ID, "nodeId": resourceNode.ID}))
				} else if err != nil {
					return nil, err
				}
			}
		}
	}

	if goalNode != nil {
		if err := appendAcceptedSuggestionIntegrityIssues(db, ownerID, goal.ID, goalNode.ID, "weakness", "has_weakness", "accepted_weakness_missing_edge", &result.Issues); err != nil {
			return nil, err
		}
		if err := appendAcceptedSuggestionIntegrityIssues(db, ownerID, goal.ID, goalNode.ID, "resource", "recommended_resource", "accepted_resource_missing_edge", &result.Issues); err != nil {
			return nil, err
		}
	}

	result.Summary = buildKnowledgeIntegritySummary(db, ownerID, goalNode, result.Issues)
	return result, nil
}

func appendAcceptedSuggestionIntegrityIssues(db *gorm.DB, ownerID, goalID, goalNodeID uint64, suggestionType, edgeType, issueType string, issues *[]KnowledgeIntegrityIssue) error {
	var suggestions []model.KnowledgeSuggestion
	if err := db.Where("owner_id = ? AND goal_id = ? AND suggestion_type = ? AND status = ?", ownerID, goalID, suggestionType, "accepted").Find(&suggestions).Error; err != nil {
		return err
	}
	for i := range suggestions {
		node, err := findKnowledgeNodeBySlug(db, ownerID, fmt.Sprintf("%s-suggestion-%d", suggestionType, suggestions[i].ID))
		if errors.Is(err, ErrNotFound) {
			*issues = append(*issues, knowledgeIssue(issueType, "warning", "已确认建议尚未同步为正式图谱节点", true, map[string]any{"goalId": goalID, "suggestionId": suggestions[i].ID}))
			continue
		}
		if err != nil {
			return err
		}
		if _, err := findKnowledgeEdgeUnique(db, ownerID, node.ID, goalNodeID, edgeType); errors.Is(err, ErrNotFound) {
			*issues = append(*issues, knowledgeIssue(issueType, "warning", "已确认建议缺少目标图谱关系", true, map[string]any{"goalId": goalID, "suggestionId": suggestions[i].ID, "nodeId": node.ID}))
		} else if err != nil {
			return err
		}
	}
	return nil
}

func buildKnowledgeIntegritySummary(db *gorm.DB, ownerID uint64, goalNode *model.KnowledgeNode, issues []KnowledgeIntegrityIssue) KnowledgeIntegritySummary {
	summary := KnowledgeIntegritySummary{}
	if goalNode != nil {
		nodeIDs := map[uint64]bool{goalNode.ID: true}
		edges, _ := NewKnowledgeEdgeRepo(db).FindAllByOwnerID(ownerID, "", 0, goalNode.ID)
		for i := range edges {
			nodeIDs[edges[i].SourceNodeID] = true
		}
		summary.NodeCount = len(nodeIDs)
		summary.EdgeCount = len(edges)
	}
	for _, issue := range issues {
		if issue.Repairable {
			summary.RepairableIssueCount++
		}
		if issue.Severity == "error" {
			summary.BlockingIssueCount++
		}
	}
	return summary
}

func knowledgeIssue(issueType, severity, message string, repairable bool, evidence map[string]any) KnowledgeIntegrityIssue {
	return KnowledgeIntegrityIssue{
		Type:       issueType,
		Severity:   severity,
		Message:    message,
		Repairable: repairable,
		Evidence:   evidence,
	}
}

func findLearningGoalForSync(db *gorm.DB, ownerID, goalID uint64) (*model.LearningGoal, error) {
	var goal model.LearningGoal
	err := db.Where("id = ? AND owner_id = ?", goalID, ownerID).First(&goal).Error
	if errors.Is(err, gorm.ErrRecordNotFound) {
		return nil, ErrNotFound
	}
	if err != nil {
		return nil, err
	}
	return &goal, nil
}

func findKnowledgeSyncTasks(db *gorm.DB, ownerID, goalID uint64) ([]knowledgeTaskWithPlan, error) {
	var plans []model.LearningPlan
	if err := db.Where("owner_id = ? AND goal_id = ? AND status <> ?", ownerID, goalID, "archived").
		Order("start_date ASC, id ASC").
		Find(&plans).Error; err != nil {
		return nil, err
	}
	items := make([]knowledgeTaskWithPlan, 0)
	for i := range plans {
		var tasks []model.LearningTask
		if err := db.Where("owner_id = ? AND plan_id = ?", ownerID, plans[i].ID).
			Order("sort_order ASC, due_date ASC, id ASC").
			Find(&tasks).Error; err != nil {
			return nil, err
		}
		for j := range tasks {
			items = append(items, knowledgeTaskWithPlan{Task: tasks[j], Plan: plans[i]})
		}
	}
	return items, nil
}

func findKnowledgeNodeBySlug(db *gorm.DB, ownerID uint64, slug string) (*model.KnowledgeNode, error) {
	var node model.KnowledgeNode
	err := db.Where("owner_id = ? AND slug = ?", ownerID, slug).First(&node).Error
	if errors.Is(err, gorm.ErrRecordNotFound) {
		return nil, ErrNotFound
	}
	if err != nil {
		return nil, err
	}
	return &node, nil
}

func findKnowledgeEdgeUnique(db *gorm.DB, ownerID, sourceNodeID, targetNodeID uint64, edgeType string) (*model.KnowledgeEdge, error) {
	var edge model.KnowledgeEdge
	err := db.Where("owner_id = ? AND source_node_id = ? AND target_node_id = ? AND edge_type = ?", ownerID, sourceNodeID, targetNodeID, edgeType).First(&edge).Error
	if errors.Is(err, gorm.ErrRecordNotFound) {
		return nil, ErrNotFound
	}
	if err != nil {
		return nil, err
	}
	return &edge, nil
}

func normalizeKnowledgeSyncScope(scope []string) (knowledgeSyncScope, error) {
	if len(scope) == 0 {
		return knowledgeSyncScope{Plans: true, Weaknesses: true, Resources: true, Values: []string{"plans", "weaknesses", "resources"}}, nil
	}
	out := knowledgeSyncScope{Values: []string{}}
	seen := map[string]bool{}
	for _, item := range scope {
		value := strings.TrimSpace(strings.ToLower(item))
		if value == "" || seen[value] {
			continue
		}
		switch value {
		case "plans":
			out.Plans = true
		case "weaknesses":
			out.Weaknesses = true
		case "resources":
			out.Resources = true
		default:
			return out, ErrInvalidKnowledgeSyncInput
		}
		seen[value] = true
		out.Values = append(out.Values, value)
	}
	if len(out.Values) == 0 {
		return out, ErrInvalidKnowledgeSyncInput
	}
	return out, nil
}

func ExtractKnowledgeTaskResources(description string) []string {
	prefixes := []string{"资料：", "参考资料：", "资源：", "recommendedResources:"}
	found := make([]string, 0)
	for _, line := range strings.Split(description, "\n") {
		for _, prefix := range prefixes {
			index := strings.Index(line, prefix)
			if index < 0 {
				continue
			}
			raw := line[index+len(prefix):]
			for _, part := range splitResourceText(raw) {
				trimmed := strings.TrimSpace(strings.Trim(part, "[]\"' "))
				if trimmed != "" {
					found = append(found, trimmed)
				}
			}
		}
	}
	return uniqueStrings(found)
}

func splitResourceText(value string) []string {
	replacer := strings.NewReplacer("；", "\n", ";", "\n", "，", "\n", ",", "\n", "、", "\n")
	return strings.Split(replacer.Replace(value), "\n")
}

func resourceNodeSlug(taskID uint64, resourceText string) string {
	sum := sha1.Sum([]byte(strings.TrimSpace(resourceText)))
	return fmt.Sprintf("resource-task-%d-%s", taskID, hex.EncodeToString(sum[:])[:8])
}

func uniqueStrings(values []string) []string {
	seen := map[string]bool{}
	out := make([]string, 0, len(values))
	for _, value := range values {
		if seen[value] {
			continue
		}
		seen[value] = true
		out = append(out, value)
	}
	sort.Strings(out)
	return out
}

func knowledgeMetadataMap(data datatypes.JSON) map[string]any {
	if len(data) == 0 {
		return map[string]any{}
	}
	var out map[string]any
	if err := json.Unmarshal(data, &out); err != nil || out == nil {
		return map[string]any{}
	}
	return out
}

func metadataString(data datatypes.JSON, key string) string {
	value, _ := knowledgeMetadataMap(data)[key].(string)
	return value
}

func metadataUint(data datatypes.JSON, key string) uint64 {
	value := knowledgeMetadataMap(data)[key]
	switch v := value.(type) {
	case float64:
		return uint64(v)
	case uint64:
		return v
	case int:
		return uint64(v)
	default:
		return 0
	}
}

func goalNodeSourceID(goalNode *model.KnowledgeNode) uint64 {
	if goalNode == nil {
		return 0
	}
	return metadataUint(goalNode.Metadata, "sourceId")
}

func suggestionPayloadNodeName(payload datatypes.JSON) string {
	var data map[string]any
	if err := json.Unmarshal(payload, &data); err != nil {
		return ""
	}
	target, ok := data["targetNode"].(map[string]any)
	if !ok {
		return ""
	}
	name, _ := target["name"].(string)
	return strings.TrimSpace(name)
}

func stringPtr(value string) *string {
	out := value
	return &out
}

func stringPtrValue(value *string) string {
	if value == nil {
		return ""
	}
	return *value
}
