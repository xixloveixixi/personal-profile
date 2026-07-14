package handler

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"io"
	"net/http"
	"strconv"
	"strings"
	"time"

	"github.com/gin-gonic/gin"

	"github.com/jiangyixi/personal-profile/backend/internal/model"
	"github.com/jiangyixi/personal-profile/backend/internal/repository"
)

type knowledgeSuggestionDTO struct {
	ID                   uint64         `json:"id"`
	SuggestionType       string         `json:"suggestionType"`
	Status               string         `json:"status"`
	GoalID               *uint64        `json:"goalId"`
	SourceConversationID *uint64        `json:"sourceConversationId"`
	SourceMessageID      *uint64        `json:"sourceMessageId"`
	Title                string         `json:"title"`
	Description          *string        `json:"description"`
	Payload              map[string]any `json:"payload"`
	Reason               *string        `json:"reason"`
	CreatedAt            string         `json:"createdAt"`
	UpdatedAt            string         `json:"updatedAt"`
	ResolvedAt           *string        `json:"resolvedAt"`
}

type knowledgeSuggestionReq struct {
	SuggestionType       string         `json:"suggestionType"`
	GoalID               *uint64        `json:"goalId"`
	SourceConversationID *uint64        `json:"sourceConversationId"`
	SourceMessageID      *uint64        `json:"sourceMessageId"`
	Title                string         `json:"title"`
	Description          *string        `json:"description"`
	Payload              map[string]any `json:"payload"`
	Reason               *string        `json:"reason"`
}

type acceptKnowledgeSuggestionReq struct {
	EditedPayload map[string]any `json:"editedPayload"`
	Note          string         `json:"note"`
}

type rejectKnowledgeSuggestionReq struct {
	Reason string `json:"reason"`
}

type knowledgeSuggestionNodePayload struct {
	TargetNode struct {
		Type        string         `json:"type"`
		Name        string         `json:"name"`
		Description *string        `json:"description"`
		Metadata    map[string]any `json:"metadata"`
	} `json:"targetNode"`
	Edge struct {
		Type   string `json:"type"`
		GoalID uint64 `json:"goalId"`
	} `json:"edge"`
}

type knowledgeSuggestionEdgePayload struct {
	SourceNodeID uint64         `json:"sourceNodeId"`
	TargetNodeID uint64         `json:"targetNodeId"`
	EdgeType     string         `json:"edgeType"`
	Weight       int            `json:"weight"`
	Description  *string        `json:"description"`
	Metadata     map[string]any `json:"metadata"`
}

type knowledgeSuggestionProfileUpdatePayload struct {
	Target     string         `json:"target"`
	UpdateType string         `json:"updateType"`
	Patch      map[string]any `json:"patch"`
}

type knowledgeSuggestionGoalPayload struct {
	Title       string  `json:"title"`
	Description *string `json:"description"`
	GoalType    string  `json:"goalType"`
	Priority    int     `json:"priority"`
	Deadline    *string `json:"deadline"`
	Status      string  `json:"status"`
}

type knowledgeSuggestionGoalUpdatePayload struct {
	Target     string                         `json:"target"`
	UpdateType string                         `json:"updateType"`
	Goal       knowledgeSuggestionGoalPayload `json:"goal"`
}

type knowledgeSuggestionPlanPayload struct {
	GoalID      *uint64 `json:"goalId"`
	Title       string  `json:"title"`
	Description *string `json:"description"`
	Source      string  `json:"source"`
	Status      string  `json:"status"`
	StartDate   *string `json:"startDate"`
	EndDate     *string `json:"endDate"`
}

type knowledgeSuggestionPlanTaskPayload struct {
	Title            string  `json:"title"`
	Description      *string `json:"description"`
	TaskType         string  `json:"taskType"`
	Status           string  `json:"status"`
	Priority         int     `json:"priority"`
	EstimatedMinutes int     `json:"estimatedMinutes"`
	DueDate          *string `json:"dueDate"`
	SortOrder        int     `json:"sortOrder"`
}

type knowledgeSuggestionPlanUpdatePayload struct {
	Target     string                               `json:"target"`
	UpdateType string                               `json:"updateType"`
	Plan       knowledgeSuggestionPlanPayload       `json:"plan"`
	Tasks      []knowledgeSuggestionPlanTaskPayload `json:"tasks"`
}

type legacyKnowledgeSuggestionProfilePayload struct {
	TargetNode struct {
		Type string `json:"type"`
		Name string `json:"name"`
	} `json:"targetNode"`
	Edge struct {
		Type        string `json:"type"`
		Description string `json:"description"`
	} `json:"edge"`
}

var allowedProfileUpdateFields = map[string]bool{
	"targetRole":         true,
	"backgroundSummary":  true,
	"skillSummary":       true,
	"weaknessSummary":    true,
	"learningPreference": true,
	"resumeSnapshot":     true,
}

