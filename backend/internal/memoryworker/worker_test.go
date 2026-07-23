package memoryworker

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"strings"
	"testing"
	"time"

	"github.com/jiangyixi/personal-profile/backend/internal/memory"
	"github.com/jiangyixi/personal-profile/backend/internal/model"
)

type fakeStore struct {
	owners    []uint64
	items     map[uint64][]*model.TransactionalOutbox
	leased    map[uint64]model.TransactionalOutbox
	completed []string
	failed    []fakeFailure
}

type fakeFailure struct {
	ownerID   uint64
	outboxID  uint64
	errorType string
	status    string
}

func (s *fakeStore) ListReadyMemoryOutboxOwners(time.Time) ([]uint64, error) {
	return append([]uint64(nil), s.owners...), nil
}

func (s *fakeStore) LeaseNextMemoryOutbox(ownerID uint64, _ time.Time, token string, _ time.Duration) (*model.TransactionalOutbox, error) {
	items := s.items[ownerID]
	if len(items) == 0 {
		return nil, ErrNoWork
	}
	item := *items[0]
	s.items[ownerID] = items[1:]
	item.LeaseToken = &token
	if s.leased == nil {
		s.leased = map[uint64]model.TransactionalOutbox{}
	}
	s.leased[ownerID] = item
	return &item, nil
}

func (s *fakeStore) CompleteMemoryOutbox(ownerID, outboxID uint64, token string, _ time.Time) error {
	s.completed = append(s.completed, strings.Join([]string{stringValue(ownerID), stringValue(outboxID), token}, ":"))
	return nil
}

func (s *fakeStore) FailMemoryOutbox(ownerID, outboxID uint64, _ string, errorType, _ string, _ time.Time) error {
	status := "retry"
	if item, ok := s.leased[ownerID]; ok && item.ID == outboxID && item.Attempts >= 20 {
		status = "dead_letter"
	}
	s.failed = append(s.failed, fakeFailure{ownerID: ownerID, outboxID: outboxID, errorType: errorType, status: status})
	return nil
}

type fakeEventSource struct {
	events             map[string]model.MemoryEvent
	historyEvents      []memory.MemoryEvent
	historyCorrections []memory.CorrectionEvent
	corrections        map[uint64]memory.CorrectionEvent
}

func (s fakeEventSource) GetMemoryEvent(ownerID, eventID uint64) (model.MemoryEvent, error) {
	event, ok := s.events[stringValue(ownerID)+":"+stringValue(eventID)]
	if !ok {
		return model.MemoryEvent{}, errors.New("event not found")
	}
	return event, nil
}

func (s fakeEventSource) ListMemoryHistory(ownerID uint64) ([]memory.MemoryEvent, []memory.CorrectionEvent, error) {
	return append([]memory.MemoryEvent(nil), s.historyEvents...), append([]memory.CorrectionEvent(nil), s.historyCorrections...), nil
}

func (s fakeEventSource) GetMemoryCorrection(ownerID, correctionID uint64) (memory.CorrectionEvent, error) {
	correction, ok := s.corrections[correctionID]
	if !ok {
		return memory.CorrectionEvent{}, errors.New("correction not found")
	}
	return correction, nil
}

type fakeSink struct {
	err          error
	deleteErr    error
	aliases      []string
	bodies       []string
	expected     []int
	deleteBodies []string
}

func (s *fakeSink) Bulk(_ context.Context, alias, body string, expected int) error {
	s.aliases = append(s.aliases, alias)
	s.bodies = append(s.bodies, body)
	s.expected = append(s.expected, expected)
	return s.err
}

func (s *fakeSink) DeleteByQuery(_ context.Context, _ string, body string) error {
	s.deleteBodies = append(s.deleteBodies, body)
	return s.deleteErr
}

