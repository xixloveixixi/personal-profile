package repository

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"strings"
	"time"

	"gorm.io/gorm"
	"gorm.io/gorm/clause"

	"github.com/jiangyixi/personal-profile/backend/internal/model"
)

var (
	ErrInvalidInterviewReviewActionStatus = errors.New("invalid interview review action status")
	ErrInvalidInterviewReviewActionType   = errors.New("invalid interview review action type")
	ErrInterviewReviewActionConflict      = errors.New("interview review action conflict")
)

type InterviewReviewActionEvidence struct {
	QuestionIDs  []uint64 `json:"questionIds,omitempty"`
	CitationKeys []string `json:"citationKeys,omitempty"`
}

type InterviewReviewActionInput struct {
	ReviewID           uint64
	FindingFingerprint string
	ActionType         string
	Title              string
	Description        string
	Reason             string
	Payload            map[string]any
	Evidence           InterviewReviewActionEvidence
}

type InterviewReviewActionAcceptInput struct {
	OwnerID       uint64
	ReviewID      uint64
	ActionID      uint64
	EditedPayload map[string]any
	Note          string
}

type InterviewReviewActionAcceptResult struct {
	Action *model.InterviewReviewAction
	Goal   *model.LearningGoal
	Plan   *model.LearningPlan
	Tasks  []model.LearningTask
}

type InterviewReviewActionRepo struct{ db *gorm.DB }

func NewInterviewReviewActionRepo(db *gorm.DB) *InterviewReviewActionRepo {
	return &InterviewReviewActionRepo{db: db}
}

func (r *InterviewReviewActionRepo) FindByReviewIDAndOwnerID(reviewID, ownerID uint64) ([]model.InterviewReviewAction, error) {
	var actions []model.InterviewReviewAction
	err := r.db.Where("review_id = ? AND owner_id = ?", reviewID, ownerID).Order("created_at DESC, id DESC").Find(&actions).Error
	return actions, err
}

func (r *InterviewReviewActionRepo) CountPendingByReviewIDs(ownerID uint64, reviewIDs []uint64) (map[uint64]int64, error) {
	counts := make(map[uint64]int64)
	if len(reviewIDs) == 0 {
		return counts, nil
	}
	type countRow struct {
		ReviewID uint64
		Count    int64
	}
	var rows []countRow
	err := r.db.Model(&model.InterviewReviewAction{}).Select("review_id, COUNT(*) AS count").Where("owner_id = ? AND review_id IN ? AND status = ?", ownerID, reviewIDs, "pending").Group("review_id").Scan(&rows).Error
	for _, row := range rows {
		counts[row.ReviewID] = row.Count
	}
	return counts, err
}

func (r *InterviewReviewActionRepo) CreatePending(ownerID uint64, input InterviewReviewActionInput) (*model.InterviewReviewAction, error) {
	return createPendingInterviewReviewAction(r.db, ownerID, input)
}

func (r *InterviewReviewActionRepo) ExpirePendingByReviewID(ownerID, reviewID uint64) error {
	return r.db.Model(&model.InterviewReviewAction{}).Where("owner_id = ? AND review_id = ? AND status = ?", ownerID, reviewID, "pending").Updates(map[string]any{"status": "expired", "resolved_at": gorm.Expr("CURRENT_TIMESTAMP(3)")}).Error
}

func (r *InterviewReviewActionRepo) Reject(ownerID, reviewID, actionID uint64, reason string) (*model.InterviewReviewAction, error) {
	var action *model.InterviewReviewAction
	err := r.db.Transaction(func(tx *gorm.DB) error {
		var row model.InterviewReviewAction
		if err := tx.Clauses(clause.Locking{Strength: "UPDATE"}).Where("id = ? AND owner_id = ? AND review_id = ?", actionID, ownerID, reviewID).First(&row).Error; err != nil {
			if errors.Is(err, gorm.ErrRecordNotFound) {
				return ErrNotFound
			}
			return err
		}
		if row.Status != "pending" {
			return ErrInvalidInterviewReviewActionStatus
		}
		if strings.TrimSpace(reason) != "" {
			var payload map[string]any
			_ = json.Unmarshal(row.Payload, &payload)
			if payload == nil {
				payload = map[string]any{}
			}
			payload["rejectedReason"] = strings.TrimSpace(reason)
			row.Payload, _ = json.Marshal(payload)
		}
		now := time.Now().UTC()
		row.Status = "rejected"
		row.ResolvedAt = &now
		if err := tx.Save(&row).Error; err != nil {
			return err
		}
		action = &row
		return nil
	})
	return action, err
}

