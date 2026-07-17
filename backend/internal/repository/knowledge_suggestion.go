package repository

import (
	"encoding/json"
	"errors"
	"fmt"
	"strconv"
	"strings"
	"time"

	"gorm.io/gorm"
	"gorm.io/gorm/clause"

	"github.com/jiangyixi/personal-profile/backend/internal/model"
)

var (
	ErrInvalidSuggestionStatus    = errors.New("invalid suggestion status")
	ErrInvalidSuggestionPayload   = errors.New("invalid suggestion payload")
	ErrDuplicateKnowledgeContext  = errors.New("duplicate knowledge context")
	ErrKnowledgeGoalNodeNotSynced = errors.New("knowledge goal node not synced")
)

type KnowledgeSuggestionRepo struct {
	db *gorm.DB
}

func NewKnowledgeSuggestionRepo(db *gorm.DB) *KnowledgeSuggestionRepo {
	return &KnowledgeSuggestionRepo{db: db}
}

type KnowledgeSuggestionFilters struct {
	Status         string
	SuggestionType string
	GoalID         uint64
	ConversationID uint64
	ReviewID       uint64
}

type KnowledgeSuggestionApplyResult struct {
	Suggestion     *model.KnowledgeSuggestion
	Nodes          []model.KnowledgeNode
	Edges          []model.KnowledgeEdge
	ProfileUpdates []KnowledgeSuggestionProfileUpdate
	Goal           *model.LearningGoal
	Plan           *model.LearningPlan
	Tasks          []model.LearningTask
	Sync           *KnowledgeSyncResult
}

type KnowledgeSuggestionNodeApply struct {
	OwnerID        uint64
	SuggestionID   uint64
	SuggestionType string
	GoalID         uint64
	NodeName       string
	Description    *string
	Note           string
	Metadata       map[string]any
	AppliedPayload map[string]any
}

type KnowledgeSuggestionEdgeApply struct {
	OwnerID        uint64
	SuggestionID   uint64
	SourceNodeID   uint64
	TargetNodeID   uint64
	EdgeType       string
	Weight         int
	Description    *string
	Note           string
	Metadata       map[string]any
	AppliedPayload map[string]any
}

type KnowledgeSuggestionProfileUpdate struct {
	Field    string  `json:"field"`
	OldValue *string `json:"oldValue"`
	NewValue *string `json:"newValue"`
}

type KnowledgeSuggestionProfileUpdateApply struct {
	OwnerID        uint64
	SuggestionID   uint64
	Patch          map[string]string
	Note           string
	AppliedPayload map[string]any
}

type KnowledgeSuggestionGoalUpdateApply struct {
	OwnerID        uint64
	SuggestionID   uint64
	GoalID         uint64
	Title          string
	Description    *string
	GoalType       string
	Priority       int
	Deadline       *string
	Status         string
	Note           string
	AppliedPayload map[string]any
}

type KnowledgeSuggestionPlanTaskApply struct {
	Title            string
	Description      *string
	TaskType         string
	Status           string
	Priority         int
	EstimatedMinutes int
	DueDate          *string
	SortOrder        int
}

type KnowledgeSuggestionPlanUpdateApply struct {
	OwnerID        uint64
	SuggestionID   uint64
	GoalID         *uint64
	Title          string
	Description    *string
	Source         string
	Status         string
	StartDate      *string
	EndDate        *string
	Tasks          []KnowledgeSuggestionPlanTaskApply
	Note           string
	AppliedPayload map[string]any
}

