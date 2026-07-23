package repository

import (
	"encoding/json"
	"errors"
	"sort"
	"strings"
	"time"

	"gorm.io/gorm"

	"github.com/jiangyixi/personal-profile/backend/internal/memory"
	"github.com/jiangyixi/personal-profile/backend/internal/model"
)

var (
	ErrMemoryOwnerMismatch = errors.New("memory owner mismatch")
	ErrMemoryInvalidInput  = errors.New("invalid memory persistence input")
)

// MemoryPersistenceRepo is the bounded persistence boundary for cross-review memory.
// Callers pass an owner from authenticated server state; owner fields in domain
// payloads are never trusted as the scope of a write or query.
type MemoryPersistenceRepo struct{ db *gorm.DB }

func NewMemoryPersistenceRepo(db *gorm.DB) *MemoryPersistenceRepo {
	return &MemoryPersistenceRepo{db: db}
}

// BuildEventModel validates the domain event and serializes its redacted event
// payload and validation summary into the MySQL model.
func BuildEventModel(ownerID uint64, input memory.BuildEventInput) (model.MemoryEvent, memory.BuildEventResult, error) {
	if ownerID == 0 {
		return model.MemoryEvent{}, memory.BuildEventResult{}, ErrMemoryInvalidInput
	}
	if input.Identity.OwnerID != 0 && input.Identity.OwnerID != ownerID {
		return model.MemoryEvent{}, memory.BuildEventResult{}, ErrMemoryOwnerMismatch
	}
	input.Identity.OwnerID = ownerID
	if strings.TrimSpace(input.RunID) == "" || runeLen(input.RunID) > 96 || runeLen(input.Identity.MemorySchemaVersion) > 32 {
		return model.MemoryEvent{}, memory.BuildEventResult{}, ErrMemoryInvalidInput
	}
	result, err := memory.BuildEvent(input)
	if err != nil {
		return model.MemoryEvent{}, result, err
	}
	event := result.Event
	payload, summary, err := serializeEvent(event, result.Validation)
	if err != nil {
		return model.MemoryEvent{}, result, err
	}
	createdAt := event.CreatedAt.UTC()
	if createdAt.IsZero() {
		createdAt = time.Now().UTC()
	}
	return model.MemoryEvent{
		ID: event.EventID, OwnerID: ownerID, OwnerSequence: event.OwnerSequence, ReviewID: event.ReviewID,
		RunID: event.RunID, EventType: event.EventType, EventStatus: "effective",
		MemorySchemaVersion: event.MemorySchemaVersion, NormalizedInputHash: event.NormalizedInputHash,
		IdempotencyKey: event.IdempotencyKey, CandidateCount: uint16(event.CandidateCount),
		AcceptedCandidateCount: uint16(event.AcceptedCandidateCount), RejectedCandidateCount: uint16(event.RejectedCandidateCount),
		Payload: payload, ValidationSummary: summary, CreatedAt: createdAt,
	}, result, nil
}

// CreateEvent persists an event on the repository's DB. For event + projection
// + outbox atomicity, use the Tx helpers below with one external transaction.
func (r *MemoryPersistenceRepo) CreateEvent(ownerID uint64, input memory.BuildEventInput) (*model.MemoryEvent, memory.BuildEventResult, error) {
	row, result, err := BuildEventModel(ownerID, input)
	if err != nil {
		return nil, result, err
	}
	if err := r.db.Create(&row).Error; err != nil {
		return nil, result, err
	}
	return &row, result, nil
}

// CreateEventTx is the transaction-safe event write primitive.
func CreateEventTx(tx *gorm.DB, ownerID uint64, input memory.BuildEventInput) (*model.MemoryEvent, memory.BuildEventResult, error) {
	row, result, err := BuildEventModel(ownerID, input)
	if err != nil {
		return nil, result, err
	}
	if err := tx.Create(&row).Error; err != nil {
		return nil, result, err
	}
	return &row, result, nil
}

// FindEventByOwnerIDAndIdempotencyKey deliberately keeps both owner and key in
// the SQL predicate, so an idempotency key can never cross owner boundaries.
func (r *MemoryPersistenceRepo) FindEventByOwnerIDAndIdempotencyKey(ownerID uint64, key string) (*model.MemoryEvent, error) {
	return FindEventByOwnerIDAndIdempotencyKey(r.db, ownerID, key)
}

