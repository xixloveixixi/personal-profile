package memoryworker

import (
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"

	"github.com/jiangyixi/personal-profile/backend/internal/memory"
)

func TestHTTPBulkSinkAcceptsSuccessfulResponse(t *testing.T) {
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Path != "/private_interview_memory_current/_bulk" || r.Header.Get("Content-Type") != "application/x-ndjson" {
			http.Error(w, "unexpected request", http.StatusBadRequest)
			return
		}
		w.Header().Set("Content-Type", "application/json")
		_, _ = w.Write([]byte(`{"errors":false,"items":[{"index":{"status":201}}]}`))
	}))
	defer server.Close()
	sink, err := NewHTTPBulkSink(server.URL, "")
	if err != nil {
		t.Fatal(err)
	}
	fact := MemoryFact{OwnerID: 7, EventID: 42, FactIndex: 0, SubjectType: "finding", CanonicalFingerprint: "error-boundary", TopicKey: "go", Title: "错误边界", Observation: "缺少错误边界", Status: "active", EventStatus: "effective", CreatedAt: fixedNow()}
	body, err := BuildBulkBody(DefaultIndexAlias, []MemoryFact{fact})
	if err != nil {
		t.Fatal(err)
	}
	if err := sink.Bulk(t.Context(), DefaultIndexAlias, body, 1); err != nil {
		t.Fatalf("Bulk() error = %v", err)
	}
}

func TestHTTPBulkSinkRejectsItemErrors(t *testing.T) {
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "application/json")
		_, _ = w.Write([]byte(`{"errors":true,"items":[{"index":{"status":400,"error":{"type":"mapper_parsing_exception"}}}]}`))
	}))
	defer server.Close()
	sink, err := NewHTTPBulkSink(server.URL, "")
	if err != nil {
		t.Fatal(err)
	}
	err = sink.Bulk(t.Context(), DefaultIndexAlias, strings.TrimSpace("{}\n")+"\n", 1)
	if err == nil || !strings.Contains(err.Error(), "item errors") {
		t.Fatalf("Bulk() error = %v", err)
	}
}

func TestBuildCorrectionInvalidateBodyScopesOwnerAndTarget(t *testing.T) {
	body, err := BuildCorrectionInvalidateBody(7, memory.CorrectionEvent{CorrectionEventID: 11, OwnerID: 7, CorrectionType: memory.CorrectionMarkInvalid, TargetType: memory.SubjectFinding, TargetKey: "error-boundary"})
	if err != nil {
		t.Fatal(err)
	}
	if !strings.Contains(body, `"owner_id":7`) || !strings.Contains(body, `"canonical_fingerprint":"error-boundary"`) {
		t.Fatalf("delete body = %s", body)
	}
}

func TestHTTPDeleteByQueryAcceptsSuccessfulResponse(t *testing.T) {
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Path != "/private_interview_memory_current/_delete_by_query" || r.URL.Query().Get("conflicts") != "proceed" || r.Header.Get("Content-Type") != "application/json" {
			http.Error(w, "unexpected request", http.StatusBadRequest)
			return
		}
		w.Header().Set("Content-Type", "application/json")
		_, _ = w.Write([]byte(`{"timed_out":false,"failures":[]}`))
	}))
	defer server.Close()
	sink, err := NewHTTPBulkSink(server.URL, "")
	if err != nil {
		t.Fatal(err)
	}
	body, err := BuildOwnerDeleteBody(7)
	if err != nil {
		t.Fatal(err)
	}
	if err := sink.DeleteByQuery(t.Context(), DefaultIndexAlias, body); err != nil {
		t.Fatalf("DeleteByQuery() error = %v", err)
	}
}

func TestHTTPDeleteByQueryRejectsFailures(t *testing.T) {
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "application/json")
		_, _ = w.Write([]byte(`{"timed_out":true,"failures":[{"reason":"timeout"}]}`))
	}))
	defer server.Close()
	sink, err := NewHTTPBulkSink(server.URL, "")
	if err != nil {
		t.Fatal(err)
	}
	err = sink.DeleteByQuery(t.Context(), DefaultIndexAlias, `{"query":{"match_all":{}}}`)
	if err == nil || !strings.Contains(err.Error(), "contains failures") {
		t.Fatalf("DeleteByQuery() error = %v", err)
	}
}
