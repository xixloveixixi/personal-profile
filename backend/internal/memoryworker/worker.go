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
	IndexUpsertOperation = "INDEX_UPSERT"
	DefaultIndexAlias    = "private_interview_memory_current"
	DefaultPollInterval  = 2 * time.Second
	DefaultLeaseDuration = 30 * time.Second
	DefaultMaxPerPoll    = 10
	MaxErrorMessage      = 512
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
}

type IndexSink interface {
	Bulk(ctx context.Context, indexAlias, body string, expectedItems int) error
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
	if item.OperationType != IndexUpsertOperation {
		return w.fail(item, now, "unsupported_operation", fmt.Sprintf("%s: %s", ErrUnsupportedOperation, item.OperationType))
	}
	if item.EventID == nil || *item.EventID == 0 {
		return w.fail(item, now, "event_missing", "INDEX_UPSERT requires event_id")
	}
	event, err := w.eventSource.GetMemoryEvent(item.OwnerID, *item.EventID)
	if err != nil {
		return w.fail(item, now, "event_load_failed", err.Error())
	}
	if event.OwnerID != item.OwnerID || event.ID != *item.EventID {
		return w.fail(item, now, "owner_mismatch", "leased outbox and memory event scope do not match")
	}
	facts, err := FactsFromEvent(event)
	if err != nil {
		return w.fail(item, now, "event_payload_invalid", err.Error())
	}
	if len(facts) > 0 {
		body, err := BuildBulkBody(w.indexAlias, facts)
		if err != nil {
			return w.fail(item, now, "bulk_payload_invalid", err.Error())
		}
		if err := w.sink.Bulk(ctx, w.indexAlias, body, len(facts)); err != nil {
			if ctx.Err() != nil {
				return ctx.Err()
			}
			return w.fail(item, now, "elasticsearch_bulk_failed", err.Error())
		}
	}
	if err := w.store.CompleteMemoryOutbox(item.OwnerID, item.ID, *item.LeaseToken, now); err != nil {
		return fmt.Errorf("complete memory outbox %d: %w", item.ID, err)
	}
	return nil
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
	facts := make([]MemoryFact, 0, len(payload.NormalizedCandidates))
	for index, candidate := range payload.NormalizedCandidates {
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
			OwnerID: event.OwnerID, EventID: event.ID, FactIndex: index, SubjectType: candidate.SubjectType,
			CanonicalFingerprint: canonical, Aliases: append([]string(nil), candidate.Aliases...), TopicKey: candidate.TopicKey,
			Title: title, Observation: candidate.Observation, Status: status, EventStatus: event.EventStatus,
			CreatedAt: event.CreatedAt.UTC(), Content: content,
		})
	}
	return facts, nil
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