func (r *InterviewReviewActionRepo) Accept(input InterviewReviewActionAcceptInput) (*InterviewReviewActionAcceptResult, error) {
	var result *InterviewReviewActionAcceptResult
	err := r.db.Transaction(func(tx *gorm.DB) error {
		var action model.InterviewReviewAction
		if err := tx.Clauses(clause.Locking{Strength: "UPDATE"}).Where("id = ? AND owner_id = ? AND review_id = ?", input.ActionID, input.OwnerID, input.ReviewID).First(&action).Error; err != nil {
			if errors.Is(err, gorm.ErrRecordNotFound) {
				return ErrNotFound
			}
			return err
		}
		if action.Status != "pending" {
			return ErrInvalidInterviewReviewActionStatus
		}
		payload := map[string]any{}
		if err := json.Unmarshal(action.Payload, &payload); err != nil {
			return ErrInvalidInterviewReviewActionType
		}
		if input.EditedPayload != nil {
			payload = input.EditedPayload
		}
		if err := validateInterviewReviewActionPayload(action.ActionType, payload); err != nil {
			return err
		}
		var goal *model.LearningGoal
		var plan *model.LearningPlan
		var tasks []model.LearningTask
		var err error
		if action.ActionType == "goal_update" {
			goal, err = acceptGoalActionTx(tx, input.OwnerID, action.GoalID, payload)
		} else {
			plan, tasks, err = acceptPlanActionTx(tx, input.OwnerID, payload)
		}
		if err != nil {
			return err
		}
		if goal != nil {
			action.GoalID = &goal.ID
		} else if plan != nil {
			action.GoalID = plan.GoalID
		}
		if strings.TrimSpace(input.Note) != "" {
			var evidence map[string]any
			_ = json.Unmarshal(action.Evidence, &evidence)
			if evidence == nil {
				evidence = map[string]any{}
			}
			evidence["acceptNote"] = strings.TrimSpace(input.Note)
			action.Evidence, _ = json.Marshal(evidence)
		}
		action.Payload, _ = json.Marshal(payload)
		now := time.Now().UTC()
		action.Status = "accepted"
		action.ResolvedAt = &now
		if err := tx.Save(&action).Error; err != nil {
			return err
		}
		result = &InterviewReviewActionAcceptResult{Action: &action, Goal: goal, Plan: plan, Tasks: tasks}
		return nil
	})
	return result, err
}

func validateInterviewReviewActionPayload(actionType string, payload map[string]any) error {
	if payload == nil {
		return ErrInvalidInterviewReviewActionType
	}
	if actionType == "goal_update" {
		allowed := map[string]bool{"target": true, "updateType": true, "goal": true}
		if err := ensureFields(payload, allowed); err != nil {
			return err
		}
		if asString(payload["target"]) != "learning_goal" || asString(payload["updateType"]) != "goal_update" {
			return ErrInvalidInterviewReviewActionType
		}
		goal, ok := payload["goal"].(map[string]any)
		if !ok {
			return ErrInvalidInterviewReviewActionType
		}
		if strings.TrimSpace(asString(goal["description"])) == "" || strings.TrimSpace(asString(goal["goalType"])) == "" || strings.TrimSpace(asString(goal["status"])) == "" {
			return ErrInvalidInterviewReviewActionType
		}
		if err := ensureFields(goal, map[string]bool{"title": true, "description": true, "goalType": true, "priority": true, "deadline": true, "status": true}); err != nil {
			return err
		}
		if strings.TrimSpace(asString(goal["title"])) == "" {
			return ErrInvalidInterviewReviewActionType
		}
		if _, ok := actionUint64(goal["id"]); ok {
			return ErrInvalidInterviewReviewActionType
		}
		return nil
	}
	if actionType != "plan_update" {
		return ErrInvalidInterviewReviewActionType
	}
	if err := ensureFields(payload, map[string]bool{"target": true, "updateType": true, "plan": true, "tasks": true}); err != nil {
		return err
	}
	if asString(payload["target"]) != "learning_plan" || asString(payload["updateType"]) != "plan_update" {
		return ErrInvalidInterviewReviewActionType
	}
	plan, ok := payload["plan"].(map[string]any)
	if !ok || strings.TrimSpace(asString(plan["title"])) == "" || strings.TrimSpace(asString(plan["description"])) == "" || strings.TrimSpace(asString(plan["source"])) == "" || strings.TrimSpace(asString(plan["status"])) == "" {
		return ErrInvalidInterviewReviewActionType
	}
	if err := ensureFields(plan, map[string]bool{"goalId": true, "title": true, "description": true, "source": true, "status": true, "startDate": true, "endDate": true}); err != nil {
		return err
	}
	if raw, ok := payload["tasks"]; ok {
		items, ok := raw.([]any)
		if !ok {
			return ErrInvalidInterviewReviewActionType
		}
		for _, item := range items {
			task, ok := item.(map[string]any)
			if !ok {
				return ErrInvalidInterviewReviewActionType
			}
			if err := ensureFields(task, map[string]bool{"title": true, "description": true, "taskType": true, "status": true, "priority": true, "estimatedMinutes": true, "dueDate": true, "sortOrder": true}); err != nil {
				return err
			}
			if strings.TrimSpace(asString(task["title"])) == "" {
				return ErrInvalidInterviewReviewActionType
			}
		}
	}
	return nil
}

