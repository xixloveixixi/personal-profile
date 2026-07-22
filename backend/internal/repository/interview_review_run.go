package repository

import (
	"encoding/json"
	"errors"
	"strings"
	"time"

	"gorm.io/gorm"

	"github.com/jiangyixi/personal-profile/backend/internal/model"
)

// InterviewReviewRunRepo persists redacted Stage 13 operation traces.
type InterviewReviewRunRepo struct{ db *gorm.DB }

func NewInterviewReviewRunRepo(db *gorm.DB) *InterviewReviewRunRepo {
	return &InterviewReviewRunRepo{db: db}
}

func (r *InterviewReviewRunRepo) CreateRunning(ownerID, reviewID uint64, runID, runType string) error {
	if ownerID == 0 || reviewID == 0 || strings.TrimSpace(runID) == "" || strings.TrimSpace(runType) == "" {
		return errors.New("invalid interview review run")
	}
	now := time.Now().UTC()
	return r.db.Create(&model.InterviewReviewRun{
		OwnerID: ownerID, ReviewID: reviewID, RunID: runID, RunType: runType,
		Status: "running", StartedAt: now, CreatedAt: now, UpdatedAt: now,
	}).Error
}

func (r *InterviewReviewRunRepo) Complete(
	ownerID, reviewID uint64,
	runID, promptVersion string,
	retrievalSummary, toolSummary json.RawMessage,
	tokensUsed *uint, durationMs uint64,
) error {
	if !json.Valid(retrievalSummary) || !json.Valid(toolSummary) {
		return errors.New("invalid interview review trace summary")
	}
	now := time.Now().UTC()
	updates := map[string]any{
		"status":            "completed",
		"prompt_version":    truncateRunString(promptVersion, 64),
		"retrieval_summary": append([]byte(nil), retrievalSummary...),
		"tool_summary":      append([]byte(nil), toolSummary...),
		"tokens_used":       tokensUsed,
		"duration_ms":       durationMs,
		"finished_at":       now,
		"updated_at":        now,
		"error_type":        nil,
		"error_message":     nil,
	}
	result := r.db.Model(&model.InterviewReviewRun{}).
		Where("owner_id = ? AND review_id = ? AND run_id = ? AND status = ?", ownerID, reviewID, runID, "running").
		Updates(updates)
	if result.Error != nil {
		return result.Error
	}
	if result.RowsAffected == 0 {
		return ErrNotFound
	}
	return nil
}

func (r *InterviewReviewRunRepo) Fail(ownerID, reviewID uint64, runID, errorType, message string, durationMs uint64) error {
	now := time.Now().UTC()
	errorType = truncateRunString(errorType, 64)
	message = truncateRunString(message, 512)
	result := r.db.Model(&model.InterviewReviewRun{}).
		Where("owner_id = ? AND review_id = ? AND run_id = ? AND status = ?", ownerID, reviewID, runID, "running").
		Updates(map[string]any{
			"status":        "failed",
			"error_type":    nullableRunString(errorType),
			"error_message": nullableRunString(message),
			"duration_ms":   durationMs,
			"finished_at":   now,
			"updated_at":    now,
		})
	if result.Error != nil {
		return result.Error
	}
	if result.RowsAffected == 0 {
		return ErrNotFound
	}
	return nil
}

func (r *InterviewReviewRunRepo) FindByRunIDAndOwnerID(ownerID, reviewID uint64, runID string) (*model.InterviewReviewRun, error) {
	var run model.InterviewReviewRun
	err := r.db.Where("owner_id = ? AND review_id = ? AND run_id = ?", ownerID, reviewID, runID).First(&run).Error
	if errors.Is(err, gorm.ErrRecordNotFound) {
		return nil, ErrNotFound
	}
	if err != nil {
		return nil, err
	}
	return &run, nil
}

func truncateRunString(value string, max int) string {
	value = strings.TrimSpace(value)
	if len([]rune(value)) > max {
		return string([]rune(value)[:max])
	}
	return value
}

func nullableRunString(value string) *string {
	if value == "" {
		return nil
	}
	return &value
}
