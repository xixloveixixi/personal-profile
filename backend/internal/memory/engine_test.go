package memory

import (
	"errors"
	"fmt"
	"strings"
	"testing"
	"time"
)

var testHash = strings.Repeat("a", 64)

func testContext() ValidationContext {
	return ValidationContext{ReviewID: 1, QuestionOwnership: map[uint64]bool{11: true, 12: true}, CitationAllowlist: map[string]bool{"answer:question:11": true, "answer:question:12": true}}
}

func testEvidence(questionID uint64) []Evidence {
	return []Evidence{{QuestionID: questionID, CitationKey: fmt.Sprintf("answer:question:%d", questionID), EvidenceType: "answer", Quote: "可复核的回答证据"}}
}

func findingCandidate(operation, fingerprint string, questionID uint64) Candidate {
	return Candidate{CandidateID: operation + "-" + fingerprint, Operation: operation, SubjectType: SubjectFinding, TopicKey: "go-concurrency", TopicLabel: "Go 并发", CanonicalFingerprint: fingerprint, Title: "失败边界不足", Observation: "回答没有说明失败后的恢复路径", Confidence: .8, Severity: "medium", Evidence: testEvidence(questionID), SourceReviewID: 1}
}

func topicCandidate(operation string, delta float64, questionID uint64) Candidate {
	return Candidate{CandidateID: operation, Operation: operation, SubjectType: SubjectTopic, TopicKey: "go-concurrency", TopicLabel: "Go 并发", Observation: "本次回答的主题证据", MasteryDelta: delta, Confidence: .8, Severity: "none", Evidence: testEvidence(questionID), SourceReviewID: 1}
}

func testEvent(id, sequence, review uint64, eventType string, candidates ...Candidate) MemoryEvent {
	return MemoryEvent{EventID: id, OwnerID: 7, OwnerSequence: sequence, ReviewID: review, EventType: eventType, Candidates: candidates, CreatedAt: time.Unix(int64(sequence), 0).UTC()}
}

func TestValidationTable(t *testing.T) {
	tests := []struct {
		name      string
		candidate Candidate
		code      string
		accepted  int
	}{
		{"valid add", findingCandidate(OperationAdd, "f", 11), "", 1},
		{"delta out of range", topicCandidate(OperationUpdate, 10.01, 11), "mastery_delta_invalid", 0},
		{"improve requires positive delta", topicCandidate(OperationImprove, 0, 11), "operation_delta_mismatch", 0},
		{"regression requires negative delta", topicCandidate(OperationRegression, 0, 11), "operation_delta_mismatch", 0},
		{"evidence-backed noop", findingCandidate(OperationNoop, "insufficient", 11), "", 1},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			result := ValidateAndNormalizeCandidates([]Candidate{tt.candidate}, testContext())
			if len(result.Accepted) != tt.accepted {
				t.Fatalf("accepted=%d rejected=%+v", len(result.Accepted), result.Rejected)
			}
			if tt.code != "" && (len(result.Rejected) != 1 || result.Rejected[0].Code != tt.code) {
				t.Fatalf("rejected=%+v want=%s", result.Rejected, tt.code)
			}
		})
	}
}

func TestValidationRejectsQuestionCitationAndContinuesBatch(t *testing.T) {
	badQuestion := findingCandidate(OperationAdd, "bad-question", 99)
	badCitation := findingCandidate(OperationAdd, "bad-citation", 11)
	badCitation.Evidence[0].CitationKey = "answer:question:999"
	good := findingCandidate(OperationAdd, "good", 11)
	result := ValidateAndNormalizeCandidates([]Candidate{badQuestion, badCitation, good}, testContext())
	if len(result.Accepted) != 1 || len(result.Rejected) != 2 || result.Accepted[0].CanonicalFingerprint != "good" {
		t.Fatalf("result=%+v", result)
	}
	if result.Rejected[0].Code != "question_not_owned" || result.Rejected[1].Code != "citation_not_allowed" {
		t.Fatalf("rejected=%+v", result.Rejected)
	}
	built, err := BuildEvent(BuildEventInput{Identity: EventIdentity{OwnerID: 7, ReviewID: 1, NormalizedInputHash: testHash, MemorySchemaVersion: "v1"}, EventID: 1, OwnerSequence: 1, EventType: EventReviewApply, Validation: testContext(), Candidates: []Candidate{badQuestion}})
	if err != nil || !built.Event.Noop || built.Event.RejectedCandidateCount != 1 {
		t.Fatalf("event=%+v err=%v", built.Event, err)
	}
}