func FindEventByOwnerIDAndIdempotencyKey(db *gorm.DB, ownerID uint64, key string) (*model.MemoryEvent, error) {
	if ownerID == 0 || strings.TrimSpace(key) == "" {
		return nil, ErrMemoryInvalidInput
	}
	var row model.MemoryEvent
	if err := memoryEventIdempotencyScope(db, ownerID, key).First(&row).Error; err != nil {
		if errors.Is(err, gorm.ErrRecordNotFound) {
			return nil, ErrNotFound
		}
		return nil, err
	}
	return &row, nil
}

// MemoryCorrectionInput carries the immutable domain correction plus its
// bounded, redacted payload. The payload is intentionally not modeled as raw
// interview material.
type MemoryCorrectionInput struct {
	Event         memory.CorrectionEvent
	TargetEventID uint64
	Payload       json.RawMessage
	IdempotencyKey string
	CreatedAt     time.Time
}

func BuildCorrectionEventModel(ownerID uint64, input MemoryCorrectionInput) (model.MemoryCorrectionEvent, error) {
	if ownerID == 0 || (input.Event.OwnerID != 0 && input.Event.OwnerID != ownerID) {
		return model.MemoryCorrectionEvent{}, ErrMemoryOwnerMismatch
	}
	if input.Event.CorrectionEventID == 0 || input.Event.OwnerSequence == 0 ||
		!validCorrectionType(input.Event.CorrectionType) || !validCorrectionTarget(input.Event.TargetType) ||
		runeLen(strings.TrimSpace(input.Event.TargetKey)) == 0 || runeLen(input.Event.TargetKey) > 128 ||
		runeLen(input.Event.Reason) == 0 || runeLen(input.Event.Reason) > 500 ||
		runeLen(input.IdempotencyKey) == 0 || runeLen(input.IdempotencyKey) > 128 || !json.Valid(input.Payload) {
		return model.MemoryCorrectionEvent{}, ErrMemoryInvalidInput
	}
	if input.Event.CorrectionType == memory.CorrectionMerge &&
		(strings.TrimSpace(input.Event.MergeTargetFingerprint) == "" || input.Event.MergeTargetFingerprint == input.Event.TargetKey) {
		return model.MemoryCorrectionEvent{}, ErrMemoryInvalidInput
	}
	if input.Event.CorrectionType == memory.CorrectionRestore && input.Event.ReversalOfCorrectionID == 0 {
		return model.MemoryCorrectionEvent{}, ErrMemoryInvalidInput
	}
	createdAt := input.CreatedAt.UTC()
	if createdAt.IsZero() {
		createdAt = time.Now().UTC()
	}
	row := model.MemoryCorrectionEvent{
		ID: input.Event.CorrectionEventID, OwnerID: ownerID, OwnerSequence: input.Event.OwnerSequence,
		CorrectionType: input.Event.CorrectionType, TargetType: input.Event.TargetType, TargetKey: input.Event.TargetKey,
		Reason: input.Event.Reason, Payload: append([]byte(nil), input.Payload...), IdempotencyKey: input.IdempotencyKey, CreatedAt: createdAt,
	}
	if input.TargetEventID != 0 {
		value := input.TargetEventID
		row.TargetEventID = &value
	}
	if input.Event.MergeTargetFingerprint != "" {
		value := input.Event.MergeTargetFingerprint
		row.MergeTargetFingerprint = &value
	}
	if input.Event.ReversalOfCorrectionID != 0 {
		value := input.Event.ReversalOfCorrectionID
		row.ReversalOfCorrectionID = &value
	}
	return row, nil
}

func (r *MemoryPersistenceRepo) CreateCorrectionEvent(ownerID uint64, input MemoryCorrectionInput) (*model.MemoryCorrectionEvent, error) {
	row, err := BuildCorrectionEventModel(ownerID, input)
	if err != nil {
		return nil, err
	}
	if err := r.db.Create(&row).Error; err != nil {
		return nil, err
	}
	return &row, nil
}

func (r *MemoryPersistenceRepo) FindCorrectionByOwnerIDAndIdempotencyKey(ownerID uint64, key string) (*model.MemoryCorrectionEvent, error) {
	return FindCorrectionByOwnerIDAndIdempotencyKey(r.db, ownerID, key)
}