var allowedGoalUpdateFields = map[string]bool{
	"title":       true,
	"description": true,
	"goalType":    true,
	"priority":    true,
	"deadline":    true,
	"status":      true,
}

var allowedPlanUpdateFields = map[string]bool{
	"goalId":      true,
	"title":       true,
	"description": true,
	"source":      true,
	"status":      true,
	"startDate":   true,
	"endDate":     true,
}

var allowedPlanTaskUpdateFields = map[string]bool{
	"title":            true,
	"description":      true,
	"taskType":         true,
	"status":           true,
	"priority":         true,
	"estimatedMinutes": true,
	"dueDate":          true,
	"sortOrder":        true,
}

func toKnowledgeSuggestionDTO(suggestion *model.KnowledgeSuggestion) knowledgeSuggestionDTO {
	var resolvedAt *string
	if suggestion.ResolvedAt != nil {
		value := suggestion.ResolvedAt.Format("2006-01-02T15:04:05Z07:00")
		resolvedAt = &value
	}
	return knowledgeSuggestionDTO{
		ID:                   suggestion.ID,
		SuggestionType:       suggestion.SuggestionType,
		Status:               suggestion.Status,
		GoalID:               suggestion.GoalID,
		SourceConversationID: suggestion.SourceConversationID,
		SourceMessageID:      suggestion.SourceMessageID,
		Title:                suggestion.Title,
		Description:          suggestion.Description,
		Payload:              toKnowledgeMetadataMap(suggestion.Payload),
		Reason:               suggestion.Reason,
		CreatedAt:            suggestion.CreatedAt.Format("2006-01-02T15:04:05Z07:00"),
		UpdatedAt:            suggestion.UpdatedAt.Format("2006-01-02T15:04:05Z07:00"),
		ResolvedAt:           resolvedAt,
	}
}

func (h *KnowledgeGraphHandler) GetSuggestions(c *gin.Context) {
	status := strings.TrimSpace(c.DefaultQuery("status", "pending"))
	if status != "" && !validKnowledgeSuggestionStatuses[status] {
		Fail(c, http.StatusBadRequest, 40001, "status 非法")
		return
	}
	suggestionType := strings.TrimSpace(c.Query("suggestionType"))
	if suggestionType != "" && !validKnowledgeSuggestionTypes[suggestionType] {
		Fail(c, http.StatusBadRequest, 40001, "suggestionType 非法")
		return
	}
	goalID, _ := strconv.ParseUint(c.Query("goalId"), 10, 64)
	conversationID, _ := strconv.ParseUint(c.Query("conversationId"), 10, 64)

	suggestions, err := h.suggestionRepo.FindAllByOwnerID(getOwnerIDFromContext(c), repository.KnowledgeSuggestionFilters{
		Status:         status,
		SuggestionType: suggestionType,
		GoalID:         goalID,
		ConversationID: conversationID,
	})
	if err != nil {
		Fail(c, http.StatusInternalServerError, 50000, "查询失败")
		return
	}

	list := make([]knowledgeSuggestionDTO, len(suggestions))
	for i := range suggestions {
		list[i] = toKnowledgeSuggestionDTO(&suggestions[i])
	}
	OK(c, list)
}

func (h *KnowledgeGraphHandler) CreateSuggestion(c *gin.Context) {
	var req knowledgeSuggestionReq
	if err := c.ShouldBindJSON(&req); err != nil {
		Fail(c, http.StatusBadRequest, 40001, "参数错误")
		return
	}

	suggestion, message := h.buildKnowledgeSuggestionForCreate(getOwnerIDFromContext(c), &req)
	if message != "" {
		Fail(c, http.StatusBadRequest, 40001, message)
		return
	}

	if _, err := h.suggestionRepo.FindByDedupeKey(suggestion.OwnerID, suggestion.DedupeKey); err == nil {
		Fail(c, http.StatusBadRequest, 40001, "相同建议已存在")
		return
	} else if !errors.Is(err, repository.ErrNotFound) {
		Fail(c, http.StatusInternalServerError, 50000, "查询失败")
		return
	}

	if err := h.suggestionRepo.Create(suggestion); err != nil {
		Fail(c, http.StatusInternalServerError, 50000, "创建失败")
		return
	}
	OK(c, toKnowledgeSuggestionDTO(suggestion))
}