func (r *KnowledgeSuggestionRepo) FindAllByOwnerID(ownerID uint64, filters KnowledgeSuggestionFilters) ([]model.KnowledgeSuggestion, error) {
	query := r.db.Where("owner_id = ?", ownerID)
	if filters.Status != "" {
		query = query.Where("status = ?", filters.Status)
	}
	if filters.SuggestionType != "" {
		query = query.Where("suggestion_type = ?", filters.SuggestionType)
	}
	if filters.GoalID > 0 {
		query = query.Where("goal_id = ?", filters.GoalID)
	}
	if filters.ConversationID > 0 {
		query = query.Where("source_conversation_id = ?", filters.ConversationID)
	}
	if filters.ReviewID > 0 {
		query = query.Where("source_interview_review_id = ?", filters.ReviewID)
	}

	var suggestions []model.KnowledgeSuggestion
	err := query.Order("created_at DESC, id DESC").Find(&suggestions).Error
	return suggestions, err
}

// ExpirePendingByReviewID 将复盘删除时关联的 pending 建议转为 expired。
func (r *KnowledgeSuggestionRepo) ExpirePendingByReviewID(ownerID, reviewID uint64) (int64, error) {
	result := r.db.Model(&model.KnowledgeSuggestion{}).
		Where("owner_id = ? AND source_interview_review_id = ? AND status = ?", ownerID, reviewID, "pending").
		Updates(map[string]any{"status": "expired", "resolved_at": gorm.Expr("CURRENT_TIMESTAMP(3)")})
	return result.RowsAffected, result.Error
}

func (r *KnowledgeSuggestionRepo) Create(suggestion *model.KnowledgeSuggestion) error {
	return r.db.Create(suggestion).Error
}

func (r *KnowledgeSuggestionRepo) FindByIDAndOwnerID(id, ownerID uint64) (*model.KnowledgeSuggestion, error) {
	var suggestion model.KnowledgeSuggestion
	err := r.db.Where("id = ? AND owner_id = ?", id, ownerID).First(&suggestion).Error
	if errors.Is(err, gorm.ErrRecordNotFound) {
		return nil, ErrNotFound
	}
	if err != nil {
		return nil, err
	}
	return &suggestion, nil
}

func (r *KnowledgeSuggestionRepo) FindByDedupeKey(ownerID uint64, dedupeKey string) (*model.KnowledgeSuggestion, error) {
	var suggestion model.KnowledgeSuggestion
	err := r.db.Where("owner_id = ? AND dedupe_key = ?", ownerID, dedupeKey).First(&suggestion).Error
	if errors.Is(err, gorm.ErrRecordNotFound) {
		return nil, ErrNotFound
	}
	if err != nil {
		return nil, err
	}
	return &suggestion, nil
}

func (r *KnowledgeSuggestionRepo) AcceptNodeSuggestion(input KnowledgeSuggestionNodeApply) (*KnowledgeSuggestionApplyResult, error) {
	if input.OwnerID == 0 || input.SuggestionID == 0 || input.GoalID == 0 || input.NodeName == "" {
		return nil, ErrInvalidSuggestionPayload
	}

	var result *KnowledgeSuggestionApplyResult
	err := r.db.Transaction(func(tx *gorm.DB) error {
		suggestion, err := findPendingSuggestionForUpdate(tx, input.OwnerID, input.SuggestionID)
		if err != nil {
			return err
		}
		if suggestion.SuggestionType != input.SuggestionType {
			return ErrInvalidSuggestionPayload
		}

		goalNode, err := findGoalNodeByLearningGoalID(tx, input.OwnerID, input.GoalID)
		if err != nil {
			return err
		}

		metadata := cloneMap(input.Metadata)
		metadata["source"] = "knowledge_suggestion"
		metadata["sourceId"] = suggestion.ID
		metadata["suggestionType"] = suggestion.SuggestionType
		metadata["goalId"] = input.GoalID
		if input.Note != "" {
			metadata["acceptNote"] = input.Note
		}

		importance := 60
		edgeType := "has_weakness"
		if input.SuggestionType == "resource" {
			importance = 50
			edgeType = "recommended_resource"
		}

		node := model.KnowledgeNode{
			OwnerID:      input.OwnerID,
			NodeType:     input.SuggestionType,
			Name:         input.NodeName,
			Slug:         fmt.Sprintf("%s-suggestion-%d", input.SuggestionType, suggestion.ID),
			Description:  input.Description,
			Status:       "active",
			MasteryLevel: "unknown",
			Importance:   importance,
			Metadata:     model.JSONMapToDatatypesJSON(metadata),
		}
		if err := tx.Create(&node).Error; err != nil {
			return err
		}

		edgeDescription := "用户确认的 AI 教练上下文建议"
		edgeMetadata := map[string]any{
			"source":         "knowledge_suggestion",
			"sourceId":       suggestion.ID,
			"suggestionType": suggestion.SuggestionType,
			"goalId":         input.GoalID,
		}
		if input.Note != "" {
			edgeMetadata["acceptNote"] = input.Note
		}
		edge := model.KnowledgeEdge{
			OwnerID:      input.OwnerID,
			SourceNodeID: node.ID,
			TargetNodeID: goalNode.ID,
			EdgeType:     edgeType,
			Weight:       70,
			Description:  &edgeDescription,
			Metadata:     model.JSONMapToDatatypesJSON(edgeMetadata),
		}
		if err := tx.Create(&edge).Error; err != nil {
			return err
		}

		markSuggestionAccepted(suggestion, input.AppliedPayload)
		if err := tx.Save(suggestion).Error; err != nil {
			return err
		}

		result = &KnowledgeSuggestionApplyResult{
			Suggestion: suggestion,
			Nodes:      []model.KnowledgeNode{node},
			Edges:      []model.KnowledgeEdge{edge},
		}
		return nil
	})
	if err != nil {
		return nil, err
	}
	return result, nil
}