func TestProcessOnceIndexesAndCompletes(t *testing.T) {
	store := &fakeStore{owners: []uint64{7}, items: map[uint64][]*model.TransactionalOutbox{7: {{ID: 101, OwnerID: 7, AggregateType: "memory_event", OperationType: IndexUpsertOperation, EventID: uint64Ptr(42)}}}}
	sink := &fakeSink{}
	event := testEvent(7, 42, memory.OperationAdd)
	worker, err := New(Config{Store: store, EventSource: fakeEventSource{events: map[string]model.MemoryEvent{"7:42": event}}, Sink: sink, IndexAlias: DefaultIndexAlias, LeaseToken: func() string { return "lease-7" }, Now: fixedNow})
	if err != nil {
		t.Fatal(err)
	}
	processed, err := worker.ProcessOnce(context.Background())
	if err != nil || processed != 1 {
		t.Fatalf("ProcessOnce() = %d, %v", processed, err)
	}
	if len(store.completed) != 1 || len(store.failed) != 0 {
		t.Fatalf("completion/failure = %#v/%#v", store.completed, store.failed)
	}
	if len(sink.bodies) != 1 || !strings.Contains(sink.bodies[0], `"_id":"memory:7:42:0"`) || sink.expected[0] != 1 {
		t.Fatalf("bulk request = %#v/%#v", sink.bodies, sink.expected)
	}
}

func TestProcessOnceBulkErrorMovesItemToRetry(t *testing.T) {
	store := &fakeStore{owners: []uint64{7}, items: map[uint64][]*model.TransactionalOutbox{7: {{ID: 102, OwnerID: 7, AggregateType: "memory_event", OperationType: IndexUpsertOperation, EventID: uint64Ptr(42)}}}}
	sink := &fakeSink{err: errors.New("ES unavailable")}
	worker := mustWorker(t, store, testEventSource(7, 42), sink)
	processed, err := worker.ProcessOnce(context.Background())
	if err != nil || processed != 1 {
		t.Fatalf("ProcessOnce() = %d, %v", processed, err)
	}
	if len(store.completed) != 0 || len(store.failed) != 1 || store.failed[0].errorType != "elasticsearch_bulk_failed" || store.failed[0].status != "retry" {
		t.Fatalf("failure state = %#v/%#v", store.completed, store.failed)
	}
}

func TestProcessOnceUnsupportedOperationIsNotAcknowledged(t *testing.T) {
	store := &fakeStore{owners: []uint64{7}, items: map[uint64][]*model.TransactionalOutbox{7: {{ID: 103, OwnerID: 7, OperationType: "UNKNOWN_OPERATION", Attempts: 20}}}}
	worker := mustWorker(t, store, fakeEventSource{}, &fakeSink{})
	if _, err := worker.ProcessOnce(context.Background()); err != nil {
		t.Fatal(err)
	}
	if len(store.completed) != 0 || len(store.failed) != 1 || store.failed[0].errorType != "unsupported_operation" || store.failed[0].status != "dead_letter" {
		t.Fatalf("unsupported state = %#v/%#v", store.completed, store.failed)
	}
}

func TestProcessOnceRejectsOwnerMismatch(t *testing.T) {
	store := &fakeStore{owners: []uint64{7}, items: map[uint64][]*model.TransactionalOutbox{7: {{ID: 104, OwnerID: 7, AggregateType: "memory_event", OperationType: IndexUpsertOperation, EventID: uint64Ptr(42)}}}}
	event := testEvent(8, 42, memory.OperationAdd)
	worker := mustWorker(t, store, fakeEventSource{events: map[string]model.MemoryEvent{"7:42": event}}, &fakeSink{})
	if _, err := worker.ProcessOnce(context.Background()); err != nil {
		t.Fatal(err)
	}
	if len(store.completed) != 0 || len(store.failed) != 1 || store.failed[0].errorType != "owner_mismatch" {
		t.Fatalf("owner mismatch state = %#v/%#v", store.completed, store.failed)
	}
}

func TestProcessOnceInvalidatesCorrectionWithOwnerScopedQuery(t *testing.T) {
	store := &fakeStore{owners: []uint64{7}, items: map[uint64][]*model.TransactionalOutbox{7: {{ID: 105, OwnerID: 7, AggregateType: "memory_correction_event", AggregateID: 11, OperationType: IndexInvalidateOperation}}}}
	source := fakeEventSource{corrections: map[uint64]memory.CorrectionEvent{11: {CorrectionEventID: 11, OwnerID: 7, CorrectionType: memory.CorrectionMarkInvalid, TargetType: memory.SubjectFinding, TargetKey: "error-boundary"}}}
	sink := &fakeSink{}
	worker := mustWorker(t, store, source, sink)
	if processed, err := worker.ProcessOnce(context.Background()); err != nil || processed != 1 {
		t.Fatalf("ProcessOnce() = %d, %v", processed, err)
	}
	if len(store.completed) != 1 || len(sink.deleteBodies) != 1 || len(sink.bodies) != 0 {
		t.Fatalf("completion/delete/bulk = %#v/%#v/%#v", store.completed, sink.deleteBodies, sink.bodies)
	}
	if !strings.Contains(sink.deleteBodies[0], `"owner_id":7`) || !strings.Contains(sink.deleteBodies[0], `"canonical_fingerprint":"error-boundary"`) {
		t.Fatalf("delete query is not owner scoped: %s", sink.deleteBodies[0])
	}
}