func TestDuplicateSameReviewDedupesTimesSeenButAccumulatesEvidence(t *testing.T) {
	first := findingCandidate(OperationAdd, "same", 11)
	second := findingCandidate(OperationUpdate, "same", 12)
	result := ValidateAndNormalizeCandidates([]Candidate{first, second}, testContext())
	if len(result.Accepted) != 1 || len(result.Accepted[0].Evidence) != 2 {
		t.Fatalf("normalized=%+v", result.Accepted)
	}
	projection := Replay([]MemoryEvent{testEvent(1, 1, 1, EventReviewApply, first, second)}, nil).Projection.Findings["same"]
	if projection.TimesSeen != 1 || projection.EvidenceCount != 2 {
		t.Fatalf("projection=%+v", projection)
	}
}

func TestMatchFindingUsesFingerprintAliasAndSafeText(t *testing.T) {
	findings := map[string]FindingProjection{"canonical": {CanonicalFingerprint: "canonical", SubjectType: SubjectFinding, TopicKey: "topic", Aliases: []string{"旧表达"}, Title: "失败边界", Observation: "恢复方案"}}
	if key, ok := MatchFinding(Candidate{CanonicalFingerprint: "canonical"}, findings); !ok || key != "canonical" {
		t.Fatalf("fingerprint=%q,%v", key, ok)
	}
	if key, ok := MatchFinding(Candidate{CanonicalFingerprint: "旧表达"}, findings); !ok || key != "canonical" {
		t.Fatalf("alias=%q,%v", key, ok)
	}
	if _, ok := MatchFinding(Candidate{CanonicalFingerprint: "other", SubjectType: SubjectFinding, TopicKey: "different", Title: "失败边界", Observation: "恢复方案"}, findings); ok {
		t.Fatal("different topic must not match")
	}
}

func TestReplayOperationsTable(t *testing.T) {
	tests := []struct {
		name    string
		prior   []MemoryEvent
		current Candidate
		want    string
	}{
		{"ADD", nil, findingCandidate(OperationAdd, "f", 11), StatusActive},
		{"UPDATE", []MemoryEvent{testEvent(1, 1, 1, EventReviewApply, findingCandidate(OperationAdd, "f", 11))}, findingCandidate(OperationUpdate, "f", 12), StatusActive},
		{"IMPROVE", []MemoryEvent{testEvent(1, 1, 1, EventReviewApply, findingCandidate(OperationAdd, "f", 11))}, findingCandidate(OperationImprove, "f", 12), StatusImproved},
		{"REGRESSION", []MemoryEvent{testEvent(1, 1, 1, EventReviewApply, findingCandidate(OperationImprove, "f", 11))}, findingCandidate(OperationRegression, "f", 12), StatusRegressed},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			events := append([]MemoryEvent{}, tt.prior...)
			events = append(events, testEvent(uint64(len(events)+1), uint64(len(events)+1), 2, EventReviewApply, tt.current))
			if got := Replay(events, nil).Projection.Findings["f"].Status; got != tt.want {
				t.Fatalf("status=%q want=%q", got, tt.want)
			}
		})
	}
}

func TestAllSubjectsNoopDoNotChangeProjection(t *testing.T) {
	for _, subject := range []string{SubjectTopic, SubjectFinding, SubjectStrength, SubjectBehavior, SubjectCommunication, SubjectThinking} {
		t.Run(subject, func(t *testing.T) {
			candidate := findingCandidate(OperationNoop, "noop-"+subject, 11)
			candidate.SubjectType = subject
			candidate.Severity = "none"
			if subject == SubjectTopic {
				candidate.CanonicalFingerprint, candidate.Title = "", ""
			}
			before := Replay(nil, nil).Projection
			after := Replay([]MemoryEvent{testEvent(1, 1, 1, EventReviewApply, candidate)}, nil).Projection
			if len(after.Topics) != len(before.Topics) || len(after.Findings) != len(before.Findings) {
				t.Fatalf("noop changed projection=%+v", after)
			}
		})
	}
}