func (r *KnowledgeSuggestionRepo) AcceptEdgeSuggestion(input KnowledgeSuggestionEdgeApply) (*KnowledgeSuggestionApplyResult, error) {
	if input.OwnerID == 0 || input.SuggestionID == 0 || input.SourceNodeID == 0 || input.TargetNodeID == 0 || input.EdgeType == "" {
		return nil, ErrInvalidSuggestionPayload
	}
	if input.SourceNodeID == input.TargetNodeID {
		return nil, ErrInvalidSuggestionPayload
	}

	var result *KnowledgeSuggestionApplyResult
	err := r.db.Transaction(func(tx *gorm.DB) error {
		suggestion, err := findPendingSuggestionForUpdate(tx, input.OwnerID, input.SuggestionID)
		if err != nil {
			return err
		}
		if suggestion.SuggestionType != "edge" {
			return ErrInvalidSuggestionPayload
		}

		if err := ensureKnowledgeNodeOwned(tx, input.OwnerID, input.SourceNodeID); err != nil {
			return err
		}
		if err := ensureKnowledgeNodeOwned(tx, input.OwnerID, input.TargetNodeID); err != nil {
			return err
		}

		var existing model.KnowledgeEdge
		err = tx.
			Where("owner_id = ? AND source_node_id = ? AND target_node_id = ? AND edge_type = ?", input.OwnerID, input.SourceNodeID, input.TargetNodeID, input.EdgeType).
			First(&existing).Error
		if err == nil {
			return ErrDuplicateKnowledgeContext
		}
		if err != nil && !errors.Is(err, gorm.ErrRecordNotFound) {
			return err
		}

		metadata := cloneMap(input.Metadata)
		metadata["source"] = "knowledge_suggestion"
		metadata["sourceId"] = suggestion.ID
		if input.Note != "" {
			metadata["acceptNote"] = input.Note
		}
		edge := model.KnowledgeEdge{
			OwnerID:      input.OwnerID,
			SourceNodeID: input.SourceNodeID,
			TargetNodeID: input.TargetNodeID,
			EdgeType:     input.EdgeType,
			Weight:       input.Weight,
			Description:  input.Description,
			Metadata:     model.JSONMapToDatatypesJSON(metadata),
		}
		if err := tx.Create(&edge).Error; err != nil {
			return err
		}

		markSuggestionAccepted(suggestion, input.AppliedPayload)
		if err := tx.Save(suggestion).Error; err != nil {
			return err
		}

		result = &KnowledgeSuggestionApplyResult{
			Suggestion: suggestion,
			Nodes:      []model.KnowledgeNode{},
			Edges:      []model.KnowledgeEdge{edge},
		}
		return nil
	})
	if err != nil {
		return nil, err
	}
	return result, nil
}