func TestProcessOnceRebuildsRestoredOwnerFacts(t *testing.T) {
	store := &fakeStore{owners: []uint64{7}, items: map[uint64][]*model.TransactionalOutbox{7: {{ID: 106, OwnerID: 7, AggregateType: "memory_correction_event", AggregateID: 12, OperationType: OwnerRebuildOperation}}}}
	initial := testDomainEvent(7, 42, 1, "error-boundary")
	corrections := []memory.CorrectionEvent{
		{CorrectionEventID: 11, OwnerID: 7, OwnerSequence: 2, CorrectionType: memory.CorrectionMarkInvalid, TargetType: memory.SubjectFinding, TargetKey: "error-boundary"},
		{CorrectionEventID: 12, OwnerID: 7, OwnerSequence: 3, CorrectionType: memory.CorrectionRestore, TargetType: memory.SubjectFinding, TargetKey: "error-boundary", ReversalOfCorrectionID: 11},
	}
	source := fakeEventSource{historyEvents: []memory.MemoryEvent{initial}, historyCorrections: corrections, corrections: map[uint64]memory.CorrectionEvent{12: corrections[1]}}
	sink := &fakeSink{}
	worker := mustWorker(t, store, source, sink)
	if processed, err := worker.ProcessOnce(context.Background()); err != nil || processed != 1 {
		t.Fatalf("ProcessOnce() = %d, %v", processed, err)
	}
	if len(sink.deleteBodies) != 1 || len(sink.bodies) != 1 || !strings.Contains(sink.bodies[0], `"_id":"memory:7:42:0"`) {
		t.Fatalf("rebuild requests = %#v/%#v", sink.deleteBodies, sink.bodies)
	}
	if !strings.Contains(sink.deleteBodies[0], `"owner_id":7`) || len(store.completed) != 1 {
		t.Fatalf("rebuild owner/completion = %s/%#v", sink.deleteBodies[0], store.completed)
	}
}

func TestProcessOnceRebuildRejectsForeignHistory(t *testing.T) {
	store := &fakeStore{owners: []uint64{7}, items: map[uint64][]*model.TransactionalOutbox{7: {{ID: 107, OwnerID: 7, AggregateType: "memory_correction_event", AggregateID: 12, OperationType: OwnerRebuildOperation}}}}
	foreign := testDomainEvent(8, 42, 1, "foreign")
	source := fakeEventSource{historyEvents: []memory.MemoryEvent{foreign}, corrections: map[uint64]memory.CorrectionEvent{12: {CorrectionEventID: 12, OwnerID: 7, CorrectionType: memory.CorrectionRestore, TargetType: memory.SubjectFinding, TargetKey: "foreign", ReversalOfCorrectionID: 11}}}
	worker := mustWorker(t, store, source, &fakeSink{})
	if _, err := worker.ProcessOnce(context.Background()); err != nil {
		t.Fatal(err)
	}
	if len(store.completed) != 0 || len(store.failed) != 1 || store.failed[0].errorType != "owner_mismatch" {
		t.Fatalf("foreign history state = %#v/%#v", store.completed, store.failed)
	}
}

func TestFactsFromHistoryFiltersInvalidAndArchivedFacts(t *testing.T) {
	event := testDomainEvent(7, 42, 1, "invalid-finding")
	event.Candidates = append(event.Candidates, testCandidate("archived-finding", "归档事实"))
	corrections := []memory.CorrectionEvent{
		{CorrectionEventID: 11, OwnerID: 7, OwnerSequence: 2, CorrectionType: memory.CorrectionMarkInvalid, TargetType: memory.SubjectFinding, TargetKey: "invalid-finding"},
		{CorrectionEventID: 12, OwnerID: 7, OwnerSequence: 3, CorrectionType: memory.CorrectionArchive, TargetType: memory.SubjectFinding, TargetKey: "archived-finding"},
	}
	facts, err := FactsFromHistory([]memory.MemoryEvent{event}, corrections)
	if err != nil || len(facts) != 0 {
		t.Fatalf("filtered facts = %#v, %v", facts, err)
	}
}

