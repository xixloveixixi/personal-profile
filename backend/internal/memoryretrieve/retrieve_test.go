package memoryretrieve

import (
	"errors"
	"testing"
	"time"

	"github.com/jiangyixi/personal-profile/backend/internal/memory"
)

type fakeHistorySource struct {
	events      []memory.MemoryEvent
	corrections []memory.CorrectionEvent
	err         error
}

func (s fakeHistorySource) ListMemoryHistory(uint64) ([]memory.MemoryEvent, []memory.CorrectionEvent, error) {
	return s.events, s.corrections, s.err
}

func testEvent(ownerID, eventID uint64, createdAt time.Time, candidate memory.Candidate) memory.MemoryEvent {
	return memory.MemoryEvent{
		EventID: eventID, OwnerID: ownerID, OwnerSequence: eventID, ReviewID: eventID,
		EventType: memory.EventReviewApply, CreatedAt: createdAt, Candidates: []memory.Candidate{candidate},
	}
}

func testCandidate(fingerprint, title, observation string) memory.Candidate {
	return memory.Candidate{
		CandidateID: "candidate-" + fingerprint, Operation: memory.OperationAdd,
		SubjectType: memory.SubjectFinding, TopicKey: "go", TopicLabel: "Go",
		CanonicalFingerprint: fingerprint, Title: title, Observation: observation,
		Severity: "medium", Confidence: 0.8,
	}
}

func TestRetrieveRanksExactAndRespectsTopK(t *testing.T) {
	when := time.Date(2026, 7, 23, 0, 0, 0, 0, time.UTC)
	source := fakeHistorySource{events: []memory.MemoryEvent{
		testEvent(1, 1, when.Add(-time.Hour), testCandidate("failure-boundary", "Failure boundary", "recovery is unclear")),
		testEvent(1, 2, when, testCandidate("other", "Failure boundary", "another observation")),
	}}
	retriever, err := New(source)
	if err != nil {
		t.Fatal(err)
	}
	result, err := retriever.Retrieve(1, "failure-boundary", 1)
	if err != nil {
		t.Fatal(err)
	}
	if result.Status != "hit" || result.Source != Source || len(result.Hits) != 1 {
		t.Fatalf("unexpected result: %+v", result)
	}
	if result.Hits[0].DocumentID != "memory:1:1:0" {
		t.Fatalf("expected exact canonical match first, got %+v", result.Hits[0])
	}
}

func TestRetrieveFiltersCorrectionsAndOwnerMismatch(t *testing.T) {
	event := testEvent(1, 1, time.Now().UTC(), testCandidate("archived", "Archived", "old finding"))
	retriever, err := New(fakeHistorySource{
		events:      []memory.MemoryEvent{event},
		corrections: []memory.CorrectionEvent{{CorrectionEventID: 7, OwnerID: 1, OwnerSequence: 2, CorrectionType: memory.CorrectionArchive, TargetType: memory.SubjectFinding, TargetKey: "archived"}},
	})
	if err != nil {
		t.Fatal(err)
	}
	result, err := retriever.Retrieve(1, "Archived", 5)
	if err != nil {
		t.Fatal(err)
	}
	if result.Status != "no_match" || len(result.Hits) != 0 {
		t.Fatalf("archived fact leaked into fallback: %+v", result)
	}

	foreignEvent := testEvent(2, 2, time.Now().UTC(), testCandidate("foreign", "Foreign", "other owner"))
	foreignRetriever, err := New(fakeHistorySource{events: []memory.MemoryEvent{foreignEvent}})
	if err != nil {
		t.Fatal(err)
	}
	_, err = foreignRetriever.Retrieve(1, "Foreign", 5)
	if err == nil {
		t.Fatal("expected owner mismatch to fail")
	}
}

func TestRetrieveValidatesInputAndSourceErrors(t *testing.T) {
	retriever, err := New(fakeHistorySource{err: errors.New("mysql down")})
	if err != nil {
		t.Fatal(err)
	}
	if _, err := retriever.Retrieve(0, "query", 5); !errors.Is(err, ErrInvalidInput) {
		t.Fatalf("expected invalid owner, got %v", err)
	}
	if _, err := retriever.Retrieve(1, "query", 51); !errors.Is(err, ErrInvalidInput) {
		t.Fatalf("expected invalid topK, got %v", err)
	}
	if _, err := retriever.Retrieve(1, "query", 5); err == nil {
		t.Fatal("expected history source error")
	}
}