func (r *KnowledgeSuggestionRepo) AcceptProfileUpdateSuggestion(input KnowledgeSuggestionProfileUpdateApply) (*KnowledgeSuggestionApplyResult, error) {
	if input.OwnerID == 0 || input.SuggestionID == 0 || len(input.Patch) == 0 {
		return nil, ErrInvalidSuggestionPayload
	}

	var result *KnowledgeSuggestionApplyResult
	err := r.db.Transaction(func(tx *gorm.DB) error {
		suggestion, err := findPendingSuggestionForUpdate(tx, input.OwnerID, input.SuggestionID)
		if err != nil {
			return err
		}
		if suggestion.SuggestionType != "context_update" {
			return ErrInvalidSuggestionPayload
		}

		profile, created, err := findOrCreateLearningProfileForUpdate(tx, input.OwnerID)
		if err != nil {
			return err
		}
		updates := applyLearningProfilePatch(profile, input.Patch, created)

		markSuggestionAccepted(suggestion, input.AppliedPayload)
		if err := tx.Save(profile).Error; err != nil {
			return err
		}
		if err := tx.Save(suggestion).Error; err != nil {
			return err
		}

		result = &KnowledgeSuggestionApplyResult{
			Suggestion:     suggestion,
			Nodes:          []model.KnowledgeNode{},
			Edges:          []model.KnowledgeEdge{},
			ProfileUpdates: updates,
		}
		return nil
	})
	if err != nil {
		return nil, err
	}
	return result, nil
}

func (r *KnowledgeSuggestionRepo) AcceptGoalUpdateSuggestion(input KnowledgeSuggestionGoalUpdateApply) (*KnowledgeSuggestionApplyResult, error) {
	if input.OwnerID == 0 || input.SuggestionID == 0 || input.Title == "" {
		return nil, ErrInvalidSuggestionPayload
	}

	var result *KnowledgeSuggestionApplyResult
	err := r.db.Transaction(func(tx *gorm.DB) error {
		suggestion, err := findPendingSuggestionForUpdate(tx, input.OwnerID, input.SuggestionID)
		if err != nil {
			return err
		}
		if suggestion.SuggestionType != "goal_update" {
			return ErrInvalidSuggestionPayload
		}

		var goal model.LearningGoal
		if input.GoalID > 0 {
			err := tx.Clauses(clause.Locking{Strength: "UPDATE"}).
				Where("id = ? AND owner_id = ?", input.GoalID, input.OwnerID).
				First(&goal).Error
			if errors.Is(err, gorm.ErrRecordNotFound) {
				return ErrInvalidSuggestionPayload
			}
			if err != nil {
				return err
			}
		} else {
			goal = model.LearningGoal{
				OwnerID: input.OwnerID,
			}
		}

		goal.Title = input.Title
		goal.Description = input.Description
		goal.GoalType = defaultRepositoryString(input.GoalType, "skill")
		goal.Priority = input.Priority
		goal.Deadline = input.Deadline
		goal.Status = defaultRepositoryString(input.Status, "not_started")

		if goal.ID == 0 {
			if err := tx.Create(&goal).Error; err != nil {
				return err
			}
		} else if err := tx.Save(&goal).Error; err != nil {
			return err
		}

		markSuggestionAccepted(suggestion, input.AppliedPayload)
		if err := tx.Save(suggestion).Error; err != nil {
			return err
		}

		result = &KnowledgeSuggestionApplyResult{
			Suggestion: suggestion,
			Nodes:      []model.KnowledgeNode{},
			Edges:      []model.KnowledgeEdge{},
			Goal:       &goal,
		}
		return nil
	})
	if err != nil {
		return nil, err
	}
	return result, nil
}