func FindCorrectionByOwnerIDAndIdempotencyKey(db *gorm.DB, ownerID uint64, key string) (*model.MemoryCorrectionEvent, error) {
	if ownerID == 0 || strings.TrimSpace(key) == "" {
		return nil, ErrMemoryInvalidInput
	}
	var row model.MemoryCorrectionEvent
	if err := correctionIdempotencyScope(db, ownerID, key).First(&row).Error; err != nil {
		if errors.Is(err, gorm.ErrRecordNotFound) {
			return nil, ErrNotFound
		}
		return nil, err
	}
	return &row, nil
}

func memoryEventIdempotencyScope(db *gorm.DB, ownerID uint64, key string) *gorm.DB {
	return db.Where(memoryIdempotencyWhereClause, ownerID, key)
}

func correctionIdempotencyScope(db *gorm.DB, ownerID uint64, key string) *gorm.DB {
	return db.Where(memoryIdempotencyWhereClause, ownerID, key)
}

const memoryIdempotencyWhereClause = "owner_id = ? AND idempotency_key = ?"

// ProjectionModels converts a deterministic replay result into owner-bound
// current projection rows. Replacing these rows must happen in the same
// transaction as the event and outbox writes.
func ProjectionModels(ownerID uint64, replay memory.ReplayResult, updatedAt time.Time) ([]model.MemoryTopicMasteryCurrent, []model.MemoryFindingCurrent, error) {
	if ownerID == 0 {
		return nil, nil, ErrMemoryInvalidInput
	}
	updatedAt = updatedAt.UTC()
	if updatedAt.IsZero() {
		updatedAt = time.Now().UTC()
	}
	topicKeys := make([]string, 0, len(replay.Projection.Topics))
	for key := range replay.Projection.Topics {
		topicKeys = append(topicKeys, key)
	}
	sort.Strings(topicKeys)
	topics := make([]model.MemoryTopicMasteryCurrent, 0, len(topicKeys))
	for _, key := range topicKeys {
		value := replay.Projection.Topics[key]
		topics = append(topics, model.MemoryTopicMasteryCurrent{
			OwnerID: ownerID, TopicKey: value.TopicKey, TopicLabel: value.TopicLabel, MasteryScore: value.MasteryScore,
			Confidence: value.Confidence, Trend: value.Trend, Status: value.Status, TimesSeen: uint(value.TimesSeen),
			EvidenceCount: uint(value.EvidenceCount), FirstSeenAt: timePtr(value.FirstSeenAt), LastSeenAt: timePtr(value.LastSeenAt),
			LastEventID: uintPtr(value.LastEventID), UpdatedAt: updatedAt,
		})
	}
	findingKeys := make([]string, 0, len(replay.Projection.Findings))
	for key := range replay.Projection.Findings {
		findingKeys = append(findingKeys, key)
	}
	sort.Strings(findingKeys)
	findings := make([]model.MemoryFindingCurrent, 0, len(findingKeys))
	for _, key := range findingKeys {
		value := replay.Projection.Findings[key]
		aliases, err := json.Marshal(value.Aliases)
		if err != nil {
			return nil, nil, err
		}
		evidence, err := json.Marshal(toEvidenceSummary(value.EvidenceSummary))
		if err != nil {
			return nil, nil, err
		}
		var merged *string
		if value.MergedIntoFingerprint != "" {
			merged = &value.MergedIntoFingerprint
		}
		findings = append(findings, model.MemoryFindingCurrent{
			OwnerID: ownerID, CanonicalFingerprint: value.CanonicalFingerprint, SubjectType: value.SubjectType,
			Title: value.Title, Observation: value.Observation, Aliases: aliases, Severity: value.Severity, Status: value.Status,
			Confidence: value.Confidence, TimesSeen: uint(value.TimesSeen), EvidenceCount: uint(value.EvidenceCount),
			FirstSeenAt: timePtr(value.FirstSeenAt), LastSeenAt: timePtr(value.LastSeenAt), LastEventID: uintPtr(value.LastEventID),
			MergedIntoFingerprint: merged, EvidenceSummary: evidence, UpdatedAt: updatedAt,
		})
	}
	return topics, findings, nil
}

type evidenceSummaryJSON struct {
	ReviewID    uint64 `json:"reviewId"`
	QuestionID  uint64 `json:"questionId"`
	CitationKey string `json:"citationKey"`
	Quote       string `json:"quote"`
}

func toEvidenceSummary(values []memory.EvidenceSummary) []evidenceSummaryJSON {
	result := make([]evidenceSummaryJSON, 0, len(values))
	for _, value := range values {
		result = append(result, evidenceSummaryJSON{ReviewID: value.ReviewID, QuestionID: value.QuestionID, CitationKey: value.CitationKey, Quote: value.Quote})
	}
	return result
}