func (h *KnowledgeGraphHandler) AcceptSuggestion(c *gin.Context) {
	id, err := strconv.ParseUint(c.Param("id"), 10, 64)
	if err != nil {
		Fail(c, http.StatusBadRequest, 40001, "id 格式错误")
		return
	}

	var req acceptKnowledgeSuggestionReq
	if err := c.ShouldBindJSON(&req); err != nil && !errors.Is(err, io.EOF) {
		Fail(c, http.StatusBadRequest, 40001, "参数错误")
		return
	}

	ownerID := getOwnerIDFromContext(c)
	suggestion, err := h.suggestionRepo.FindByIDAndOwnerID(id, ownerID)
	if errors.Is(err, repository.ErrNotFound) {
		Fail(c, http.StatusNotFound, 40400, "建议不存在")
		return
	}
	if err != nil {
		Fail(c, http.StatusInternalServerError, 50000, "查询失败")
		return
	}
	if suggestion.Status != "pending" {
		Fail(c, http.StatusBadRequest, 40001, "建议状态不是待确认")
		return
	}

	payload := req.EditedPayload
	if payload == nil {
		payload = toKnowledgeMetadataMap(suggestion.Payload)
	}
	var result *repository.KnowledgeSuggestionApplyResult

	switch suggestion.SuggestionType {
	case "weakness", "resource":
		input, message := h.buildNodeSuggestionApplyInput(ownerID, id, suggestion, payload, strings.TrimSpace(req.Note))
		if message != "" {
			Fail(c, http.StatusBadRequest, 40001, message)
			return
		}
		result, err = h.suggestionRepo.AcceptNodeSuggestion(input)
	case "edge":
		input, message := buildEdgeSuggestionApplyInput(ownerID, id, payload, strings.TrimSpace(req.Note))
		if message != "" {
			Fail(c, http.StatusBadRequest, 40001, message)
			return
		}
		result, err = h.suggestionRepo.AcceptEdgeSuggestion(input)
	case "context_update":
		input, message := buildProfileUpdateSuggestionApplyInput(ownerID, id, payload, strings.TrimSpace(req.Note))
		if message != "" {
			Fail(c, http.StatusBadRequest, 40001, message)
			return
		}
		result, err = h.suggestionRepo.AcceptProfileUpdateSuggestion(input)
	case "goal_update":
		input, message := buildGoalUpdateSuggestionApplyInput(ownerID, id, suggestion, payload, strings.TrimSpace(req.Note))
		if message != "" {
			Fail(c, http.StatusBadRequest, 40001, message)
			return
		}
		result, err = h.suggestionRepo.AcceptGoalUpdateSuggestion(input)
	case "plan_update":
		input, message := h.buildPlanUpdateSuggestionApplyInput(ownerID, id, suggestion, payload, strings.TrimSpace(req.Note))
		if message != "" {
			Fail(c, http.StatusBadRequest, 40001, message)
			return
		}
		result, err = h.suggestionRepo.AcceptPlanUpdateSuggestion(input)
	default:
		Fail(c, http.StatusBadRequest, 40001, "suggestionType 非法")
		return
	}

	if errors.Is(err, repository.ErrInvalidSuggestionStatus) {
		Fail(c, http.StatusBadRequest, 40001, "建议状态不是待确认")
		return
	}
	if errors.Is(err, repository.ErrInvalidSuggestionPayload) {
		Fail(c, http.StatusBadRequest, 40001, "建议内容无法转换为正式上下文")
		return
	}
	if errors.Is(err, repository.ErrKnowledgeGoalNodeNotSynced) {
		Fail(c, http.StatusBadRequest, 40001, "目标尚未同步到 AI 教练上下文，请先同步现有学习数据")
		return
	}
	if errors.Is(err, repository.ErrDuplicateKnowledgeContext) {
		Fail(c, http.StatusBadRequest, 40001, "相同上下文关联已存在")
		return
	}
	if errors.Is(err, repository.ErrNotFound) {
		Fail(c, http.StatusNotFound, 40400, "建议不存在")
		return
	}
	if err != nil {
		Fail(c, http.StatusInternalServerError, 50000, "确认失败")
		return
	}

	nodeDTOs := make([]knowledgeNodeDTO, len(result.Nodes))
	for i := range result.Nodes {
		nodeDTOs[i] = toKnowledgeNodeDTO(&result.Nodes[i])
	}
	edgeDTOs := make([]knowledgeEdgeDTO, len(result.Edges))
	for i := range result.Edges {
		edgeDTOs[i] = toKnowledgeEdgeDTO(&result.Edges[i])
	}
	var goalDTO any
	if result.Goal != nil {
		goalDTO = toLearningGoalDTO(result.Goal)
	}
	var planDTO any
	if result.Plan != nil {
		planDTO = toLearningPlanDTO(result.Plan)
	}
	taskDTOs := make([]learningTaskDTO, len(result.Tasks))
	for i := range result.Tasks {
		taskDTOs[i] = toLearningTaskDTO(&result.Tasks[i])
	}
	resolvedAt := ""
	if result.Suggestion.ResolvedAt != nil {
		resolvedAt = result.Suggestion.ResolvedAt.Format("2006-01-02T15:04:05Z07:00")
	}
	OK(c, gin.H{
		"id":         result.Suggestion.ID,
		"status":     result.Suggestion.Status,
		"resolvedAt": resolvedAt,
		"applied": gin.H{
			"nodes":          nodeDTOs,
			"edges":          edgeDTOs,
			"profileUpdates": result.ProfileUpdates,
			"goal":           goalDTO,
			"plan":           planDTO,
			"tasks":          taskDTOs,
			"sync":           result.Sync,
		},
	})
}