func (r *KnowledgeSuggestionRepo) AcceptPlanUpdateSuggestion(input KnowledgeSuggestionPlanUpdateApply) (*KnowledgeSuggestionApplyResult, error) {
	if input.OwnerID == 0 || input.SuggestionID == 0 || input.Title == "" {
		return nil, ErrInvalidSuggestionPayload
	}

	var result *KnowledgeSuggestionApplyResult
	err := r.db.Transaction(func(tx *gorm.DB) error {
		suggestion, err := findPendingSuggestionForUpdate(tx, input.OwnerID, input.SuggestionID)
		if err != nil {
			return err
		}
		if suggestion.SuggestionType != "plan_update" {
			return ErrInvalidSuggestionPayload
		}

		if input.GoalID != nil && *input.GoalID > 0 {
			if err := ensureLearningGoalOwned(tx, input.OwnerID, *input.GoalID); err != nil {
				return err
			}
		}

		completedTasks := 0
		for _, task := range input.Tasks {
			if task.Status == "completed" {
				completedTasks += 1
			}
		}
		plan := model.LearningPlan{
			OwnerID:        input.OwnerID,
			GoalID:         input.GoalID,
			Title:          input.Title,
			Description:    input.Description,
			Source:         defaultRepositoryString(input.Source, "ai_generated"),
			Status:         normalizedLearningPlanStatus(input.Status, len(input.Tasks), completedTasks),
			StartDate:      input.StartDate,
			EndDate:        input.EndDate,
			TotalTasks:     len(input.Tasks),
			CompletedTasks: completedTasks,
		}
		if err := tx.Create(&plan).Error; err != nil {
			return err
		}
		if input.GoalID != nil && *input.GoalID > 0 {
			if err := syncGoalStatusFromPlansTx(tx, *input.GoalID); err != nil {
				return err
			}
		}

		tasks := make([]model.LearningTask, 0, len(input.Tasks))
		for _, item := range input.Tasks {
			task := model.LearningTask{
				OwnerID:          input.OwnerID,
				PlanID:           plan.ID,
				Title:            item.Title,
				Description:      item.Description,
				TaskType:         defaultRepositoryString(item.TaskType, "learning"),
				Status:           defaultRepositoryString(item.Status, "pending"),
				Priority:         item.Priority,
				EstimatedMinutes: item.EstimatedMinutes,
				DueDate:          item.DueDate,
				SortOrder:        item.SortOrder,
			}
			if task.Status == "completed" {
				now := time.Now()
				task.CompletedAt = &now
			}
			if err := tx.Create(&task).Error; err != nil {
				return err
			}
			tasks = append(tasks, task)
		}

		markSuggestionAccepted(suggestion, input.AppliedPayload)
		if err := tx.Save(suggestion).Error; err != nil {
			return err
		}
		var syncResult *KnowledgeSyncResult
		if input.GoalID != nil && *input.GoalID > 0 {
			var err error
			syncResult, err = SyncKnowledgeGoalTx(tx, KnowledgeSyncInput{
				OwnerID: input.OwnerID,
				GoalID:  *input.GoalID,
				Scope:   []string{"plans", "resources"},
			})
			if err != nil {
				return err
			}
		}

		result = &KnowledgeSuggestionApplyResult{
			Suggestion: suggestion,
			Nodes:      []model.KnowledgeNode{},
			Edges:      []model.KnowledgeEdge{},
			Plan:       &plan,
			Tasks:      tasks,
			Sync:       syncResult,
		}
		return nil
	})
	if err != nil {
		return nil, err
	}
	return result, nil
}

