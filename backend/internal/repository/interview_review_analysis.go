package repository

import (
	"bytes"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"strings"
	"time"

	"gorm.io/gorm"
	"gorm.io/gorm/clause"

	"github.com/jiangyixi/personal-profile/backend/internal/memory"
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

const MemorySchemaVersion = "memory-v1"

type InterviewReviewMemoryInput struct {
	RunID               string
	MemorySchemaVersion string
	NormalizedInputHash string
	Candidates          []memory.Candidate
	Validation          memory.ValidationContext
}

func ComputeInterviewReviewMemoryInputHash(review model.InterviewReview, questions []model.InterviewReviewQuestion, analysisVersion string) string {
	type questionSnapshot struct {
		ID                 uint64 `json:"id"`
		SortOrder          int    `json:"sortOrder"`
		Question           string `json:"question"`
		Answer             string `json:"answer"`
		QuestionType       string `json:"questionType"`
		QuestionTypeSource string `json:"questionTypeSource"`
	}
	type inputSnapshot struct {
		Title               string             `json:"title"`
		Company             string             `json:"company"`
		Position            string             `json:"position"`
		InterviewRound      string             `json:"interviewRound"`
		InterviewDate       *time.Time         `json:"interviewDate"`
		JDSummary           *string            `json:"jdSummary"`
		ResumeSummary       json.RawMessage    `json:"resumeSummary"`
		Questions           []questionSnapshot `json:"questions"`
		AnalysisVersion     string             `json:"analysisVersion"`
		MemorySchemaVersion string             `json:"memorySchemaVersion"`
	}
	snapshot := inputSnapshot{Title: review.Title, Company: review.Company, Position: review.Position, InterviewRound: review.InterviewRound, InterviewDate: review.InterviewDate, JDSummary: review.JDSummary, ResumeSummary: json.RawMessage(review.ResumeSummary), AnalysisVersion: analysisVersion, MemorySchemaVersion: MemorySchemaVersion, Questions: make([]questionSnapshot, 0, len(questions))}
	for _, question := range questions {
		snapshot.Questions = append(snapshot.Questions, questionSnapshot{ID: question.ID, SortOrder: question.SortOrder, Question: question.Question, Answer: question.Answer, QuestionType: question.QuestionType, QuestionTypeSource: question.QuestionTypeSource})
	}
	encoded, _ := json.Marshal(snapshot)
	digest := sha256.Sum256(encoded)
	return hex.EncodeToString(digest[:])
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
	memoryInput InterviewReviewMemoryInput,
) error {
	if len(questionAnalyses) == 0 {
		return ErrInterviewReviewEmptyQuestions
	}
	if !json.Valid(report) {
		return errors.New("invalid report payload")
	}
	return r.db.Transaction(func(tx *gorm.DB) error {
		var review model.InterviewReview
		if err := tx.Clauses(clause.Locking{Strength: "UPDATE"}).Where("id = ? AND owner_id = ?", reviewID, ownerID).First(&review).Error; err != nil {
			if errors.Is(err, gorm.ErrRecordNotFound) {
				return ErrNotFound
			}
			return err
		}
		if review.Status != "analyzing" {
			return ErrInterviewReviewInvalidState
		}
		if memoryInput.MemorySchemaVersion == "" {
			memoryInput.MemorySchemaVersion = MemorySchemaVersion
		}
		if memoryInput.RunID == "" {
			return errors.New("memory run id is required")
		}
		if memoryInput.NormalizedInputHash == "" {
			var questions []model.InterviewReviewQuestion
			if err := tx.Where("review_id = ? AND owner_id = ?", reviewID, ownerID).Order("sort_order ASC, id ASC").Find(&questions).Error; err != nil {
				return err
			}
			memoryInput.NormalizedInputHash = ComputeInterviewReviewMemoryInputHash(review, questions, analysisVersion)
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
		if err := persistInterviewReviewMemoryTx(tx, ownerID, reviewID, memoryInput); err != nil {
			return err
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

func persistInterviewReviewMemoryTx(tx *gorm.DB, ownerID, reviewID uint64, input InterviewReviewMemoryInput) error {
	identity := memory.EventIdentity{OwnerID: ownerID, ReviewID: reviewID, NormalizedInputHash: input.NormalizedInputHash, MemorySchemaVersion: input.MemorySchemaVersion}
	key := identity.IdempotencyKey()
	var existing model.MemoryEvent
	if err := tx.Where("owner_id = ? AND idempotency_key = ?", ownerID, key).First(&existing).Error; err == nil {
		// The idempotency key identifies the normalized review input, but it
		// must not make a changed Agent payload disappear silently. Rebuild the
		// deterministic persisted payload and reject a same-key mismatch. The
		// generated event ID/sequence are intentionally irrelevant here because
		// neither is serialized into the event payload.
		candidateRow, _, buildErr := BuildEventModel(ownerID, memory.BuildEventInput{
			Identity: memory.EventIdentity{OwnerID: ownerID, ReviewID: reviewID, NormalizedInputHash: input.NormalizedInputHash, MemorySchemaVersion: input.MemorySchemaVersion},
			EventID:  1, OwnerSequence: 1, RunID: input.RunID, EventType: memory.EventReviewApply,
			Candidates: input.Candidates, Validation: input.Validation,
		})
		if buildErr != nil {
			return buildErr
		}
		if existing.EventType != candidateRow.EventType || !bytes.Equal(existing.Payload, candidateRow.Payload) || !bytes.Equal(existing.ValidationSummary, candidateRow.ValidationSummary) {
			return memory.ErrIdempotencyConflict
		}
		return nil
	} else if !errors.Is(err, gorm.ErrRecordNotFound) {
		return err
	}
	// Serialize all memory writes for one owner before reading MAX(owner_sequence).
	// The authenticated owner row is the lock point shared by every review.
	var owner model.SysUser
	if err := tx.Clauses(clause.Locking{Strength: "UPDATE"}).Where("id = ?", ownerID).First(&owner).Error; err != nil {
		if errors.Is(err, gorm.ErrRecordNotFound) {
			return ErrNotFound
		}
		return err
	}
	var maxSequence, maxCorrectionSequence uint64
	if err := tx.Model(&model.MemoryEvent{}).Where("owner_id = ?", ownerID).Select("COALESCE(MAX(owner_sequence), 0)").Scan(&maxSequence).Error; err != nil {
		return err
	}
	if err := tx.Model(&model.MemoryCorrectionEvent{}).Where("owner_id = ?", ownerID).Select("COALESCE(MAX(owner_sequence), 0)").Scan(&maxCorrectionSequence).Error; err != nil {
		return err
	}
	if maxCorrectionSequence > maxSequence {
		maxSequence = maxCorrectionSequence
	}
	row, buildResult, err := BuildEventModel(ownerID, memory.BuildEventInput{Identity: identity, EventID: 1, OwnerSequence: maxSequence + 1, RunID: input.RunID, EventType: memory.EventReviewApply, CreatedAt: time.Now().UTC(), Candidates: input.Candidates, Validation: input.Validation})
	if err != nil {
		return err
	}
	// Let MySQL allocate the globally unique event ID.
	row.ID = 0
	if err := tx.Create(&row).Error; err != nil {
		return err
	}
	var rows []model.MemoryEvent
	if err := tx.Where("owner_id = ?", ownerID).Order("owner_sequence ASC, id ASC").Find(&rows).Error; err != nil {
		return err
	}
	events := make([]memory.MemoryEvent, 0, len(rows))
	for _, stored := range rows {
		event, err := memoryEventDomain(stored)
		if err != nil {
			return err
		}
		events = append(events, event)
	}
	projection := memory.Replay(events, nil)
	topics, findings, err := ProjectionModels(ownerID, projection, time.Now().UTC())
	if err != nil {
		return err
	}
	if err := tx.Where("owner_id = ?", ownerID).Delete(&model.MemoryTopicMasteryCurrent{}).Error; err != nil {
		return err
	}
	if err := tx.Where("owner_id = ?", ownerID).Delete(&model.MemoryFindingCurrent{}).Error; err != nil {
		return err
	}
	for i := range topics {
		if err := tx.Create(&topics[i]).Error; err != nil {
			return err
		}
	}
	for i := range findings {
		if err := tx.Create(&findings[i]).Error; err != nil {
			return err
		}
	}
	if buildResult.Event.Noop {
		return nil
	}
	now := time.Now().UTC()
	eventID := row.ID
	return tx.Create(&model.TransactionalOutbox{OwnerID: ownerID, AggregateType: "memory_event", AggregateID: row.ID, EventID: &eventID, OperationType: "INDEX_UPSERT", Status: "pending", CreatedAt: now, UpdatedAt: now}).Error
}

func memoryEventDomain(row model.MemoryEvent) (memory.MemoryEvent, error) {
	var payload struct {
		Candidates          []memory.Candidate `json:"normalizedCandidates"`
		SupersedesEventIDs  []uint64           `json:"supersedesEventIds"`
		InvalidatesEventIDs []uint64           `json:"invalidatesEventIds"`
		Noop                bool               `json:"noop"`
	}
	if err := json.Unmarshal(row.Payload, &payload); err != nil {
		return memory.MemoryEvent{}, err
	}
	return memory.MemoryEvent{EventID: row.ID, OwnerID: row.OwnerID, OwnerSequence: row.OwnerSequence, ReviewID: row.ReviewID, RunID: row.RunID, EventType: row.EventType, IdempotencyKey: row.IdempotencyKey, NormalizedInputHash: row.NormalizedInputHash, MemorySchemaVersion: row.MemorySchemaVersion, Candidates: payload.Candidates, CandidateCount: int(row.CandidateCount), AcceptedCandidateCount: int(row.AcceptedCandidateCount), RejectedCandidateCount: int(row.RejectedCandidateCount), SupersedesEventIDs: payload.SupersedesEventIDs, InvalidatesEventIDs: payload.InvalidatesEventIDs, Noop: payload.Noop, CreatedAt: row.CreatedAt}, nil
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
