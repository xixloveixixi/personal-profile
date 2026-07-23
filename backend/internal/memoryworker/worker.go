// Package memoryworker delivers committed memory events to the private
// Elasticsearch index without making Elasticsearch part of review writes.
package memoryworker

import (
	"bytes"
	"context"
	"crypto/rand"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"strings"
	"time"

	"github.com/jiangyixi/personal-profile/backend/internal/memory"
	"github.com/jiangyixi/personal-profile/backend/internal/model"
)

const (
	IndexUpsertOperation     = "INDEX_UPSERT"
	IndexInvalidateOperation = "INDEX_INVALIDATE"
	OwnerRebuildOperation    = "OWNER_REBUILD"
	DefaultIndexAlias        = "private_interview_memory_current"
	DefaultPollInterval      = 2 * time.Second
	DefaultLeaseDuration     = 30 * time.Second
	DefaultMaxPerPoll        = 10
	MaxErrorMessage          = 512
)

var (
	ErrNoWork               = errors.New("memory outbox has no ready work")
	ErrUnsupportedOperation = errors.New("memory outbox operation is unsupported")
)

type OutboxStore interface {
	ListReadyMemoryOutboxOwners(now time.Time) ([]uint64, error)
	LeaseNextMemoryOutbox(ownerID uint64, now time.Time, leaseToken string, leaseDuration time.Duration) (*model.TransactionalOutbox, error)
	CompleteMemoryOutbox(ownerID, outboxID uint64, leaseToken string, now time.Time) error
	FailMemoryOutbox(ownerID, outboxID uint64, leaseToken, errorType, errorMessage string, now time.Time) error
}

type MemoryEventSource interface {
	GetMemoryEvent(ownerID, eventID uint64) (model.MemoryEvent, error)
	ListMemoryHistory(ownerID uint64) ([]memory.MemoryEvent, []memory.CorrectionEvent, error)
	GetMemoryCorrection(ownerID, correctionID uint64) (memory.CorrectionEvent, error)
}

type IndexSink interface {
	Bulk(ctx context.Context, indexAlias, body string, expectedItems int) error
	DeleteByQuery(ctx context.Context, indexAlias, body string) error
}

type Config struct {
	Store         OutboxStore
	EventSource   MemoryEventSource
	Sink          IndexSink
	IndexAlias    string
	PollInterval  time.Duration
	LeaseDuration time.Duration
	MaxPerPoll    int
	Now           func() time.Time
	LeaseToken    func() string
}

type Worker struct {
	store         OutboxStore
	eventSource   MemoryEventSource
	sink          IndexSink
	indexAlias    string
	pollInterval  time.Duration
	leaseDuration time.Duration
	maxPerPoll    int
	now           func() time.Time
	leaseToken    func() string
}

func New(cfg Config) (*Worker, error) {
	if cfg.Store == nil || cfg.EventSource == nil || cfg.Sink == nil {
		return nil, errors.New("memory worker dependencies are required")
	}
	if !validIndexAlias(cfg.IndexAlias) {
		return nil, errors.New("private memory index alias is invalid")
	}
	if cfg.PollInterval <= 0 {
		cfg.PollInterval = DefaultPollInterval
	}
	if cfg.LeaseDuration <= 0 {
		cfg.LeaseDuration = DefaultLeaseDuration
	}
	if cfg.MaxPerPoll <= 0 {
		cfg.MaxPerPoll = DefaultMaxPerPoll
	}
	if cfg.Now == nil {
		cfg.Now = func() time.Time { return time.Now().UTC() }
	}
	if cfg.LeaseToken == nil {
		cfg.LeaseToken = randomLeaseToken
	}
	return &Worker{
		store: cfg.Store, eventSource: cfg.EventSource, sink: cfg.Sink, indexAlias: cfg.IndexAlias,
		pollInterval: cfg.PollInterval, leaseDuration: cfg.LeaseDuration, maxPerPoll: cfg.MaxPerPoll,
		now: cfg.Now, leaseToken: cfg.LeaseToken,
	}, nil
}