func (r *KnowledgeSuggestionRepo) Reject(ownerID, id uint64, reason string) (*model.KnowledgeSuggestion, error) {
	var suggestion *model.KnowledgeSuggestion
	err := r.db.Transaction(func(tx *gorm.DB) error {
		var item model.KnowledgeSuggestion
		err := tx.Where("id = ? AND owner_id = ?", id, ownerID).First(&item).Error
		if errors.Is(err, gorm.ErrRecordNotFound) {
			return ErrNotFound
		}
		if err != nil {
			return err
		}
		if item.Status != "pending" {
			return ErrInvalidSuggestionStatus
		}

		if reason != "" {
			payload := map[string]any{}
			_ = json.Unmarshal(item.Payload, &payload)
			if payload == nil {
				payload = map[string]any{}
			}
			payload["rejectedReason"] = reason
			payload["rejectedAt"] = time.Now().Format(time.RFC3339)
			item.Payload = model.JSONMapToDatatypesJSON(payload)
		}

		now := time.Now()
		item.Status = "rejected"
		item.ResolvedAt = &now
		if err := tx.Save(&item).Error; err != nil {
			return err
		}
		suggestion = &item
		return nil
	})
	if err != nil {
		return nil, err
	}
	return suggestion, nil
}

func findPendingSuggestionForUpdate(tx *gorm.DB, ownerID, id uint64) (*model.KnowledgeSuggestion, error) {
	var suggestion model.KnowledgeSuggestion
	err := tx.Clauses(clause.Locking{Strength: "UPDATE"}).
		Where("id = ? AND owner_id = ?", id, ownerID).
		First(&suggestion).Error
	if errors.Is(err, gorm.ErrRecordNotFound) {
		return nil, ErrNotFound
	}
	if err != nil {
		return nil, err
	}
	if suggestion.Status != "pending" {
		return nil, ErrInvalidSuggestionStatus
	}
	return &suggestion, nil
}

func findGoalNodeByLearningGoalID(tx *gorm.DB, ownerID, goalID uint64) (*model.KnowledgeNode, error) {
	var nodes []model.KnowledgeNode
	if err := tx.Where("owner_id = ? AND node_type = ?", ownerID, "goal").Find(&nodes).Error; err != nil {
		return nil, err
	}
	for i := range nodes {
		var metadata map[string]any
		if err := json.Unmarshal(nodes[i].Metadata, &metadata); err != nil {
			continue
		}
		if metadata["source"] != "learning_goal" {
			continue
		}
		if metadataSourceIDMatches(metadata["sourceId"], goalID) {
			return &nodes[i], nil
		}
	}
	return nil, ErrKnowledgeGoalNodeNotSynced
}

func ensureKnowledgeNodeOwned(tx *gorm.DB, ownerID, nodeID uint64) error {
	var node model.KnowledgeNode
	err := tx.Where("id = ? AND owner_id = ?", nodeID, ownerID).First(&node).Error
	if errors.Is(err, gorm.ErrRecordNotFound) {
		return ErrInvalidSuggestionPayload
	}
	return err
}

func ensureLearningGoalOwned(tx *gorm.DB, ownerID, goalID uint64) error {
	var goal model.LearningGoal
	err := tx.Where("id = ? AND owner_id = ?", goalID, ownerID).First(&goal).Error
	if errors.Is(err, gorm.ErrRecordNotFound) {
		return ErrInvalidSuggestionPayload
	}
	return err
}

func normalizedLearningPlanStatus(status string, totalTasks, completedTasks int) string {
	switch {
	case totalTasks > 0 && completedTasks >= totalTasks:
		return "completed"
	case completedTasks > 0:
		return "active"
	case status != "":
		return status
	default:
		return "draft"
	}
}

func findOrCreateLearningProfileForUpdate(tx *gorm.DB, ownerID uint64) (*model.LearningProfile, bool, error) {
	var profile model.LearningProfile
	err := tx.Clauses(clause.Locking{Strength: "UPDATE"}).
		Where("owner_id = ?", ownerID).
		First(&profile).Error
	if err == nil {
		return &profile, false, nil
	}
	if !errors.Is(err, gorm.ErrRecordNotFound) {
		return nil, false, err
	}

	profile = model.LearningProfile{OwnerID: ownerID}
	if err := tx.Create(&profile).Error; err != nil {
		return nil, false, err
	}
	return &profile, true, nil
}