func (h *KnowledgeGraphHandler) RejectSuggestion(c *gin.Context) {
	id, err := strconv.ParseUint(c.Param("id"), 10, 64)
	if err != nil {
		Fail(c, http.StatusBadRequest, 40001, "id 格式错误")
		return
	}
	var req rejectKnowledgeSuggestionReq
	if err := c.ShouldBindJSON(&req); err != nil && !errors.Is(err, io.EOF) {
		Fail(c, http.StatusBadRequest, 40001, "参数错误")
		return
	}
	suggestion, err := h.suggestionRepo.Reject(getOwnerIDFromContext(c), id, strings.TrimSpace(req.Reason))
	if errors.Is(err, repository.ErrInvalidSuggestionStatus) {
		Fail(c, http.StatusBadRequest, 40001, "建议状态不是待确认")
		return
	}
	if errors.Is(err, repository.ErrNotFound) {
		Fail(c, http.StatusNotFound, 40400, "建议不存在")
		return
	}
	if err != nil {
		Fail(c, http.StatusInternalServerError, 50000, "忽略失败")
		return
	}

	resolvedAt := ""
	if suggestion.ResolvedAt != nil {
		resolvedAt = suggestion.ResolvedAt.Format("2006-01-02T15:04:05Z07:00")
	}
	OK(c, gin.H{
		"id":         suggestion.ID,
		"status":     suggestion.Status,
		"resolvedAt": resolvedAt,
	})
}

func (h *KnowledgeGraphHandler) buildKnowledgeSuggestionForCreate(ownerID uint64, req *knowledgeSuggestionReq) (*model.KnowledgeSuggestion, string) {
	suggestionType := strings.TrimSpace(req.SuggestionType)
	if !validKnowledgeSuggestionTypes[suggestionType] {
		return nil, "suggestionType 非法"
	}
	title := strings.TrimSpace(req.Title)
	if title == "" {
		return nil, "title 不能为空"
	}
	if len([]rune(title)) > 128 {
		return nil, "title 长度不能超过 128"
	}
	if len(req.Payload) == 0 {
		return nil, "payload 不能为空"
	}
	storedGoalID := req.GoalID
	if suggestionType == "context_update" {
		if _, message := parseStrictProfileUpdatePayload(req.Payload); message != "" {
			return nil, message
		}
	}
	if suggestionType == "goal_update" {
		if _, message := parseGoalUpdatePayload(req.Payload); message != "" {
			return nil, message
		}
	}
	if suggestionType == "plan_update" {
		if parsed, message := parsePlanUpdatePayload(req.Payload); message != "" {
			return nil, message
		} else if storedGoalID != nil && parsed.Plan.GoalID != nil && *storedGoalID > 0 && *parsed.Plan.GoalID > 0 && *storedGoalID != *parsed.Plan.GoalID {
			return nil, "goalId 与 plan.goalId 不一致"
		} else if message := h.validatePlanUpdateGoalOwner(ownerID, parsed.Plan.GoalID); message != "" {
			return nil, message
		} else if (storedGoalID == nil || *storedGoalID == 0) && parsed.Plan.GoalID != nil && *parsed.Plan.GoalID > 0 {
			storedGoalID = parsed.Plan.GoalID
		}
	}
	if storedGoalID != nil && *storedGoalID > 0 {
		goal, err := h.goalRepo.FindByID(*storedGoalID)
		if errors.Is(err, repository.ErrNotFound) || err != nil || goal.OwnerID != ownerID {
			return nil, "目标不存在"
		}
	}

	dedupeKey, err := buildKnowledgeSuggestionDedupeKey(ownerID, storedGoalID, suggestionType, req.Payload)
	if err != nil {
		return nil, "payload 非法"
	}
	return &model.KnowledgeSuggestion{
		OwnerID:              ownerID,
		SuggestionType:       suggestionType,
		Status:               "pending",
		GoalID:               normalizeOptionalUint(storedGoalID),
		SourceConversationID: normalizeOptionalUint(req.SourceConversationID),
		SourceMessageID:      normalizeOptionalUint(req.SourceMessageID),
		Title:                title,
		Description:          normalizeOptionalText(req.Description),
		Payload:              model.JSONMapToDatatypesJSON(req.Payload),
		Reason:               normalizeOptionalText(req.Reason),
		DedupeKey:            dedupeKey,
	}, ""
}