func serializeEvent(event memory.MemoryEvent, validation memory.ValidationResult) ([]byte, []byte, error) {
	questionIDs := map[uint64]bool{}
	for _, candidate := range event.Candidates {
		for _, evidence := range candidate.Evidence {
			questionIDs[evidence.QuestionID] = true
		}
	}
	questions := make([]uint64, 0, len(questionIDs))
	for id := range questionIDs {
		questions = append(questions, id)
	}
	sort.Slice(questions, func(i, j int) bool { return questions[i] < questions[j] })
	payload := struct {
		NormalizedCandidates []memory.Candidate `json:"normalizedCandidates"`
		SourceReviewID       uint64              `json:"sourceReviewId"`
		SourceQuestionIDs    []uint64            `json:"sourceQuestionIds"`
		InputSnapshot        eventInputSnapshot  `json:"inputSnapshot"`
		SupersedesEventIDs   []uint64            `json:"supersedesEventIds"`
		InvalidatesEventIDs  []uint64            `json:"invalidatesEventIds"`
		Noop                 bool                `json:"noop"`
		NoopReason           string              `json:"noopReason,omitempty"`
	}{
		NormalizedCandidates: event.Candidates, SourceReviewID: event.ReviewID, SourceQuestionIDs: questions,
		InputSnapshot: eventInputSnapshot{MemorySchemaVersion: event.MemorySchemaVersion, NormalizedInputHash: event.NormalizedInputHash, CandidateCount: event.CandidateCount, AcceptedCandidateCount: event.AcceptedCandidateCount, RejectedCandidateCount: event.RejectedCandidateCount},
		SupersedesEventIDs: event.SupersedesEventIDs, InvalidatesEventIDs: event.InvalidatesEventIDs, Noop: event.Noop, NoopReason: event.NoopReason,
	}
	summary := validationSummaryJSON{AcceptedCount: len(validation.Accepted), RejectedCount: len(validation.Rejected), AcceptedCandidateIDs: candidateIDs(validation.Accepted)}
	for _, rejection := range validation.Rejected {
		summary.Rejected = append(summary.Rejected, rejectionJSON{CandidateID: truncate(rejection.CandidateID, 64), Code: truncate(rejection.Code, 64), Reason: truncate(rejection.Message, 512)})
	}
	encodedPayload, err := json.Marshal(payload)
	if err != nil {
		return nil, nil, err
	}
	encodedSummary, err := json.Marshal(summary)
	if err != nil {
		return nil, nil, err
	}
	return encodedPayload, encodedSummary, nil
}

type eventInputSnapshot struct {
	MemorySchemaVersion    string `json:"memorySchemaVersion"`
	NormalizedInputHash    string `json:"normalizedInputHash"`
	CandidateCount         int    `json:"candidateCount"`
	AcceptedCandidateCount int    `json:"acceptedCandidateCount"`
	RejectedCandidateCount int    `json:"rejectedCandidateCount"`
}

type validationSummaryJSON struct {
	AcceptedCount       int              `json:"acceptedCount"`
	RejectedCount       int              `json:"rejectedCount"`
	AcceptedCandidateIDs []string         `json:"acceptedCandidateIds"`
	Rejected            []rejectionJSON  `json:"rejected"`
}

type rejectionJSON struct {
	CandidateID string `json:"candidateId"`
	Code        string `json:"code"`
	Reason      string `json:"reason"`
}

func candidateIDs(values []memory.Candidate) []string {
	result := make([]string, 0, len(values))
	for _, value := range values {
		result = append(result, truncate(value.CandidateID, 64))
	}
	return result
}

func truncate(value string, max int) string {
	value = strings.TrimSpace(value)
	if runeLen(value) > max {
		return string([]rune(value)[:max])
	}
	return value
}

func runeLen(value string) int { return len([]rune(value)) }
func timePtr(value time.Time) *time.Time {
	if value.IsZero() {
		return nil
	}
	value = value.UTC()
	return &value
}
func uintPtr(value uint64) *uint64 {
	if value == 0 {
		return nil
	}
	return &value
}
func validCorrectionType(value string) bool {
	return value == memory.CorrectionMarkInvalid || value == memory.CorrectionArchive || value == memory.CorrectionMerge || value == memory.CorrectionRestore
}
func validCorrectionTarget(value string) bool {
	return value == memory.SubjectFinding || value == memory.SubjectTopic || value == "memory_event"
}