func applyLearningProfilePatch(profile *model.LearningProfile, patch map[string]string, created bool) []KnowledgeSuggestionProfileUpdate {
	updates := make([]KnowledgeSuggestionProfileUpdate, 0, len(patch))
	for field, value := range patch {
		switch field {
		case "targetRole":
			oldValue := stringValuePtr(profile.TargetRole)
			profile.TargetRole = value
			updates = appendProfileUpdate(updates, field, oldValue, stringValuePtr(value), created)
		case "backgroundSummary":
			oldValue := copyStringPtr(profile.BackgroundSummary)
			profile.BackgroundSummary = stringValuePtr(value)
			updates = appendProfileUpdate(updates, field, oldValue, copyStringPtr(profile.BackgroundSummary), created)
		case "skillSummary":
			oldValue := copyStringPtr(profile.SkillSummary)
			profile.SkillSummary = stringValuePtr(value)
			updates = appendProfileUpdate(updates, field, oldValue, copyStringPtr(profile.SkillSummary), created)
		case "weaknessSummary":
			oldValue := copyStringPtr(profile.WeaknessSummary)
			profile.WeaknessSummary = stringValuePtr(value)
			updates = appendProfileUpdate(updates, field, oldValue, copyStringPtr(profile.WeaknessSummary), created)
		case "learningPreference":
			oldValue := copyStringPtr(profile.LearningPreference)
			profile.LearningPreference = stringValuePtr(value)
			updates = appendProfileUpdate(updates, field, oldValue, copyStringPtr(profile.LearningPreference), created)
		case "resumeSnapshot":
			oldValue := copyStringPtr(profile.ResumeSnapshot)
			profile.ResumeSnapshot = stringValuePtr(value)
			updates = appendProfileUpdate(updates, field, oldValue, copyStringPtr(profile.ResumeSnapshot), created)
		}
	}
	return updates
}

func appendProfileUpdate(updates []KnowledgeSuggestionProfileUpdate, field string, oldValue, newValue *string, force bool) []KnowledgeSuggestionProfileUpdate {
	if !force && stringPtrEqual(oldValue, newValue) {
		return updates
	}
	return append(updates, KnowledgeSuggestionProfileUpdate{
		Field:    field,
		OldValue: oldValue,
		NewValue: newValue,
	})
}

func stringValuePtr(value string) *string {
	out := value
	return &out
}

func copyStringPtr(value *string) *string {
	if value == nil {
		return nil
	}
	out := *value
	return &out
}

func stringPtrEqual(a, b *string) bool {
	if a == nil || b == nil {
		return a == b
	}
	return *a == *b
}

func markSuggestionAccepted(suggestion *model.KnowledgeSuggestion, payload map[string]any) {
	now := time.Now()
	suggestion.Status = "accepted"
	suggestion.ResolvedAt = &now
	suggestion.Payload = model.JSONMapToDatatypesJSON(payload)
}

func metadataSourceIDMatches(value any, expected uint64) bool {
	switch v := value.(type) {
	case float64:
		return uint64(v) == expected
	case int:
		return uint64(v) == expected
	case int64:
		return uint64(v) == expected
	case uint64:
		return v == expected
	case string:
		parsed, err := strconv.ParseUint(v, 10, 64)
		return err == nil && parsed == expected
	default:
		return false
	}
}

func cloneMap(value map[string]any) map[string]any {
	out := map[string]any{}
	for k, v := range value {
		out[k] = v
	}
	return out
}

func defaultRepositoryString(value, fallback string) string {
	trimmed := strings.TrimSpace(value)
	if trimmed == "" {
		return fallback
	}
	return trimmed
}
