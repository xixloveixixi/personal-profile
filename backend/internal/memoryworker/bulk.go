package memoryworker

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/http"
	"net/url"
	"strconv"
	"strings"
	"time"

	"github.com/jiangyixi/personal-profile/backend/internal/memory"
)

func StableDocumentID(ownerID, eventID uint64, factIndex int) (string, error) {
	if ownerID == 0 || eventID == 0 || factIndex < 0 {
		return "", errors.New("memory document identity is invalid")
	}
	return fmt.Sprintf("memory:%d:%d:%d", ownerID, eventID, factIndex), nil
}

func BuildBulkBody(indexAlias string, facts []MemoryFact) (string, error) {
	if !validIndexAlias(indexAlias) {
		return "", errors.New("private memory index alias is invalid")
	}
	var body strings.Builder
	seen := map[string]struct{}{}
	for _, fact := range facts {
		id, err := StableDocumentID(fact.OwnerID, fact.EventID, fact.FactIndex)
		if err != nil {
			return "", err
		}
		if _, ok := seen[id]; ok {
			return "", fmt.Errorf("duplicate memory document ID %q", id)
		}
		seen[id] = struct{}{}
		if fact.SubjectType == "" || fact.CanonicalFingerprint == "" || fact.TopicKey == "" || fact.Title == "" || fact.Observation == "" || !validFactStatus(fact.Status) || !validEventStatus(fact.EventStatus) || fact.CreatedAt.IsZero() {
			return "", errors.New("memory fact required fields are missing")
		}
		aliases := fact.Aliases
		if aliases == nil {
			aliases = []string{}
		}
		document := map[string]any{
			"owner_id":              fact.OwnerID,
			"event_id":              fact.EventID,
			"fact_index":            fact.FactIndex,
			"subject_type":          fact.SubjectType,
			"canonical_fingerprint": fact.CanonicalFingerprint,
			"aliases":               aliases,
			"topic_key":             fact.TopicKey,
			"title":                 fact.Title,
			"observation":           fact.Observation,
			"status":                fact.Status,
			"event_status":          fact.EventStatus,
			"created_at":            fact.CreatedAt.UTC().Format(time.RFC3339Nano),
			"content":               fact.Content,
			"index_version":         "v1",
		}
		metaJSON, err := json.Marshal(map[string]any{"index": map[string]any{"_index": indexAlias, "_id": id}})
		if err != nil {
			return "", err
		}
		documentJSON, err := json.Marshal(document)
		if err != nil {
			return "", err
		}
		body.Write(metaJSON)
		body.WriteByte('\n')
		body.Write(documentJSON)
		body.WriteByte('\n')
	}
	return body.String(), nil
}

func BuildOwnerDeleteBody(ownerID uint64) (string, error) {
	if ownerID == 0 {
		return "", errors.New("memory owner is invalid")
	}
	return buildDeleteByQueryBody([]map[string]any{{"term": map[string]any{"owner_id": ownerID}}})
}

func BuildCorrectionInvalidateBody(ownerID uint64, correction memory.CorrectionEvent) (string, error) {
	if ownerID == 0 || correction.OwnerID != ownerID || correction.CorrectionEventID == 0 {
		return "", errors.New("memory correction identity is invalid")
	}
	if correction.CorrectionType != memory.CorrectionMarkInvalid && correction.CorrectionType != memory.CorrectionArchive && correction.CorrectionType != memory.CorrectionMerge {
		return "", errors.New("correction type cannot be applied as index invalidation")
	}
	filters := []map[string]any{{"term": map[string]any{"owner_id": ownerID}}}
	key := strings.TrimSpace(correction.TargetKey)
	if key == "" {
		return "", errors.New("correction target key is empty")
	}
	switch correction.TargetType {
	case "memory_event":
		eventID, err := strconv.ParseUint(key, 10, 64)
		if err != nil || eventID == 0 {
			return "", errors.New("memory event correction target is invalid")
		}
		filters = append(filters, map[string]any{"term": map[string]any{"event_id": eventID}})
	case memory.SubjectFinding:
		filters = append(filters, map[string]any{"term": map[string]any{"canonical_fingerprint": key}})
	case memory.SubjectTopic:
		filters = append(filters, map[string]any{"term": map[string]any{"topic_key": key}})
	default:
		return "", errors.New("correction target type is invalid")
	}
	return buildDeleteByQueryBody(filters)
}

func buildDeleteByQueryBody(filters []map[string]any) (string, error) {
	if len(filters) == 0 {
		return "", errors.New("delete by query filters are required")
	}
	body, err := json.Marshal(map[string]any{"query": map[string]any{"bool": map[string]any{"filter": filters}}})
	if err != nil {
		return "", fmt.Errorf("encode delete by query: %w", err)
	}
	return string(body), nil
}

