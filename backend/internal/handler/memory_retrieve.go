package handler

import (
	"errors"
	"net/http"

	"github.com/gin-gonic/gin"

	"github.com/jiangyixi/personal-profile/backend/internal/memoryretrieve"
	"github.com/jiangyixi/personal-profile/backend/internal/repository"
)

type MemoryRetrieveHandler struct {
	retriever *memoryretrieve.Retriever
}

type memoryRetrieveRequest struct {
	OwnerID uint64 `json:"ownerId"`
	Query   string `json:"query"`
	TopK    int    `json:"topK"`
}

type memoryRetrieveHitDTO struct {
	DocumentID           string  `json:"documentId"`
	OwnerID              uint64  `json:"ownerId"`
	EventID              uint64  `json:"eventId"`
	FactIndex            int     `json:"factIndex"`
	SubjectType          string  `json:"subjectType"`
	CanonicalFingerprint string  `json:"canonicalFingerprint"`
	TopicKey             string  `json:"topicKey"`
	Title                string  `json:"title"`
	Observation          string  `json:"observation"`
	Status               string  `json:"status"`
	CreatedAt            string  `json:"createdAt"`
	Score                float64 `json:"score"`
}

type memoryRetrieveResponse struct {
	Status string                 `json:"status"`
	Source string                 `json:"source"`
	Reason *string                `json:"reason"`
	Hits   []memoryRetrieveHitDTO `json:"hits"`
}

func NewMemoryRetrieveHandler(repo *repository.MemoryPersistenceRepo) (*MemoryRetrieveHandler, error) {
	retriever, err := memoryretrieve.New(repo)
	if err != nil {
		return nil, err
	}
	return &MemoryRetrieveHandler{retriever: retriever}, nil
}

func (h *MemoryRetrieveHandler) Retrieve(c *gin.Context) {
	var req memoryRetrieveRequest
	if err := c.ShouldBindJSON(&req); err != nil {
		Fail(c, http.StatusBadRequest, 40001, "Retrieve 请求格式非法")
		return
	}
	result, err := h.retriever.Retrieve(req.OwnerID, req.Query, req.TopK)
	if errors.Is(err, memoryretrieve.ErrInvalidInput) {
		Fail(c, http.StatusBadRequest, 40001, "Retrieve 查询参数非法")
		return
	}
	if err != nil {
		Fail(c, http.StatusServiceUnavailable, 50000, "MySQL fallback 暂不可用")
		return
	}
	hits := make([]memoryRetrieveHitDTO, 0, len(result.Hits))
	for _, hit := range result.Hits {
		hits = append(hits, memoryRetrieveHitDTO{
			DocumentID: hit.DocumentID, OwnerID: hit.OwnerID, EventID: hit.EventID, FactIndex: hit.FactIndex,
			SubjectType: hit.SubjectType, CanonicalFingerprint: hit.CanonicalFingerprint, TopicKey: hit.TopicKey,
			Title: hit.Title, Observation: hit.Observation, Status: hit.Status, CreatedAt: hit.CreatedAt, Score: hit.Score,
		})
	}
	OK(c, memoryRetrieveResponse{Status: result.Status, Source: result.Source, Hits: hits})
}