func createPendingInterviewReviewAction(db *gorm.DB, ownerID uint64, input InterviewReviewActionInput) (*model.InterviewReviewAction, error) {
	if input.ReviewID == 0 || strings.TrimSpace(input.Title) == "" {
		return nil, ErrInvalidInterviewReviewActionType
	}
	if input.ActionType != "goal_update" && input.ActionType != "plan_update" {
		return nil, ErrInvalidInterviewReviewActionType
	}
	if strings.TrimSpace(input.FindingFingerprint) == "" {
		return nil, ErrInvalidInterviewReviewActionType
	}
	if err := validateInterviewReviewActionPayload(input.ActionType, input.Payload); err != nil {
		return nil, err
	}
	return createPendingInterviewReviewActionTx(db, ownerID, input)
}

func createPendingInterviewReviewActionTx(tx *gorm.DB, ownerID uint64, input InterviewReviewActionInput) (*model.InterviewReviewAction, error) {
	payload, err := json.Marshal(input.Payload)
	if err != nil {
		return nil, err
	}
	evidence, err := json.Marshal(input.Evidence)
	if err != nil {
		return nil, err
	}
	dedupeKey := interviewReviewActionDedupeKey(ownerID, input.ReviewID, input.FindingFingerprint, input.ActionType, input.Payload)
	var existing model.InterviewReviewAction
	if err := tx.Unscoped().Where("owner_id = ? AND dedupe_key = ?", ownerID, dedupeKey).First(&existing).Error; err == nil {
		return &existing, nil
	} else if !errors.Is(err, gorm.ErrRecordNotFound) {
		return nil, err
	}
	row := &model.InterviewReviewAction{OwnerID: ownerID, ReviewID: input.ReviewID, FindingFingerprint: input.FindingFingerprint, ActionType: input.ActionType, Status: "pending", Title: strings.TrimSpace(input.Title), Description: stringPtrIfNonEmpty(input.Description), Reason: stringPtrIfNonEmpty(input.Reason), Payload: payload, Evidence: evidence, DedupeKey: dedupeKey}
	if err := tx.Create(row).Error; err != nil {
		var duplicate model.InterviewReviewAction
		if findErr := tx.Unscoped().Where("owner_id = ? AND dedupe_key = ?", ownerID, dedupeKey).First(&duplicate).Error; findErr == nil {
			return &duplicate, nil
		}
		return nil, err
	}
	return row, nil
}

func acceptGoalActionTx(tx *gorm.DB, ownerID uint64, existingGoalID *uint64, payload map[string]any) (*model.LearningGoal, error) {
	goalPayload, _ := payload["goal"].(map[string]any)
	goal := &model.LearningGoal{OwnerID: ownerID}
	if existingGoalID != nil && *existingGoalID > 0 {
		if err := tx.Where("id = ? AND owner_id = ?", *existingGoalID, ownerID).First(goal).Error; err != nil {
			if errors.Is(err, gorm.ErrRecordNotFound) {
				return nil, ErrNotFound
			}
			return nil, err
		}
	}
	goal.Title = asString(goalPayload["title"])
	goal.Description = stringPtrIfNonEmpty(asString(goalPayload["description"]))
	goal.GoalType = defaultInterviewActionString(asString(goalPayload["goalType"]), "skill")
	goal.Priority = asInt(goalPayload["priority"])
	goal.Deadline = stringPtrIfNonEmpty(asString(goalPayload["deadline"]))
	goal.Status = defaultInterviewActionString(asString(goalPayload["status"]), "not_started")
	if goal.ID == 0 {
		if err := tx.Create(goal).Error; err != nil {
			return nil, err
		}
	} else if err := tx.Save(goal).Error; err != nil {
		return nil, err
	}
	return goal, nil
}