// Run polls until the context is cancelled. Leased work is left to expire on
// shutdown so another worker can reclaim it safely.
func (w *Worker) Run(ctx context.Context) error {
	ticker := time.NewTicker(w.pollInterval)
	defer ticker.Stop()
	for {
		if _, err := w.ProcessOnce(ctx); err != nil {
			return err
		}
		select {
		case <-ctx.Done():
			return ctx.Err()
		case <-ticker.C:
		}
	}
}

// ProcessOnce leases and processes at most MaxPerPoll items. Delivery
// failures are recorded in outbox state; store errors that prevent safe state
// transitions are returned to the command for operator visibility.
func (w *Worker) ProcessOnce(ctx context.Context) (int, error) {
	if err := ctx.Err(); err != nil {
		return 0, err
	}
	now := w.now().UTC()
	owners, err := w.store.ListReadyMemoryOutboxOwners(now)
	if err != nil {
		return 0, fmt.Errorf("list ready memory outbox owners: %w", err)
	}
	processed := 0
	for _, ownerID := range owners {
		for processed < w.maxPerPoll {
			if err := ctx.Err(); err != nil {
				return processed, err
			}
			item, err := w.store.LeaseNextMemoryOutbox(ownerID, now, w.leaseToken(), w.leaseDuration)
			if errors.Is(err, ErrNoWork) || (err == nil && item == nil) {
				break
			}
			if err != nil {
				return processed, fmt.Errorf("lease memory outbox owner %d: %w", ownerID, err)
			}
			processed++
			if err := w.processItem(ctx, item); err != nil {
				return processed, err
			}
		}
		if processed >= w.maxPerPoll {
			break
		}
	}
	return processed, nil
}

func (w *Worker) processItem(ctx context.Context, item *model.TransactionalOutbox) error {
	if item == nil || item.OwnerID == 0 || item.ID == 0 || item.LeaseToken == nil || *item.LeaseToken == "" {
		return errors.New("leased memory outbox item has invalid identity")
	}
	now := w.now().UTC()
	var err error
	switch item.OperationType {
	case IndexUpsertOperation:
		err = w.processUpsert(ctx, item)
	case IndexInvalidateOperation:
		err = w.processInvalidate(ctx, item)
	case OwnerRebuildOperation:
		err = w.processRebuild(ctx, item)
	default:
		return w.fail(item, now, "unsupported_operation", fmt.Sprintf("%s: %s", ErrUnsupportedOperation, item.OperationType))
	}
	if err != nil {
		if ctx.Err() != nil {
			return ctx.Err()
		}
		errorType := errorTypeForOperation(item.OperationType, err)
		var typed *deliveryError
		if errors.As(err, &typed) {
			errorType = typed.errorType
		}
		return w.fail(item, now, errorType, err.Error())
	}
	if err := w.store.CompleteMemoryOutbox(item.OwnerID, item.ID, *item.LeaseToken, now); err != nil {
		return fmt.Errorf("complete memory outbox %d: %w", item.ID, err)
	}
	return nil
}

func (w *Worker) processUpsert(ctx context.Context, item *model.TransactionalOutbox) error {
	if item.AggregateType != "memory_event" || item.EventID == nil || *item.EventID == 0 {
		return deliveryFailure("event_missing", errors.New("INDEX_UPSERT requires memory_event aggregate and event_id"))
	}
	event, err := w.eventSource.GetMemoryEvent(item.OwnerID, *item.EventID)
	if err != nil {
		return deliveryFailure("event_load_failed", fmt.Errorf("load event: %w", err))
	}
	if event.OwnerID != item.OwnerID || event.ID != *item.EventID {
		return deliveryFailure("owner_mismatch", errors.New("leased outbox and memory event scope do not match"))
	}
	facts, err := FactsFromEvent(event)
	if err != nil {
		return deliveryFailure("event_payload_invalid", fmt.Errorf("event payload invalid: %w", err))
	}
	return w.bulkFacts(ctx, facts)
}