func buildProfileUpdateSuggestionApplyInput(
	ownerID uint64,
	suggestionID uint64,
	payload map[string]any,
	note string,
) (repository.KnowledgeSuggestionProfileUpdateApply, string) {
	patch, appliedPayload, message := parseProfileUpdatePayloadForAccept(payload)
	if message != "" {
		return repository.KnowledgeSuggestionProfileUpdateApply{}, message
	}
	return repository.KnowledgeSuggestionProfileUpdateApply{
		OwnerID:        ownerID,
		SuggestionID:   suggestionID,
		Patch:          patch,
		Note:           note,
		AppliedPayload: appliedPayload,
	}, ""
}

func buildGoalUpdateSuggestionApplyInput(
	ownerID uint64,
	suggestionID uint64,
	suggestion *model.KnowledgeSuggestion,
	payload map[string]any,
	note string,
) (repository.KnowledgeSuggestionGoalUpdateApply, string) {
	parsed, message := parseGoalUpdatePayload(payload)
	if message != "" {
		return repository.KnowledgeSuggestionGoalUpdateApply{}, message
	}

	goalID := uint64(0)
	if suggestion.GoalID != nil {
		goalID = *suggestion.GoalID
	}
	return repository.KnowledgeSuggestionGoalUpdateApply{
		OwnerID:        ownerID,
		SuggestionID:   suggestionID,
		GoalID:         goalID,
		Title:          strings.TrimSpace(parsed.Goal.Title),
		Description:    normalizeOptionalText(parsed.Goal.Description),
		GoalType:       strings.TrimSpace(parsed.Goal.GoalType),
		Priority:       parsed.Goal.Priority,
		Deadline:       normalizeOptionalDateText(parsed.Goal.Deadline),
		Status:         strings.TrimSpace(parsed.Goal.Status),
		Note:           note,
		AppliedPayload: payload,
	}, ""
}

func (h *KnowledgeGraphHandler) buildPlanUpdateSuggestionApplyInput(
	ownerID uint64,
	suggestionID uint64,
	suggestion *model.KnowledgeSuggestion,
	payload map[string]any,
	note string,
) (repository.KnowledgeSuggestionPlanUpdateApply, string) {
	parsed, message := parsePlanUpdatePayload(payload)
	if message != "" {
		return repository.KnowledgeSuggestionPlanUpdateApply{}, message
	}
	goalID := parsed.Plan.GoalID
	if suggestion.GoalID != nil && *suggestion.GoalID > 0 {
		if goalID != nil && *goalID > 0 && *goalID != *suggestion.GoalID {
			return repository.KnowledgeSuggestionPlanUpdateApply{}, "goalId 与 plan.goalId 不一致"
		}
		goalID = suggestion.GoalID
	}
	if message := h.validatePlanUpdateGoalOwner(ownerID, goalID); message != "" {
		return repository.KnowledgeSuggestionPlanUpdateApply{}, message
	}

	tasks := make([]repository.KnowledgeSuggestionPlanTaskApply, 0, len(parsed.Tasks))
	for _, item := range parsed.Tasks {
		tasks = append(tasks, repository.KnowledgeSuggestionPlanTaskApply{
			Title:            strings.TrimSpace(item.Title),
			Description:      normalizeOptionalText(item.Description),
			TaskType:         strings.TrimSpace(item.TaskType),
			Status:           strings.TrimSpace(item.Status),
			Priority:         item.Priority,
			EstimatedMinutes: item.EstimatedMinutes,
			DueDate:          normalizeOptionalDateText(item.DueDate),
			SortOrder:        item.SortOrder,
		})
	}

	return repository.KnowledgeSuggestionPlanUpdateApply{
		OwnerID:        ownerID,
		SuggestionID:   suggestionID,
		GoalID:         normalizeOptionalUint(goalID),
		Title:          strings.TrimSpace(parsed.Plan.Title),
		Description:    normalizeOptionalText(parsed.Plan.Description),
		Source:         strings.TrimSpace(parsed.Plan.Source),
		Status:         strings.TrimSpace(parsed.Plan.Status),
		StartDate:      normalizeOptionalDateText(parsed.Plan.StartDate),
		EndDate:        normalizeOptionalDateText(parsed.Plan.EndDate),
		Tasks:          tasks,
		Note:           note,
		AppliedPayload: payload,
	}, ""
}

