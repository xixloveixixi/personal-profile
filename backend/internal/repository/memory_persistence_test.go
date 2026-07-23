package repository

import (
	"encoding/json"
	"errors"
	"strings"
	"testing"
	"time"

	"github.com/jiangyixi/personal-profile/backend/internal/memory"
)

func TestBuildEventModelSerializesPayloadAndValidationSummary(t *testing.T) {
	input := memory.BuildEventInput{
		Identity: memory.EventIdentity{
			ReviewID: 41, NormalizedInputHash: strings.Repeat("a", 64), MemorySchemaVersion: "memory-v1",
		},
		EventID: 11, OwnerSequence: 7, RunID: "run-41", CreatedAt: time.Date(2026, 7, 23, 1, 2, 3, 456000000, time.FixedZone("CST", 8*60*60)),
		Candidates: []memory.Candidate{
			{CandidateID: "accepted-1", Operation: memory.OperationAdd, SubjectType: memory.SubjectFinding, TopicKey: "go", TopicLabel: "Go", CanonicalFingerprint: "error-handling", Title: "错误处理", Observation: "缺少错误边界说明", Severity: "medium", Confidence: .8, SourceReviewID: 41, Evidence: []memory.Evidence{{QuestionID: 9, CitationKey: "answer:question:9", EvidenceType: "answer", Quote: "未说明错误处理"}}},
			{CandidateID: "rejected-1", Operation: memory.OperationAdd, SubjectType: memory.SubjectFinding, TopicKey: "go", TopicLabel: "Go", CanonicalFingerprint: "bad", Title: "无效", Observation: "引用不允许", Severity: "low", Confidence: .8, SourceReviewID: 41, Evidence: []memory.Evidence{{QuestionID: 9, CitationKey: "not-allowlisted", EvidenceType: "answer", Quote: "不应落库"}}},
		},
		Validation: memory.ValidationContext{ReviewID: 41, QuestionOwnership: map[uint64]bool{9: true}, CitationAllowlist: map[string]bool{"answer:question:9": true}},
	}
	row, result, err := BuildEventModel(7, input)
	if err != nil {
		t.Fatalf("BuildEventModel() error = %v", err)
	}
	if result.Replayed || row.OwnerID != 7 || row.CreatedAt.Location() != time.UTC {
		t.Fatalf("owner/time binding = owner %d, location %s", row.OwnerID, row.CreatedAt.Location())
	}
	var payload struct {
		Candidates []memory.Candidate `json:"normalizedCandidates"`
		ReviewID   uint64             `json:"sourceReviewId"`
		Questions  []uint64           `json:"sourceQuestionIds"`
	}
	if err := json.Unmarshal(row.Payload, &payload); err != nil {
		t.Fatalf("payload is not JSON: %v", err)
	}
	if len(payload.Candidates) != 1 || payload.Candidates[0].CandidateID != "accepted-1" || payload.ReviewID != 41 || len(payload.Questions) != 1 || payload.Questions[0] != 9 {
		t.Fatalf("payload = %#v", payload)
	}
	var summary struct {
		Accepted int `json:"acceptedCount"`
		Rejected int `json:"rejectedCount"`
		Items    []struct {
			CandidateID string `json:"candidateId"`
			Code        string `json:"code"`
			Reason      string `json:"reason"`
		} `json:"rejected"`
	}
	if err := json.Unmarshal(row.ValidationSummary, &summary); err != nil {
		t.Fatalf("validation_summary is not JSON: %v", err)
	}
	if summary.Accepted != 1 || summary.Rejected != 1 || len(summary.Items) != 1 || summary.Items[0].CandidateID != "rejected-1" || summary.Items[0].Code != "citation_not_allowed" || len([]rune(summary.Items[0].Reason)) > 512 {
		t.Fatalf("validation summary = %#v", summary)
	}
}

func TestBuildEventModelBindsAndRejectsOwnerMismatch(t *testing.T) {
	input := memory.BuildEventInput{Identity: memory.EventIdentity{OwnerID: 8, ReviewID: 1, NormalizedInputHash: strings.Repeat("b", 64), MemorySchemaVersion: "v1"}, EventID: 1, OwnerSequence: 1, RunID: "run"}
	if _, _, err := BuildEventModel(7, input); !errors.Is(err, ErrMemoryOwnerMismatch) {
		t.Fatalf("owner mismatch error = %v", err)
	}
	input.Identity.OwnerID = 0
	row, _, err := BuildEventModel(7, input)
	if err != nil {
		t.Fatalf("owner injection error = %v", err)
	}
	wantKey := "7:1:" + strings.Repeat("b", 64) + ":v1"
	if row.OwnerID != 7 || row.IdempotencyKey != wantKey {
		t.Fatalf("row owner/idempotency = %d/%q", row.OwnerID, row.IdempotencyKey)
	}
}

func TestFindMemoryIdempotencyQueriesIncludeOwner(t *testing.T) {
	if memoryIdempotencyWhereClause != "owner_id = ? AND idempotency_key = ?" {
		t.Fatalf("idempotency predicate lost owner scope: %q", memoryIdempotencyWhereClause)
	}
}

func TestCorrectionOutboxOperationPolicy(t *testing.T) {
	for _, correctionType := range []string{memory.CorrectionMarkInvalid, memory.CorrectionArchive, memory.CorrectionMerge} {
		if got := correctionOutboxOperation(correctionType); got != "INDEX_INVALIDATE" {
			t.Fatalf("correction %s operation = %q", correctionType, got)
		}
	}
	if got := correctionOutboxOperation(memory.CorrectionRestore); got != "OWNER_REBUILD" {
		t.Fatalf("restore operation = %q", got)
	}
}