func TestTopicClampAndOwnerSequence(t *testing.T) {
	first := topicCandidate(OperationAdd, 10, 11)
	second := topicCandidate(OperationUpdate, 10, 12)
	got := Replay([]MemoryEvent{testEvent(2, 2, 2, EventReviewApply, second), testEvent(1, 1, 1, EventReviewApply, first)}, nil).Projection.Topics["go-concurrency"]
	if got.MasteryScore != 70 || got.TimesSeen != 2 || got.LastEventID != 2 {
		t.Fatalf("topic=%+v", got)
	}
	clamped := Replay([]MemoryEvent{testEvent(1, 1, 1, EventReviewApply, first), testEvent(2, 2, 2, EventReviewApply, second), testEvent(3, 3, 3, EventReviewApply, second), testEvent(4, 4, 4, EventReviewApply, second), testEvent(5, 5, 5, EventReviewApply, second), testEvent(6, 6, 6, EventReviewApply, second)}, nil).Projection.Topics["go-concurrency"]
	if clamped.MasteryScore != 100 {
		t.Fatalf("score=%v", clamped.MasteryScore)
	}
}

func TestRetryIdempotencyAndConflict(t *testing.T) {
	input := BuildEventInput{Identity: EventIdentity{OwnerID: 7, ReviewID: 1, NormalizedInputHash: testHash, MemorySchemaVersion: "v1"}, EventID: 1, OwnerSequence: 1, EventType: EventReviewApply, Validation: testContext(), Candidates: []Candidate{findingCandidate(OperationAdd, "f", 11)}}
	first, err := BuildEvent(input)
	if err != nil {
		t.Fatal(err)
	}
	input.EventID, input.OwnerSequence, input.ExistingEvents = 99, 99, []MemoryEvent{first.Event}
	retry, err := BuildEvent(input)
	if err != nil || !retry.Replayed || retry.Event.EventID != 1 {
		t.Fatalf("retry=%+v err=%v", retry, err)
	}
	input.Candidates[0].Observation = "changed payload"
	if _, err := BuildEvent(input); !errors.Is(err, ErrIdempotencyConflict) {
		t.Fatalf("err=%v", err)
	}
}

func TestReplacementDeletionAndCorrections(t *testing.T) {
	old := testEvent(10, 10, 1, EventReviewApply, findingCandidate(OperationAdd, "old", 11))
	replacement := testEvent(20, 20, 1, EventReviewReplace, findingCandidate(OperationAdd, "new", 12))
	replacement.SupersedesEventIDs = []uint64{10}
	deletion := testEvent(30, 30, 1, EventReviewDelete)
	deletion.InvalidatesEventIDs = []uint64{20}
	result := Replay([]MemoryEvent{replacement, deletion, old}, nil)
	if result.EventStatus[10] != "superseded" || result.EventStatus[20] != "invalidated" || len(result.Projection.Findings) != 0 {
		t.Fatalf("result=%+v", result)
	}
	base := testEvent(1, 1, 1, EventReviewApply, findingCandidate(OperationAdd, "f", 11))
	archive := CorrectionEvent{CorrectionEventID: 2, OwnerID: 7, OwnerSequence: 2, CorrectionType: CorrectionArchive, TargetType: "finding", TargetKey: "f"}
	invalid := CorrectionEvent{CorrectionEventID: 3, OwnerID: 7, OwnerSequence: 3, CorrectionType: CorrectionMarkInvalid, TargetType: "finding", TargetKey: "f"}
	target := testEvent(4, 4, 2, EventReviewApply, findingCandidate(OperationAdd, "target", 12))
	merge := CorrectionEvent{CorrectionEventID: 5, OwnerID: 7, OwnerSequence: 5, CorrectionType: CorrectionMerge, TargetType: "finding", TargetKey: "f", MergeTargetFingerprint: "target"}
	merged := Replay([]MemoryEvent{base, target}, []CorrectionEvent{archive, invalid, merge})
	if merged.Projection.Findings["f"].Status != StatusMerged || merged.Projection.Findings["target"].TimesSeen != 2 {
		t.Fatalf("merged=%+v", merged.Projection.Findings)
	}
	restored := Replay([]MemoryEvent{base}, []CorrectionEvent{archive, CorrectionEvent{CorrectionEventID: 3, OwnerID: 7, OwnerSequence: 3, CorrectionType: CorrectionRestore, TargetType: "finding", TargetKey: "f", ReversalOfCorrectionID: 2}})
	if restored.Projection.Findings["f"].Status != StatusActive {
		t.Fatalf("restored=%+v", restored.Projection.Findings["f"])
	}
}

func TestDecodeRejectsUnknownFields(t *testing.T) {
	data := []byte("[{\"candidateId\":\"x\",\"unknown\":true}]")
	if _, err := DecodeCandidates(data); err == nil {
		t.Fatal("expected unknown field error")
	}
}