func acceptPlanActionTx(tx *gorm.DB, ownerID uint64, payload map[string]any) (*model.LearningPlan, []model.LearningTask, error) {
	planPayload, _ := payload["plan"].(map[string]any)
	var goalID *uint64
	if value, ok := actionUint64(planPayload["goalId"]); ok && value > 0 {
		id := value
		var goal model.LearningGoal
		if err := tx.Where("id = ? AND owner_id = ?", id, ownerID).First(&goal).Error; err != nil {
			return nil, nil, ErrNotFound
		}
		goalID = &id
	}
	rawTasks, _ := payload["tasks"].([]any)
	tasks := make([]model.LearningTask, 0, len(rawTasks))
	completed := 0
	for _, raw := range rawTasks {
		item := raw.(map[string]any)
		if asString(item["status"]) == "completed" {
			completed++
		}
	}
	plan := &model.LearningPlan{OwnerID: ownerID, GoalID: goalID, Title: asString(planPayload["title"]), Description: stringPtrIfNonEmpty(asString(planPayload["description"])), Source: defaultInterviewActionString(asString(planPayload["source"]), "ai_generated"), Status: defaultInterviewActionString(asString(planPayload["status"]), "draft"), StartDate: stringPtrIfNonEmpty(asString(planPayload["startDate"])), EndDate: stringPtrIfNonEmpty(asString(planPayload["endDate"])), TotalTasks: len(rawTasks), CompletedTasks: completed}
	if err := tx.Create(plan).Error; err != nil {
		return nil, nil, err
	}
	for _, raw := range rawTasks {
		item := raw.(map[string]any)
		task := model.LearningTask{OwnerID: ownerID, PlanID: plan.ID, Title: asString(item["title"]), Description: stringPtrIfNonEmpty(asString(item["description"])), TaskType: defaultInterviewActionString(asString(item["taskType"]), "learning"), Status: defaultInterviewActionString(asString(item["status"]), "pending"), Priority: asInt(item["priority"]), EstimatedMinutes: asInt(item["estimatedMinutes"]), DueDate: stringPtrIfNonEmpty(asString(item["dueDate"])), SortOrder: asInt(item["sortOrder"])}
		if task.Status == "completed" {
			now := time.Now().UTC()
			task.CompletedAt = &now
		}
		if err := tx.Create(&task).Error; err != nil {
			return nil, nil, err
		}
		tasks = append(tasks, task)
	}
	return plan, tasks, nil
}

func actionUint64(value any) (uint64, bool) {
	switch number := value.(type) {
	case float64:
		if number <= 0 || number != float64(uint64(number)) {
			return 0, false
		}
		return uint64(number), true
	case int:
		if number <= 0 {
			return 0, false
		}
		return uint64(number), true
	case int64:
		if number <= 0 {
			return 0, false
		}
		return uint64(number), true
	case uint64:
		return number, number > 0
	default:
		return 0, false
	}
}

func ensureFields(value map[string]any, allowed map[string]bool) error {
	for key := range value {
		if !allowed[key] {
			return ErrInvalidInterviewReviewActionType
		}
	}
	return nil
}
func asString(value any) string {
	valueString, _ := value.(string)
	return strings.TrimSpace(valueString)
}
func asInt(value any) int {
	switch n := value.(type) {
	case float64:
		return int(n)
	case int:
		return n
	case json.Number:
		v, _ := n.Int64()
		return int(v)
	case int64:
		return int(n)
	case uint64:
		return int(n)
	}
	return 0
}
func stringPtrIfNonEmpty(value string) *string {
	if strings.TrimSpace(value) == "" {
		return nil
	}
	value = strings.TrimSpace(value)
	return &value
}
func interviewReviewActionDedupeKey(ownerID, reviewID uint64, fingerprint, actionType string, payload map[string]any) string {
	normalized, _ := json.Marshal(payload)
	sum := sha256.Sum256([]byte(fmt.Sprintf("%d|%d|%s|%s|%s", ownerID, reviewID, fingerprint, actionType, string(normalized))))
	return hex.EncodeToString(sum[:])
}
func defaultInterviewActionString(value, fallback string) string {
	if strings.TrimSpace(value) == "" {
		return fallback
	}
	return strings.TrimSpace(value)
}