func parseGoalUpdatePayload(payload map[string]any) (knowledgeSuggestionGoalUpdatePayload, string) {
	var parsed knowledgeSuggestionGoalUpdatePayload
	if message := decodePayloadMap(payload, &parsed); message != "" {
		return parsed, message
	}
	if message := rejectUnknownFields(payload, map[string]bool{
		"target": true, "updateType": true, "goal": true,
	}, "goal_update"); message != "" {
		return parsed, message
	}
	goalMap, message := nestedObject(payload, "goal", "goal_update.goal")
	if message != "" {
		return parsed, message
	}
	if message := rejectUnknownFields(goalMap, allowedGoalUpdateFields, "goal_update.goal"); message != "" {
		return parsed, message
	}
	if strings.TrimSpace(parsed.Target) != "learning_goal" {
		return parsed, "goal_update.target 只支持 learning_goal"
	}
	if strings.TrimSpace(parsed.UpdateType) != "goal_update" {
		return parsed, "goal_update.updateType 只支持 goal_update"
	}
	if strings.TrimSpace(parsed.Goal.Title) == "" {
		return parsed, "goal_update.goal.title 不能为空"
	}
	if len([]rune(strings.TrimSpace(parsed.Goal.Title))) > 128 {
		return parsed, "goal_update.goal.title 长度不能超过 128"
	}
	if message := validateOptionalDateText(parsed.Goal.Deadline, "goal_update.goal.deadline"); message != "" {
		return parsed, message
	}
	return parsed, ""
}

func parsePlanUpdatePayload(payload map[string]any) (knowledgeSuggestionPlanUpdatePayload, string) {
	var parsed knowledgeSuggestionPlanUpdatePayload
	if message := decodePayloadMap(payload, &parsed); message != "" {
		return parsed, message
	}
	if message := rejectUnknownFields(payload, map[string]bool{
		"target": true, "updateType": true, "plan": true, "tasks": true,
	}, "plan_update"); message != "" {
		return parsed, message
	}
	planMap, message := nestedObject(payload, "plan", "plan_update.plan")
	if message != "" {
		return parsed, message
	}
	if message := rejectUnknownFields(planMap, allowedPlanUpdateFields, "plan_update.plan"); message != "" {
		return parsed, message
	}
	if message := rejectUnknownTaskFields(payload); message != "" {
		return parsed, message
	}
	if strings.TrimSpace(parsed.Target) != "learning_plan" {
		return parsed, "plan_update.target 只支持 learning_plan"
	}
	if strings.TrimSpace(parsed.UpdateType) != "plan_update" {
		return parsed, "plan_update.updateType 只支持 plan_update"
	}
	if strings.TrimSpace(parsed.Plan.Title) == "" {
		return parsed, "plan_update.plan.title 不能为空"
	}
	if len([]rune(strings.TrimSpace(parsed.Plan.Title))) > 255 {
		return parsed, "plan_update.plan.title 长度不能超过 255"
	}
	if message := validateOptionalDateText(parsed.Plan.StartDate, "plan_update.plan.startDate"); message != "" {
		return parsed, message
	}
	if message := validateOptionalDateText(parsed.Plan.EndDate, "plan_update.plan.endDate"); message != "" {
		return parsed, message
	}
	for i := range parsed.Tasks {
		title := strings.TrimSpace(parsed.Tasks[i].Title)
		if title == "" {
			return parsed, "plan_update.tasks.title 不能为空"
		}
		if len([]rune(title)) > 255 {
			return parsed, "plan_update.tasks.title 长度不能超过 255"
		}
		if parsed.Tasks[i].EstimatedMinutes < 0 {
			return parsed, "plan_update.tasks.estimatedMinutes 不能为负数"
		}
		if message := validateOptionalDateText(parsed.Tasks[i].DueDate, "plan_update.tasks.dueDate"); message != "" {
			return parsed, message
		}
	}
	return parsed, ""
}

func (h *KnowledgeGraphHandler) validatePlanUpdateGoalOwner(ownerID uint64, goalID *uint64) string {
	if goalID == nil || *goalID == 0 {
		return ""
	}
	goal, err := h.goalRepo.FindByID(*goalID)
	if errors.Is(err, repository.ErrNotFound) || err != nil || goal.OwnerID != ownerID {
		return "目标不存在"
	}
	return ""
}

func rejectUnknownFields(payload map[string]any, allowed map[string]bool, prefix string) string {
	for field := range payload {
		if !allowed[field] {
			return prefix + " 包含非白名单字段"
		}
	}
	return ""
}

func nestedObject(payload map[string]any, field string, label string) (map[string]any, string) {
	value, ok := payload[field]
	if !ok {
		return nil, label + " 不能为空"
	}
	out, ok := value.(map[string]any)
	if !ok || out == nil {
		return nil, label + " 必须是对象"
	}
	return out, ""
}

func rejectUnknownTaskFields(payload map[string]any) string {
	rawTasks, ok := payload["tasks"]
	if !ok || rawTasks == nil {
		return ""
	}
	tasks, ok := rawTasks.([]any)
	if !ok {
		return "plan_update.tasks 必须是数组"
	}
	for _, rawTask := range tasks {
		task, ok := rawTask.(map[string]any)
		if !ok {
			return "plan_update.tasks 项必须是对象"
		}
		if message := rejectUnknownFields(task, allowedPlanTaskUpdateFields, "plan_update.tasks"); message != "" {
			return message
		}
	}
	return ""
}

