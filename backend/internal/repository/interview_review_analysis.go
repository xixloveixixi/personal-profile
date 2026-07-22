package repository

import (
	"encoding/json"
	"errors"
	"strings"
	"time"

	"gorm.io/gorm"
	"gorm.io/gorm/clause"

	"github.com/jiangyixi/personal-profile/backend/internal/model"
)

var (
	ErrInterviewReviewInvalidState   = errors.New("interview review invalid state")
	ErrInterviewReviewEmptyQuestions = errors.New("interview review has no questions")
)

type InterviewReviewAnalysisResult struct {
	Status  string
	RunID   string
	Started bool
}

type InterviewReviewQuestionAnalysis struct {
	QuestionID uint64
	Payload    json.RawMessage
}

type InterviewReviewCitationInput struct {
	QuestionID         *uint64
	ScopeKey           string
	SourceType         string
	SourceKey          string
	SourceTitle        string
	SourceURL          *string
	NotionPageID       *string
	SourceLastEditedAt *time.Time
	ContentHash        *string
	RetrievedAt        time.Time
}

// BeginAnalysis atomically claims a ready review, or returns the current
// analyzing state for an idempotent duplicate request.
func (r *InterviewReviewRepo) BeginAnalysis(ownerID, reviewID uint64, runID string) (*model.InterviewReview, InterviewReviewAnalysisResult, error) {
	var review model.InterviewReview
	started := false
	err := r.db.Transaction(func(tx *gorm.DB) error {
		if err := tx.Clauses(clause.Locking{Strength: "UPDATE"}).Where("id = ? AND owner_id = ?", reviewID, ownerID).First(&review).Error; err != nil {
			if errors.Is(err, gorm.ErrRecordNotFound) {
				return ErrNotFound
			}
			return err
		}
		switch review.Status {
		case "analyzing":
			if time.Since(review.UpdatedAt) < 10*time.Minute {
				return nil
			}
			review.Status = "failed"
			review.FailureStage = stringPtr("analysis")
			review.FailureMessage = stringPtr("分析任务超时，可重试")
		case "completed":
			return ErrInterviewReviewInvalidState
		case "ready":
		default:
			if review.Status != "failed" || review.FailureStage == nil || *review.FailureStage != "analysis" {
				return ErrInterviewReviewInvalidState
			}
		}
		var count int64
		if err := tx.Model(&model.InterviewReviewQuestion{}).Where("review_id = ? AND owner_id = ?", reviewID, ownerID).Count(&count).Error; err != nil {
			return err
		}
		if count == 0 {
			return ErrInterviewReviewEmptyQuestions
		}
		review.Status = "analyzing"
		review.FailureStage = nil
		review.FailureMessage = nil
		if err := tx.Save(&review).Error; err != nil {
			return err
		}
		started = true
		return nil
	})
	if err != nil {
		return nil, InterviewReviewAnalysisResult{}, err
	}
	return &review, InterviewReviewAnalysisResult{Status: "analyzing", RunID: runID, Started: started}, nil
}