func (w *Worker) processInvalidate(ctx context.Context, item *model.TransactionalOutbox) error {
	if item.AggregateType != "memory_correction_event" || item.AggregateID == 0 {
		return deliveryFailure("correction_missing", errors.New("INDEX_INVALIDATE requires memory_correction_event aggregate"))
	}
	correction, err := w.eventSource.GetMemoryCorrection(item.OwnerID, item.AggregateID)
	if err != nil {
		return deliveryFailure("correction_load_failed", fmt.Errorf("load correction: %w", err))
	}
	if correction.OwnerID != item.OwnerID || correction.CorrectionEventID != item.AggregateID {
		return deliveryFailure("owner_mismatch", errors.New("leased outbox and memory correction scope do not match"))
	}
	body, err := BuildCorrectionInvalidateBody(item.OwnerID, correction)
	if err != nil {
		return deliveryFailure("correction_payload_invalid", fmt.Errorf("invalidation payload invalid: %w", err))
	}
	if err := w.sink.DeleteByQuery(ctx, w.indexAlias, body); err != nil {
		return deliveryFailure("elasticsearch_invalidate_failed", fmt.Errorf("elasticsearch delete by query failed: %w", err))
	}
	return nil
}

func (w *Worker) processRebuild(ctx context.Context, item *model.TransactionalOutbox) error {
	if item.AggregateType != "memory_correction_event" || item.AggregateID == 0 {
		return deliveryFailure("correction_missing", errors.New("OWNER_REBUILD requires memory_correction_event aggregate"))
	}
	correction, err := w.eventSource.GetMemoryCorrection(item.OwnerID, item.AggregateID)
	if err != nil {
		return deliveryFailure("correction_load_failed", fmt.Errorf("load correction: %w", err))
	}
	if correction.OwnerID != item.OwnerID || correction.CorrectionEventID != item.AggregateID {
		return deliveryFailure("owner_mismatch", errors.New("leased outbox and memory correction scope do not match"))
	}
	events, corrections, err := w.eventSource.ListMemoryHistory(item.OwnerID)
	if err != nil {
		return deliveryFailure("history_load_failed", fmt.Errorf("load owner memory history: %w", err))
	}
	for _, event := range events {
		if event.OwnerID != item.OwnerID {
			return deliveryFailure("owner_mismatch", errors.New("memory history contains an event outside owner scope"))
		}
	}
	for _, value := range corrections {
		if value.OwnerID != item.OwnerID {
			return deliveryFailure("owner_mismatch", errors.New("memory history contains a correction outside owner scope"))
		}
	}
	facts, err := FactsFromHistory(events, corrections)
	if err != nil {
		return deliveryFailure("rebuild_payload_invalid", fmt.Errorf("rebuild facts invalid: %w", err))
	}
	deleteBody, err := BuildOwnerDeleteBody(item.OwnerID)
	if err != nil {
		return deliveryFailure("rebuild_payload_invalid", fmt.Errorf("rebuild delete payload invalid: %w", err))
	}
	if err := w.sink.DeleteByQuery(ctx, w.indexAlias, deleteBody); err != nil {
		return deliveryFailure("elasticsearch_rebuild_failed", fmt.Errorf("elasticsearch owner delete failed: %w", err))
	}
	return w.bulkFacts(ctx, facts)
}

func (w *Worker) bulkFacts(ctx context.Context, facts []MemoryFact) error {
	if len(facts) == 0 {
		return nil
	}
	body, err := BuildBulkBody(w.indexAlias, facts)
	if err != nil {
		return deliveryFailure("bulk_payload_invalid", fmt.Errorf("bulk payload invalid: %w", err))
	}
	if err := w.sink.Bulk(ctx, w.indexAlias, body, len(facts)); err != nil {
		return deliveryFailure("elasticsearch_bulk_failed", fmt.Errorf("elasticsearch bulk failed: %w", err))
	}
	return nil
}