func TestFactsFromEventSkipsNoopAndBuildBulkBodyIsStable(t *testing.T) {
	event := testEvent(7, 42, memory.OperationNoop)
	event.Payload = eventPayload(t, []memory.Candidate{{CandidateID: "noop", Operation: memory.OperationNoop, SubjectType: memory.SubjectFinding, TopicKey: "go", TopicLabel: "Go", CanonicalFingerprint: "noop", Title: "Noop", Observation: "无变化", Severity: "none"}, {CandidateID: "add", Operation: memory.OperationAdd, SubjectType: memory.SubjectFinding, TopicKey: "go", TopicLabel: "Go", CanonicalFingerprint: "error-boundary", Title: "错误边界", Observation: "缺少错误边界", Severity: "medium"}})
	facts, err := FactsFromEvent(event)
	if err != nil || len(facts) != 1 || facts[0].FactIndex != 1 {
		t.Fatalf("facts = %#v, %v", facts, err)
	}
	body, err := BuildBulkBody(DefaultIndexAlias, facts)
	if err != nil || !strings.HasSuffix(body, "\n") || !strings.Contains(body, `"_id":"memory:7:42:1"`) {
		t.Fatalf("bulk body = %q, %v", body, err)
	}
}

func TestStableDocumentIDRejectsInvalidIdentity(t *testing.T) {
	if _, err := StableDocumentID(0, 1, 0); err == nil {
		t.Fatal("expected invalid owner error")
	}
	if got, err := StableDocumentID(7, 42, 0); err != nil || got != "memory:7:42:0" {
		t.Fatalf("stable ID = %q, %v", got, err)
	}
}

func mustWorker(t *testing.T, store *fakeStore, source MemoryEventSource, sink IndexSink) *Worker {
	t.Helper()
	worker, err := New(Config{Store: store, EventSource: source, Sink: sink, IndexAlias: DefaultIndexAlias, LeaseToken: func() string { return "lease-test" }, Now: fixedNow})
	if err != nil {
		t.Fatal(err)
	}
	return worker
}

func testEvent(ownerID, eventID uint64, operation string) model.MemoryEvent {
	return model.MemoryEvent{ID: eventID, OwnerID: ownerID, EventStatus: "effective", CreatedAt: fixedNow(), Payload: eventPayloadMust([]memory.Candidate{{CandidateID: "candidate", Operation: operation, SubjectType: memory.SubjectFinding, TopicKey: "go", TopicLabel: "Go", CanonicalFingerprint: "error-boundary", Title: "错误边界", Observation: "缺少错误边界", Severity: "medium"}})}
}

func testEventSource(ownerID, eventID uint64) fakeEventSource {
	return fakeEventSource{events: map[string]model.MemoryEvent{stringValue(ownerID) + ":" + stringValue(eventID): testEvent(ownerID, eventID, memory.OperationAdd)}}
}

func testDomainEvent(ownerID, eventID, sequence uint64, fingerprint string) memory.MemoryEvent {
	return memory.MemoryEvent{EventID: eventID, OwnerID: ownerID, OwnerSequence: sequence, ReviewID: 1, EventType: memory.EventReviewApply, CreatedAt: fixedNow(), Candidates: []memory.Candidate{testCandidate(fingerprint, fingerprint)}}
}

func testCandidate(fingerprint, title string) memory.Candidate {
	return memory.Candidate{CandidateID: fingerprint, Operation: memory.OperationAdd, SubjectType: memory.SubjectFinding, TopicKey: "go", TopicLabel: "Go", CanonicalFingerprint: fingerprint, Title: title, Observation: title, Severity: "medium", Confidence: 0.8}
}

func eventPayload(t *testing.T, candidates []memory.Candidate) []byte {
	t.Helper()
	return eventPayloadMust(candidates)
}

func eventPayloadMust(candidates []memory.Candidate) []byte {
	payload, _ := json.Marshal(map[string]any{"normalizedCandidates": candidates, "sourceReviewId": 1, "sourceQuestionIds": []uint64{1}})
	return payload
}

func uint64Ptr(value uint64) *uint64 { return &value }

func fixedNow() time.Time { return time.Date(2026, 7, 23, 10, 0, 0, 0, time.UTC) }

func stringValue(value uint64) string {
	return fmt.Sprintf("%d", value)
}