func validateOptionalDateText(value *string, field string) string {
	if value == nil || strings.TrimSpace(*value) == "" {
		return ""
	}
	if _, err := time.Parse("2006-01-02", strings.TrimSpace(*value)); err != nil {
		return field + " 格式必须为 YYYY-MM-DD"
	}
	return ""
}

func normalizeOptionalDateText(value *string) *string {
	if message := validateOptionalDateText(value, "date"); message != "" {
		return nil
	}
	return normalizeOptionalText(value)
}

func parseProfileUpdatePayloadForAccept(payload map[string]any) (map[string]string, map[string]any, string) {
	patch, message := parseStrictProfileUpdatePayload(payload)
	if message == "" {
		return patch, payload, ""
	}

	legacyPatch, legacyMessage := parseLegacyProfileUpdatePayload(payload)
	if legacyMessage != "" {
		return nil, nil, message
	}
	return legacyPatch, normalizedProfileUpdatePayload(legacyPatch), ""
}

func parseStrictProfileUpdatePayload(payload map[string]any) (map[string]string, string) {
	var parsed knowledgeSuggestionProfileUpdatePayload
	if message := decodePayloadMap(payload, &parsed); message != "" {
		return nil, message
	}
	if strings.TrimSpace(parsed.Target) != "learning_profile" {
		return nil, "context_update.target 只支持 learning_profile"
	}
	if strings.TrimSpace(parsed.UpdateType) != "profile_update" {
		return nil, "context_update.updateType 只支持 profile_update"
	}
	if len(parsed.Patch) == 0 {
		return nil, "context_update.patch 不能为空"
	}

	patch := make(map[string]string, len(parsed.Patch))
	for field, rawValue := range parsed.Patch {
		if !allowedProfileUpdateFields[field] {
			return nil, "context_update.patch 包含非白名单字段"
		}
		value, ok := rawValue.(string)
		if !ok {
			return nil, "context_update.patch 字段值必须是字符串"
		}
		trimmed := strings.TrimSpace(value)
		if trimmed == "" {
			return nil, "context_update.patch 字段值不能为空"
		}
		patch[field] = trimmed
	}
	return patch, ""
}

func parseLegacyProfileUpdatePayload(payload map[string]any) (map[string]string, string) {
	var parsed legacyKnowledgeSuggestionProfilePayload
	if message := decodePayloadMap(payload, &parsed); message != "" {
		return nil, message
	}
	if strings.TrimSpace(parsed.TargetNode.Type) != "profile" {
		return nil, "legacy context_update.targetNode.type 只支持 profile"
	}

	description := strings.TrimSpace(parsed.Edge.Description)
	if description == "" {
		return nil, "legacy context_update.edge.description 不能为空"
	}

	switch strings.TrimSpace(parsed.Edge.Type) {
	case "has_preference":
		return map[string]string{"learningPreference": description}, ""
	case "has_attribute":
		patch := parseLegacyProfileAttributeDescription(description)
		if len(patch) == 0 {
			patch["backgroundSummary"] = description
		}
		return patch, ""
	default:
		return nil, "legacy context_update.edge.type 不支持"
	}
}

func parseLegacyProfileAttributeDescription(description string) map[string]string {
	patch := map[string]string{}
	for _, part := range strings.FieldsFunc(description, func(r rune) bool {
		return r == '；' || r == ';' || r == '\n'
	}) {
		key, value, ok := strings.Cut(strings.TrimSpace(part), "：")
		if !ok {
			key, value, ok = strings.Cut(strings.TrimSpace(part), ":")
		}
		if !ok {
			continue
		}
		value = strings.TrimSpace(value)
		if value == "" {
			continue
		}

		switch strings.TrimSpace(key) {
		case "目标角色":
			patch["targetRole"] = value
		case "背景摘要":
			patch["backgroundSummary"] = value
		case "技能摘要":
			patch["skillSummary"] = value
		case "弱点摘要", "卡点摘要":
			patch["weaknessSummary"] = value
		case "学习偏好":
			patch["learningPreference"] = value
		case "简历快照":
			patch["resumeSnapshot"] = value
		}
	}
	return patch
}

func normalizedProfileUpdatePayload(patch map[string]string) map[string]any {
	patchValue := make(map[string]any, len(patch))
	for field, value := range patch {
		patchValue[field] = value
	}
	return map[string]any{
		"target":     "learning_profile",
		"updateType": "profile_update",
		"patch":      patchValue,
	}
}

