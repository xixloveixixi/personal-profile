package memoryretrieve

import (
	"errors"
	"fmt"
	"sort"
	"strings"
	"unicode/utf8"

	"github.com/jiangyixi/personal-profile/backend/internal/memory"
	"github.com/jiangyixi/personal-profile/backend/internal/memoryworker"
)

const (
	DefaultTopK = 5
	MaxTopK     = 50
	MaxQueryLen = 500
	Source      = "mysql_fallback"
)

var ErrInvalidInput = errors.New("invalid memory retrieve input")

type HistorySource interface {
	ListMemoryHistory(ownerID uint64) ([]memory.MemoryEvent, []memory.CorrectionEvent, error)
}

type Hit struct {
	DocumentID           string
	OwnerID              uint64
	EventID              uint64
	FactIndex            int
	SubjectType          string
	CanonicalFingerprint string
	TopicKey             string
	Title                string
	Observation          string
	Status               string
	CreatedAt            string
	Score                float64
}

type Result struct {
	Status string
	Source string
	Reason string
	Hits   []Hit
}

type Retriever struct {
	source HistorySource
}

func New(source HistorySource) (*Retriever, error) {
	if source == nil {
		return nil, errors.New("memory retrieve history source is required")
	}
	return &Retriever{source: source}, nil
}

func (r *Retriever) Retrieve(ownerID uint64, query string, topK int) (Result, error) {
	query = strings.TrimSpace(query)
	if ownerID == 0 || query == "" || utf8.RuneCountInString(query) > MaxQueryLen {
		return Result{}, ErrInvalidInput
	}
	if topK == 0 {
		topK = DefaultTopK
	}
	if topK < 1 || topK > MaxTopK {
		return Result{}, ErrInvalidInput
	}

	events, corrections, err := r.source.ListMemoryHistory(ownerID)
	if err != nil {
		return Result{}, fmt.Errorf("load memory history: %w", err)
	}
	for _, event := range events {
		if event.OwnerID != ownerID {
			return Result{}, errors.New("memory history contains an event outside owner scope")
		}
	}
	for _, correction := range corrections {
		if correction.OwnerID != ownerID {
			return Result{}, errors.New("memory history contains a correction outside owner scope")
		}
	}

	facts, err := memoryworker.FactsFromHistory(events, corrections)
	if err != nil {
		return Result{}, fmt.Errorf("replay memory history: %w", err)
	}
	hits := make([]Hit, 0, len(facts))
	for _, fact := range facts {
		score, matched := scoreFact(fact, query)
		if !matched {
			continue
		}
		hits = append(hits, Hit{
			DocumentID:           fmt.Sprintf("memory:%d:%d:%d", fact.OwnerID, fact.EventID, fact.FactIndex),
			OwnerID:              fact.OwnerID,
			EventID:              fact.EventID,
			FactIndex:            fact.FactIndex,
			SubjectType:          fact.SubjectType,
			CanonicalFingerprint: fact.CanonicalFingerprint,
			TopicKey:             fact.TopicKey,
			Title:                fact.Title,
			Observation:          fact.Observation,
			Status:               fact.Status,
			CreatedAt:            fact.CreatedAt.UTC().Format("2006-01-02T15:04:05.999Z07:00"),
			Score:                score,
		})
	}
	sort.SliceStable(hits, func(i, j int) bool {
		if hits[i].Score != hits[j].Score {
			return hits[i].Score > hits[j].Score
		}
		if hits[i].CreatedAt != hits[j].CreatedAt {
			return hits[i].CreatedAt > hits[j].CreatedAt
		}
		if hits[i].EventID != hits[j].EventID {
			return hits[i].EventID > hits[j].EventID
		}
		return hits[i].FactIndex < hits[j].FactIndex
	})
	if len(hits) > topK {
		hits = hits[:topK]
	}
	if len(hits) == 0 {
		return Result{Status: "no_match", Source: Source, Hits: []Hit{}}, nil
	}
	return Result{Status: "hit", Source: Source, Hits: hits}, nil
}

func scoreFact(fact memoryworker.MemoryFact, query string) (float64, bool) {
	query = normalize(query)
	score := 0.0
	if query == normalize(fact.CanonicalFingerprint) {
		score += 1000
	}
	for _, alias := range fact.Aliases {
		if query == normalize(alias) {
			score += 900
		}
	}
	fields := []struct {
		value  string
		weight float64
	}{
		{fact.Title, 300},
		{fact.TopicKey, 250},
		{fact.Observation, 200},
		{fact.Content, 100},
	}
	for _, field := range fields {
		if strings.Contains(normalize(field.value), query) {
			score += field.weight
		}
	}
	return score, score > 0
}

func normalize(value string) string {
	return strings.ToLower(strings.TrimSpace(value))
}