func errorTypeForOperation(operation string, err error) string {
	if operation == IndexInvalidateOperation {
		return "elasticsearch_invalidate_failed"
	}
	if operation == OwnerRebuildOperation {
		return "elasticsearch_rebuild_failed"
	}
	return "memory_delivery_failed"
}

type deliveryError struct {
	errorType string
	err       error
}

func (e *deliveryError) Error() string { return e.err.Error() }
func (e *deliveryError) Unwrap() error { return e.err }

func deliveryFailure(errorType string, err error) error {
	return &deliveryError{errorType: errorType, err: err}
}

func (w *Worker) fail(item *model.TransactionalOutbox, now time.Time, errorType, message string) error {
	if err := w.store.FailMemoryOutbox(item.OwnerID, item.ID, *item.LeaseToken, errorType, truncate(message, MaxErrorMessage), now); err != nil {
		return fmt.Errorf("fail memory outbox %d: %w", item.ID, err)
	}
	return nil
}

type persistedEventPayload struct {
	NormalizedCandidates []memory.Candidate `json:"normalizedCandidates"`
}

type MemoryFact struct {
	OwnerID              uint64
	EventID              uint64
	FactIndex            int
	SubjectType          string
	CanonicalFingerprint string
	Aliases              []string
	TopicKey             string
	Title                string
	Observation          string
	Status               string
	EventStatus          string
	CreatedAt            time.Time
	Content              string
}

func FactsFromEvent(event model.MemoryEvent) ([]MemoryFact, error) {
	if event.OwnerID == 0 || event.ID == 0 || event.CreatedAt.IsZero() || !validEventStatus(event.EventStatus) {
		return nil, errors.New("memory event identity or created_at is invalid")
	}
	rawPayload := bytes.TrimSpace(event.Payload)
	if len(rawPayload) == 0 || bytes.Equal(rawPayload, []byte("null")) {
		return nil, errors.New("memory event payload is empty")
	}
	var payload persistedEventPayload
	decoder := json.NewDecoder(bytes.NewReader(event.Payload))
	if err := decoder.Decode(&payload); err != nil {
		return nil, fmt.Errorf("decode normalized candidates: %w", err)
	}
	var extra any
	if err := decoder.Decode(&extra); err != io.EOF {
		if err == nil {
			return nil, errors.New("memory event payload contains more than one JSON value")
		}
		return nil, fmt.Errorf("decode trailing event payload: %w", err)
	}
	return factsFromCandidates(event.OwnerID, event.ID, event.CreatedAt, event.EventStatus, payload.NormalizedCandidates)
}

// FactsFromHistory derives only the current retrievable facts after replaying
// the immutable owner history. The result is safe to rebuild into ES because
// invalid, archived, merged, superseded, and invalidated facts are filtered.
func FactsFromHistory(events []memory.MemoryEvent, corrections []memory.CorrectionEvent) ([]MemoryFact, error) {
	replay := memory.Replay(events, corrections)
	facts := make([]MemoryFact, 0)
	for _, event := range events {
		eventStatus := replay.EventStatus[event.EventID]
		if eventStatus != "effective" || event.EventType == memory.EventReviewDelete || event.Noop {
			continue
		}
		current, err := factsFromCandidates(event.OwnerID, event.EventID, event.CreatedAt, eventStatus, event.Candidates)
		if err != nil {
			return nil, err
		}
		for index := range current {
			candidate := event.Candidates[current[index].FactIndex]
			status, err := replayFactStatus(candidate, replay.Projection)
			if err != nil {
				return nil, err
			}
			current[index].Status = status
		}
		for _, fact := range current {
			if fact.Status == memory.StatusActive || fact.Status == memory.StatusImproved || fact.Status == memory.StatusRegressed {
				facts = append(facts, fact)
			}
		}
	}
	return facts, nil
}