func validFactStatus(value string) bool {
	switch value {
	case "active", "improved", "regressed", "archived", "invalid", "merged":
		return true
	default:
		return false
	}
}

func validEventStatus(value string) bool {
	switch value {
	case "effective", "superseded", "invalidated":
		return true
	default:
		return false
	}
}

func validIndexAlias(value string) bool {
	value = strings.TrimSpace(value)
	return value != "" && !strings.ContainsAny(value, "/ \t\r\n") && !strings.HasPrefix(value, "public_") && value != "knowledge_vectors"
}

// HTTPBulkSink is the minimal real Elasticsearch transport used by the
// standalone worker. The response is accepted only when every item succeeds.
type HTTPBulkSink struct {
	BaseURL string
	Client  *http.Client
	APIKey  string
}

func NewHTTPBulkSink(baseURL, apiKey string) (*HTTPBulkSink, error) {
	trimmed := strings.TrimRight(strings.TrimSpace(baseURL), "/")
	parsed, err := url.Parse(trimmed)
	if err != nil || parsed.Scheme == "" || parsed.Host == "" {
		return nil, errors.New("Elasticsearch URL must be an absolute URL")
	}
	return &HTTPBulkSink{BaseURL: trimmed, Client: &http.Client{Timeout: 15 * time.Second}, APIKey: strings.TrimSpace(apiKey)}, nil
}

func (s *HTTPBulkSink) Bulk(ctx context.Context, indexAlias, body string, expectedItems int) error {
	if !validIndexAlias(indexAlias) || expectedItems <= 0 {
		return errors.New("invalid Elasticsearch bulk request")
	}
	request, err := http.NewRequestWithContext(ctx, http.MethodPost, s.BaseURL+"/"+url.PathEscape(indexAlias)+"/_bulk", strings.NewReader(body))
	if err != nil {
		return err
	}
	request.Header.Set("Content-Type", "application/x-ndjson")
	if s.APIKey != "" {
		request.Header.Set("Authorization", "ApiKey "+s.APIKey)
	}
	client := s.Client
	if client == nil {
		client = http.DefaultClient
	}
	response, err := client.Do(request)
	if err != nil {
		return err
	}
	defer response.Body.Close()
	if response.StatusCode < 200 || response.StatusCode >= 300 {
		_, _ = io.Copy(io.Discard, response.Body)
		return fmt.Errorf("Elasticsearch bulk returned HTTP %d", response.StatusCode)
	}
	var payload struct {
		Errors bool             `json:"errors"`
		Items  []map[string]any `json:"items"`
	}
	if err := json.NewDecoder(response.Body).Decode(&payload); err != nil {
		return fmt.Errorf("decode Elasticsearch bulk response: %w", err)
	}
	if payload.Errors || len(payload.Items) != expectedItems {
		return errors.New("Elasticsearch bulk response contains item errors")
	}
	for _, item := range payload.Items {
		for _, operation := range item {
			if value, ok := operation.(map[string]any); ok && value["error"] != nil {
				return errors.New("Elasticsearch bulk response contains an item error")
			}
		}
	}
	return nil
}

func (s *HTTPBulkSink) DeleteByQuery(ctx context.Context, indexAlias, body string) error {
	if !validIndexAlias(indexAlias) || strings.TrimSpace(body) == "" {
		return errors.New("invalid Elasticsearch delete by query request")
	}
	request, err := http.NewRequestWithContext(ctx, http.MethodPost, s.BaseURL+"/"+url.PathEscape(indexAlias)+"/_delete_by_query?conflicts=proceed", strings.NewReader(body))
	if err != nil {
		return err
	}
	request.Header.Set("Content-Type", "application/json")
	if s.APIKey != "" {
		request.Header.Set("Authorization", "ApiKey "+s.APIKey)
	}
	client := s.Client
	if client == nil {
		client = http.DefaultClient
	}
	response, err := client.Do(request)
	if err != nil {
		return err
	}
	defer response.Body.Close()
	if response.StatusCode < 200 || response.StatusCode >= 300 {
		_, _ = io.Copy(io.Discard, response.Body)
		return fmt.Errorf("Elasticsearch delete by query returned HTTP %d", response.StatusCode)
	}
	var payload struct {
		TimedOut bool              `json:"timed_out"`
		Failures []json.RawMessage `json:"failures"`
	}
	if err := json.NewDecoder(response.Body).Decode(&payload); err != nil {
		return fmt.Errorf("decode Elasticsearch delete by query response: %w", err)
	}
	if payload.TimedOut || len(payload.Failures) > 0 {
		return errors.New("Elasticsearch delete by query response contains failures")
	}
	return nil
}