// SaveAnalysis atomically persists a validated Agent response. All records are
// scoped by owner and review; citations from earlier attempts are soft-deleted.
func (r *InterviewReviewRepo) SaveAnalysis(
	ownerID, reviewID uint64,
	report json.RawMessage,
	questionAnalyses []InterviewReviewQuestionAnalysis,
	citations []InterviewReviewCitationInput,
	knowledgeStatus, analysisVersion string,
	knowledgeSnapshotAt *time.Time,
	actions []InterviewReviewActionInput,
) error {
	if len(questionAnalyses) == 0 {
		return ErrInterviewReviewEmptyQuestions
	}
	if !json.Valid(report) {
		return errors.New("invalid report payload")
	}
	return r.db.Transaction(func(tx *gorm.DB) error {
		var review model.InterviewReview
		if err := tx.Where("id = ? AND owner_id = ?", reviewID, ownerID).First(&review).Error; err != nil {
			if errors.Is(err, gorm.ErrRecordNotFound) {
				return ErrNotFound
			}
			return err
		}
		if review.Status != "analyzing" {
			return ErrInterviewReviewInvalidState
		}
		for _, analysis := range questionAnalyses {
			if !json.Valid(analysis.Payload) {
				return errors.New("invalid question analysis payload")
			}
			result := tx.Model(&model.InterviewReviewQuestion{}).
				Where("id = ? AND review_id = ? AND owner_id = ?", analysis.QuestionID, reviewID, ownerID).
				Update("analysis_payload", analysis.Payload)
			if result.Error != nil {
				return result.Error
			}
			if result.RowsAffected == 0 {
				return ErrNotFound
			}
		}
		if err := tx.Where("owner_id = ? AND review_id = ?", ownerID, reviewID).Delete(&model.InterviewReviewCitation{}).Error; err != nil {
			return err
		}
		for _, citation := range citations {
			if strings.TrimSpace(citation.ScopeKey) == "" || strings.TrimSpace(citation.SourceKey) == "" {
				return errors.New("citation scope and source key are required")
			}
			row := model.InterviewReviewCitation{
				OwnerID: ownerID, ReviewID: reviewID, QuestionID: citation.QuestionID,
				ScopeKey: citation.ScopeKey, SourceType: citation.SourceType, SourceKey: citation.SourceKey,
				SourceTitle: citation.SourceTitle, SourceURL: citation.SourceURL, NotionPageID: citation.NotionPageID,
				SourceLastEditedAt: citation.SourceLastEditedAt, ContentHash: citation.ContentHash,
				RetrievedAt: citation.RetrievedAt,
			}
			if err := tx.Create(&row).Error; err != nil {
				return err
			}
		}
		var reportPayload map[string]any
		if err := json.Unmarshal(report, &reportPayload); err != nil {
			return errors.New("invalid report payload")
		}
		actionIDs := make([]uint64, 0, len(actions))
		for _, input := range actions {
			if input.ReviewID != reviewID {
				return ErrInterviewReviewActionConflict
			}
			action, err := createPendingInterviewReviewActionTx(tx, ownerID, input)
			if err != nil {
				return err
			}
			actionIDs = append(actionIDs, action.ID)
		}
		reportPayload["actionSuggestionIds"] = actionIDs
		persistedReport, err := json.Marshal(reportPayload)
		if err != nil {
			return err
		}
		review.ReportPayload = modelJSON(persistedReport)
		review.KnowledgeStatus = knowledgeStatus
		review.KnowledgeSnapshotAt = knowledgeSnapshotAt
		review.AnalysisVersion = analysisVersion
		review.Status = "completed"
		review.FailureStage = nil
		review.FailureMessage = nil
		return tx.Save(&review).Error
	})
}

func (r *InterviewReviewRepo) FailAnalysis(ownerID, reviewID uint64, message string) error {
	message = strings.TrimSpace(message)
	if len([]rune(message)) > 512 {
		message = string([]rune(message)[:512])
	}
	result := r.db.Model(&model.InterviewReview{}).
		Where("id = ? AND owner_id = ? AND status = ?", reviewID, ownerID, "analyzing").
		Updates(map[string]any{"status": "failed", "failure_stage": "analysis", "failure_message": message})
	if result.Error != nil {
		return result.Error
	}
	if result.RowsAffected == 0 {
		return ErrNotFound
	}
	return nil
}

func (r *InterviewReviewRepo) FindCitationsByReviewIDAndOwnerID(reviewID, ownerID uint64) ([]model.InterviewReviewCitation, error) {
	var citations []model.InterviewReviewCitation
	err := r.db.Where("review_id = ? AND owner_id = ?", reviewID, ownerID).
		Order("id ASC").Find(&citations).Error
	return citations, err
}

func modelJSON(value json.RawMessage) []byte {
	return append([]byte(nil), value...)
}