func factsFromCandidates(ownerID, eventID uint64, createdAt time.Time, eventStatus string, candidates []memory.Candidate) ([]MemoryFact, error) {
	if ownerID == 0 || eventID == 0 || createdAt.IsZero() || !validEventStatus(eventStatus) {
		return nil, errors.New("memory event identity or created_at is invalid")
	}
	facts := make([]MemoryFact, 0, len(candidates))
	for index, candidate := range candidates {
		if candidate.Operation == memory.OperationNoop {
			continue
		}
		if !validCandidate(candidate) {
			return nil, fmt.Errorf("normalized candidate %q is invalid", candidate.CandidateID)
		}
		canonical := candidate.CanonicalFingerprint
		if canonical == "" {
			canonical = candidate.TopicKey
		}
		title := candidate.Title
		if title == "" {
			title = candidate.TopicLabel
		}
		status := memory.StatusActive
		switch candidate.Operation {
		case memory.OperationImprove:
			status = memory.StatusImproved
		case memory.OperationRegression:
			status = memory.StatusRegressed
		}
		content := strings.TrimSpace(strings.Trim(strings.Join([]string{title, candidate.Observation}, ": "), ": "))
		facts = append(facts, MemoryFact{
			OwnerID: ownerID, EventID: eventID, FactIndex: index, SubjectType: candidate.SubjectType,
			CanonicalFingerprint: canonical, Aliases: append([]string(nil), candidate.Aliases...), TopicKey: candidate.TopicKey,
			Title: title, Observation: candidate.Observation, Status: status, EventStatus: eventStatus,
			CreatedAt: createdAt.UTC(), Content: content,
		})
	}
	return facts, nil
}

func replayFactStatus(candidate memory.Candidate, projection memory.Projection) (string, error) {
	if candidate.SubjectType == memory.SubjectTopic {
		topic, ok := projection.Topics[candidate.TopicKey]
		if !ok || !validFactStatus(topic.Status) {
			return "", fmt.Errorf("replayed topic %q is missing or invalid", candidate.TopicKey)
		}
		return topic.Status, nil
	}
	canonical := candidate.CanonicalFingerprint
	if matched, ok := memory.MatchFinding(candidate, projection.Findings); ok {
		canonical = matched
	}
	finding, ok := projection.Findings[canonical]
	if !ok || !validFactStatus(finding.Status) {
		return "", fmt.Errorf("replayed finding %q is missing or invalid", canonical)
	}
	return finding.Status, nil
}

func validCandidate(candidate memory.Candidate) bool {
	switch candidate.Operation {
	case memory.OperationAdd, memory.OperationUpdate, memory.OperationImprove, memory.OperationRegression:
	default:
		return false
	}
	switch candidate.SubjectType {
	case memory.SubjectTopic, memory.SubjectFinding, memory.SubjectStrength, memory.SubjectBehavior, memory.SubjectCommunication, memory.SubjectThinking:
	default:
		return false
	}
	if candidate.TopicKey == "" || candidate.TopicLabel == "" || candidate.Observation == "" {
		return false
	}
	if candidate.SubjectType != memory.SubjectTopic && (candidate.CanonicalFingerprint == "" || candidate.Title == "") {
		return false
	}
	return true
}

func randomLeaseToken() string {
	var raw [16]byte
	if _, err := rand.Read(raw[:]); err != nil {
		return fmt.Sprintf("memory-worker-%d", time.Now().UnixNano())
	}
	return "memory-worker-" + hex.EncodeToString(raw[:])
}

func truncate(value string, max int) string {
	value = strings.TrimSpace(value)
	if len([]rune(value)) <= max {
		return value
	}
	return string([]rune(value)[:max])
}