func (h *KnowledgeGraphHandler) buildNodeSuggestionApplyInput(
	ownerID uint64,
	suggestionID uint64,
	suggestion *model.KnowledgeSuggestion,
	payload map[string]any,
	note string,
) (repository.KnowledgeSuggestionNodeApply, string) {
	var parsed knowledgeSuggestionNodePayload
	if message := decodePayloadMap(payload, &parsed); message != "" {
		return repository.KnowledgeSuggestionNodeApply{}, message
	}

	nodeType := strings.TrimSpace(parsed.TargetNode.Type)
	if nodeType == "" {
		nodeType = suggestion.SuggestionType
	}
	if nodeType != suggestion.SuggestionType {
		return repository.KnowledgeSuggestionNodeApply{}, "targetNode.type 与建议类型不一致"
	}
	nodeName := strings.TrimSpace(parsed.TargetNode.Name)
	if nodeName == "" {
		return repository.KnowledgeSuggestionNodeApply{}, "targetNode.name 不能为空"
	}
	if len([]rune(nodeName)) > 128 {
		return repository.KnowledgeSuggestionNodeApply{}, "targetNode.name 长度不能超过 128"
	}

	goalID := parsed.Edge.GoalID
	if goalID == 0 && suggestion.GoalID != nil {
		goalID = *suggestion.GoalID
	}
	if goalID == 0 {
		return repository.KnowledgeSuggestionNodeApply{}, "goalId 不能为空"
	}
	goal, err := h.goalRepo.FindByID(goalID)
	if errors.Is(err, repository.ErrNotFound) || err != nil || goal.OwnerID != ownerID {
		return repository.KnowledgeSuggestionNodeApply{}, "目标不存在"
	}

	expectedEdgeType := "has_weakness"
	if suggestion.SuggestionType == "resource" {
		expectedEdgeType = "recommended_resource"
	}
	edgeType := strings.TrimSpace(parsed.Edge.Type)
	if edgeType != "" && edgeType != expectedEdgeType {
		return repository.KnowledgeSuggestionNodeApply{}, "edge.type 与建议类型不一致"
	}

	return repository.KnowledgeSuggestionNodeApply{
		OwnerID:        ownerID,
		SuggestionID:   suggestionID,
		SuggestionType: suggestion.SuggestionType,
		GoalID:         goalID,
		NodeName:       nodeName,
		Description:    normalizeOptionalText(parsed.TargetNode.Description),
		Note:           note,
		Metadata:       parsed.TargetNode.Metadata,
		AppliedPayload: payload,
	}, ""
}

func buildEdgeSuggestionApplyInput(
	ownerID uint64,
	suggestionID uint64,
	payload map[string]any,
	note string,
) (repository.KnowledgeSuggestionEdgeApply, string) {
	var parsed knowledgeSuggestionEdgePayload
	if message := decodePayloadMap(payload, &parsed); message != "" {
		return repository.KnowledgeSuggestionEdgeApply{}, message
	}
	edgeType := strings.TrimSpace(parsed.EdgeType)
	if !validKnowledgeEdgeTypes[edgeType] {
		return repository.KnowledgeSuggestionEdgeApply{}, "edgeType 非法"
	}
	if parsed.SourceNodeID == 0 || parsed.TargetNodeID == 0 {
		return repository.KnowledgeSuggestionEdgeApply{}, "sourceNodeId 和 targetNodeId 不能为空"
	}
	if parsed.SourceNodeID == parsed.TargetNodeID {
		return repository.KnowledgeSuggestionEdgeApply{}, "sourceNodeId 和 targetNodeId 不能相同"
	}
	return repository.KnowledgeSuggestionEdgeApply{
		OwnerID:        ownerID,
		SuggestionID:   suggestionID,
		SourceNodeID:   parsed.SourceNodeID,
		TargetNodeID:   parsed.TargetNodeID,
		EdgeType:       edgeType,
		Weight:         parsed.Weight,
		Description:    normalizeOptionalText(parsed.Description),
		Note:           note,
		Metadata:       parsed.Metadata,
		AppliedPayload: payload,
	}, ""
}

func buildKnowledgeSuggestionDedupeKey(ownerID uint64, goalID *uint64, suggestionType string, payload map[string]any) (string, error) {
	normalized := map[string]any{
		"ownerId":        ownerID,
		"goalId":         nil,
		"suggestionType": suggestionType,
		"payload":        payload,
	}
	if goalID != nil && *goalID > 0 {
		normalized["goalId"] = *goalID
	}
	bs, err := json.Marshal(normalized)
	if err != nil {
		return "", err
	}
	sum := sha256.Sum256(bs)
	return hex.EncodeToString(sum[:]), nil
}

func decodePayloadMap(payload map[string]any, out any) string {
	bs, err := json.Marshal(payload)
	if err != nil {
		return "payload 非法"
	}
	if err := json.Unmarshal(bs, out); err != nil {
		return "payload 结构非法"
	}
	return ""
}

func normalizeOptionalUint(value *uint64) *uint64 {
	if value == nil || *value == 0 {
		return nil
	}
	return value
}

func normalizeOptionalText(value *string) *string {
	if value == nil {
		return nil
	}
	trimmed := strings.TrimSpace(*value)
	if trimmed == "" {
		return nil
	}
	return &trimmed
}
