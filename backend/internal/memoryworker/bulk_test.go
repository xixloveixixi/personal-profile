package memoryworker

import (
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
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
