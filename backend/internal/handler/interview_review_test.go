package handler

import (
	"encoding/json"
	"strings"
	"testing"
)

func TestNormalizeInterviewReviewDeleteIDs(t *testing.T) {
	got, err := normalizeInterviewReviewDeleteIDs([]uint64{41, 42, 41})
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if len(got) != 2 || got[0] != 41 || got[1] != 42 {
		t.Fatalf("normalized ids = %#v, want [41 42]", got)
	}
}

func TestNormalizeInterviewReviewDeleteIDsRejectsInvalidInput(t *testing.T) {
	tests := []struct {
		name string
		ids  []uint64
	}{
		{name: "empty", ids: nil},
		{name: "zero", ids: []uint64{0}},
		{name: "too many", ids: make([]uint64, maxInterviewReviewBatchDeleteSize+1)},
	}

	for _, test := range tests {
		t.Run(test.name, func(t *testing.T) {
			if _, err := normalizeInterviewReviewDeleteIDs(test.ids); err == nil {
				t.Fatal("expected validation error")
			}
		})
	}
}

func TestValidResumeCitation(t *testing.T) {
	tests := []struct {
		name  string
		key   string
		title string
		want  bool
	}{
		{name: "current chunk", key: "resume:current:0", title: "简历片段 1", want: true},
		{name: "hashed chunk", key: "resume:93a6be4a456466e3be6b077cc80b3986b3bef08d2346bc5d67e030950e7a0779:2", title: "简历片段 3", want: true},
		{name: "legacy summary", key: "resume:summary", title: "本次简历", want: true},
		{name: "forged summary title", key: "resume:summary", title: "简历片段 1", want: false},
		{name: "forged chunk title", key: "resume:current:0", title: "本次简历", want: false},
		{name: "invalid chunk index", key: "resume:current:not-a-number", title: "简历片段 1", want: false},
		{name: "missing source id", key: "resume::0", title: "简历片段 1", want: false},
		{name: "wrong prefix", key: "notion:current:0", title: "简历片段 1", want: false},
	}

	for _, test := range tests {
		t.Run(test.name, func(t *testing.T) {
			if got := validResumeCitation(test.key, test.title); got != test.want {
				t.Fatalf("validResumeCitation(%q, %q) = %v, want %v", test.key, test.title, got, test.want)
			}
		})
	}
}

func TestValidateAgentRetrievalTrace(t *testing.T) {
	valid := agentRunTraceSummary{
		QuestionCount: 2, HitCount: 1, NoMatchCount: 1, QueryVersion: interviewRetrievalQueryVersion,
		Notion: agentRetrievalTraceSource{HitCount: 1, NoMatchCount: 1, SelectedCount: 2},
		Resume: agentRetrievalTraceSource{HitCount: 1, NoMatchCount: 1, SelectedCount: 1},
	}
	if err := validateAgentRetrievalTrace(valid, 2); err != nil {
		t.Fatalf("valid trace rejected: %v", err)
	}

	invalid := valid
	invalid.QueryVersion = "other-version"
	if err := validateAgentRetrievalTrace(invalid, 2); err == nil {
		t.Fatal("expected query version validation error")
	}

	invalid = valid
	invalid.Notion.SelectedCount = 7
	if err := validateAgentRetrievalTrace(invalid, 2); err == nil {
		t.Fatal("expected selected count validation error")
	}
}

func TestRedactedRetrievalSummaryContainsOnlyCounters(t *testing.T) {
	trace := agentRunTraceSummary{
		QuestionCount: 1, HitCount: 1, QueryVersion: interviewRetrievalQueryVersion,
		Notion: agentRetrievalTraceSource{HitCount: 1, SelectedCount: 2},
		Resume: agentRetrievalTraceSource{NoMatchCount: 1},
	}
	payload, err := json.Marshal(redactedRetrievalSummary(trace, 3))
	if err != nil {
		t.Fatalf("marshal summary: %v", err)
	}
	encoded := string(payload)
	if strings.Contains(encoded, "content") || strings.Contains(encoded, "sourceKey") || strings.Contains(encoded, "url") {
		t.Fatalf("summary contains non-redacted fields: %s", encoded)
	}
	if !strings.Contains(encoded, `"queryVersion":"fixed-labeled-v1"`) || !strings.Contains(encoded, `"selectedCount":2`) {
		t.Fatalf("summary omitted expected counters: %s", encoded)
	}
}
