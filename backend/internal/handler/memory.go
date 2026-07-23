package handler

import (
	"encoding/json"
	"errors"
	"net/http"
	"strconv"
	"strings"
	"time"

	"github.com/gin-gonic/gin"

	"github.com/jiangyixi/personal-profile/backend/internal/memory"
	"github.com/jiangyixi/personal-profile/backend/internal/model"
	"github.com/jiangyixi/personal-profile/backend/internal/repository"
)

type MemoryHandler struct {
	repo *repository.MemoryPersistenceRepo
}

func NewMemoryHandler(repo *repository.MemoryPersistenceRepo) *MemoryHandler {
	return &MemoryHandler{repo: repo}
}

type memoryTopicDTO struct {
	TopicKey      string  `json:"topicKey"`
	TopicLabel    string  `json:"topicLabel"`
	MasteryScore  float64 `json:"masteryScore"`
	Confidence    float64 `json:"confidence"`
	Trend         string  `json:"trend"`
	Status        string  `json:"status"`
	TimesSeen     uint    `json:"timesSeen"`
	EvidenceCount uint    `json:"evidenceCount"`
	FirstSeenAt   *string `json:"firstSeenAt"`
	LastSeenAt    *string `json:"lastSeenAt"`
	LastEventID   *uint64 `json:"lastEventId"`
}

type memoryFindingDTO struct {
	CanonicalFingerprint  string   `json:"canonicalFingerprint"`
	SubjectType           string   `json:"subjectType"`
	Title                 string   `json:"title"`
	Observation           string   `json:"observation,omitempty"`
	Status                string   `json:"status"`
	Severity              string   `json:"severity"`
	Confidence            float64  `json:"confidence"`
	TimesSeen             uint     `json:"timesSeen"`
	EvidenceCount         uint     `json:"evidenceCount"`
	Aliases               []string `json:"aliases"`
	MergedIntoFingerprint *string  `json:"mergedIntoFingerprint"`
	FirstSeenAt           *string  `json:"firstSeenAt"`
	LastSeenAt            *string  `json:"lastSeenAt"`
	LastEventID           *uint64  `json:"lastEventId"`
}

type memoryEventDTO struct {
	EventID                uint64 `json:"eventId"`
	OwnerSequence          uint64 `json:"ownerSequence"`
	ReviewID               uint64 `json:"reviewId"`
	EventType              string `json:"eventType"`
	EventStatus            string `json:"eventStatus"`
	NormalizedInputHash    string `json:"normalizedInputHash"`
	MemorySchemaVersion    string `json:"memorySchemaVersion"`
	CandidateCount         uint16 `json:"candidateCount"`
	AcceptedCandidateCount uint16 `json:"acceptedCandidateCount"`
	RejectedCandidateCount uint16 `json:"rejectedCandidateCount"`
	ValidationSummary      any    `json:"validationSummary"`
	CreatedAt              string `json:"createdAt"`
}

type memoryCorrectionDTO struct {
	CorrectionEventID      uint64  `json:"correctionEventId"`
	OwnerSequence          uint64  `json:"ownerSequence"`
	CorrectionType         string  `json:"correctionType"`
	TargetType             string  `json:"targetType"`
	TargetKey              string  `json:"targetKey"`
	MergeTargetFingerprint *string `json:"mergeTargetFingerprint"`
	ReversalOfCorrectionID *uint64 `json:"reversalOfCorrectionEventId"`
	Reason                 string  `json:"reason"`
	CreatedAt              string  `json:"createdAt"`
}

type memoryOutboxDTO struct {
	OutboxID         uint64  `json:"outboxId"`
	EventID          *uint64 `json:"eventId"`
	OperationType    string  `json:"operationType"`
	Status           string  `json:"status"`
	Attempts         uint16  `json:"attempts"`
	NextRetryAt      *string `json:"nextRetryAt"`
	LeaseExpiresAt   *string `json:"leaseExpiresAt"`
	LastErrorType    *string `json:"lastErrorType"`
	LastErrorMessage *string `json:"lastErrorMessage"`
	CreatedAt        string  `json:"createdAt"`
	UpdatedAt        string  `json:"updatedAt"`
}

type memoryCorrectionReq struct {
	CorrectionType         string  `json:"correctionType"`
	TargetType             string  `json:"targetType"`
	TargetKey              string  `json:"targetKey"`
	MergeTargetFingerprint *string `json:"mergeTargetFingerprint"`
	ReversalOfCorrectionID *uint64 `json:"reversalOfCorrectionEventId"`
	Reason                 string  `json:"reason"`
}

func (h *MemoryHandler) GetProfile(c *gin.Context) {
	page, pageSize, err := parseMemoryPagination(c)
	if err != nil {
		Fail(c, http.StatusBadRequest, 40001, err.Error())
		return
	}
	includeTopics, includeFindings, err := parseMemoryIncludes(c.Query("include"))
	if err != nil {
		Fail(c, http.StatusBadRequest, 40001, err.Error())
		return
	}
	if !validMemoryFindingStatus(c.Query("findingStatus")) || !validMemorySubjectType(c.Query("subjectType")) {
		Fail(c, http.StatusBadRequest, 40001, "画像筛选参数非法")
		return
	}
	result, err := h.repo.GetMemoryProfile(getOwnerIDFromContext(c), repository.MemoryProfileFilters{
		TopicKey: c.Query("topicKey"), FindingStatus: c.Query("findingStatus"), SubjectType: c.Query("subjectType"),
		Page: page, PageSize: pageSize, IncludeTopics: includeTopics, IncludeFindings: includeFindings,
	})
	if err != nil {
		Fail(c, http.StatusInternalServerError, 50000, "画像查询失败")
		return
	}
	topics := make([]memoryTopicDTO, 0, len(result.Topics))
	for _, topic := range result.Topics {
		topics = append(topics, memoryTopicToDTO(topic))
	}
	findings := make([]memoryFindingDTO, 0, len(result.Findings))
	for _, finding := range result.Findings {
		findings = append(findings, memoryFindingToDTO(finding))
	}
	OK(c, gin.H{"topics": topics, "findings": findings, "page": result.Page, "pageSize": result.PageSize, "totalTopics": result.TotalTopics, "totalFindings": result.TotalFindings, "projectionVersion": result.ProjectionVersion, "replayedAt": result.ReplayedAt.UTC().Format(time.RFC3339)})
}

func (h *MemoryHandler) ListEvents(c *gin.Context) {
	page, pageSize, err := parseMemoryPagination(c)
	if err != nil {
		Fail(c, http.StatusBadRequest, 40001, err.Error())
		return
	}
	var reviewID *uint64
	if raw := strings.TrimSpace(c.Query("reviewId")); raw != "" {
		value, parseErr := strconv.ParseUint(raw, 10, 64)
		if parseErr != nil || value == 0 {
			Fail(c, http.StatusBadRequest, 40001, "reviewId 参数非法")
			return
		}
		reviewID = &value
	}
	if !validMemoryEventType(c.Query("eventType")) || !validMemoryEventStatus(c.Query("effective")) {
		Fail(c, http.StatusBadRequest, 40001, "事件筛选参数非法")
		return
	}
	pageResult, err := h.repo.ListMemoryEvents(getOwnerIDFromContext(c), repository.MemoryEventFilters{ReviewID: reviewID, EventType: c.Query("eventType"), Effective: c.Query("effective"), Page: page, PageSize: pageSize})
	if err != nil {
		Fail(c, http.StatusInternalServerError, 50000, "事件查询失败")
		return
	}
	items := make([]memoryEventDTO, 0, len(pageResult.Items))
	for _, item := range pageResult.Items {
		items = append(items, memoryEventDTO{EventID: item.EventID, OwnerSequence: item.OwnerSequence, ReviewID: item.ReviewID, EventType: item.EventType, EventStatus: item.EventStatus, NormalizedInputHash: item.NormalizedInputHash, MemorySchemaVersion: item.MemorySchemaVersion, CandidateCount: item.CandidateCount, AcceptedCandidateCount: item.AcceptedCandidateCount, RejectedCandidateCount: item.RejectedCandidateCount, ValidationSummary: item.ValidationSummary, CreatedAt: item.CreatedAt.UTC().Format(time.RFC3339)})
	}
	OK(c, gin.H{"items": items, "page": pageResult.Page, "pageSize": pageResult.PageSize, "total": pageResult.Total})
}

func (h *MemoryHandler) ListCorrections(c *gin.Context) {
	page, pageSize, err := parseMemoryPagination(c)
	if err != nil {
		Fail(c, http.StatusBadRequest, 40001, err.Error())
		return
	}
	var reviewID *uint64
	if raw := strings.TrimSpace(c.Query("reviewId")); raw != "" {
		value, parseErr := strconv.ParseUint(raw, 10, 64)
		if parseErr != nil || value == 0 {
			Fail(c, http.StatusBadRequest, 40001, "reviewId 参数非法")
			return
		}
		reviewID = &value
	}
	if !validMemoryCorrectionType(c.Query("correctionType")) || !validMemoryCorrectionTarget(c.Query("targetType")) {
		Fail(c, http.StatusBadRequest, 40001, "修正筛选参数非法")
		return
	}
	pageResult, err := h.repo.ListMemoryCorrections(getOwnerIDFromContext(c), repository.MemoryCorrectionFilters{ReviewID: reviewID, CorrectionType: c.Query("correctionType"), TargetType: c.Query("targetType"), Page: page, PageSize: pageSize})
	if err != nil {
		Fail(c, http.StatusInternalServerError, 50000, "修正记录查询失败")
		return
	}
	items := make([]memoryCorrectionDTO, 0, len(pageResult.Items))
	for _, item := range pageResult.Items {
		items = append(items, memoryCorrectionDTO{CorrectionEventID: item.CorrectionEventID, OwnerSequence: item.OwnerSequence, CorrectionType: item.CorrectionType, TargetType: item.TargetType, TargetKey: item.TargetKey, MergeTargetFingerprint: item.MergeTargetFingerprint, ReversalOfCorrectionID: item.ReversalOfCorrectionID, Reason: item.Reason, CreatedAt: item.CreatedAt.UTC().Format(time.RFC3339)})
	}
	OK(c, gin.H{"items": items, "page": pageResult.Page, "pageSize": pageResult.PageSize, "total": pageResult.Total})
}

func (h *MemoryHandler) CreateCorrection(c *gin.Context) {
	key := c.GetHeader("Idempotency-Key")
	if !validMemoryIdempotencyKey(key) {
		Fail(c, http.StatusBadRequest, 40001, "Idempotency-Key 必填且必须为 1-128 个 ASCII 可打印字符")
		return
	}
	var req memoryCorrectionReq
	if err := c.ShouldBindJSON(&req); err != nil {
		Fail(c, http.StatusBadRequest, 40001, "参数错误")
		return
	}
	result, err := h.repo.CreateMemoryCorrection(getOwnerIDFromContext(c), repository.MemoryCorrectionCommand{CorrectionType: req.CorrectionType, TargetType: req.TargetType, TargetKey: req.TargetKey, MergeTargetFingerprint: req.MergeTargetFingerprint, ReversalOfCorrectionID: req.ReversalOfCorrectionID, Reason: req.Reason}, key)
	if err != nil {
		h.failCorrection(c, err)
		return
	}
	data := gin.H{"correctionEventId": result.CorrectionEventID, "ownerSequence": result.OwnerSequence, "correctionType": result.CorrectionType, "projectionVersion": result.ProjectionVersion, "replayed": result.Replayed}
	if result.Replayed {
		OK(c, data)
	} else {
		Created(c, data)
	}
}

func (h *MemoryHandler) ListOutbox(c *gin.Context) {
	page, pageSize, err := parseMemoryPagination(c)
	if err != nil {
		Fail(c, http.StatusBadRequest, 40001, err.Error())
		return
	}
	if !validMemoryOutboxStatus(c.Query("status")) {
		Fail(c, http.StatusBadRequest, 40001, "outbox status 参数非法")
		return
	}
	var eventID *uint64
	if raw := strings.TrimSpace(c.Query("eventId")); raw != "" {
		value, parseErr := strconv.ParseUint(raw, 10, 64)
		if parseErr != nil || value == 0 {
			Fail(c, http.StatusBadRequest, 40001, "eventId 参数非法")
			return
		}
		eventID = &value
	}
	result, err := h.repo.ListMemoryOutbox(getOwnerIDFromContext(c), repository.MemoryOutboxFilters{EventID: eventID, Status: c.Query("status"), Page: page, PageSize: pageSize})
	if err != nil {
		Fail(c, http.StatusInternalServerError, 50000, "outbox 查询失败")
		return
	}
	items := make([]memoryOutboxDTO, 0, len(result.Items))
	for _, item := range result.Items {
		items = append(items, memoryOutboxDTO{OutboxID: item.OutboxID, EventID: item.EventID, OperationType: item.OperationType, Status: item.Status, Attempts: item.Attempts, NextRetryAt: memoryTimePtr(item.NextRetryAt), LeaseExpiresAt: memoryTimePtr(item.LeaseExpiresAt), LastErrorType: item.LastErrorType, LastErrorMessage: item.LastErrorMessage, CreatedAt: item.CreatedAt.UTC().Format(time.RFC3339), UpdatedAt: item.UpdatedAt.UTC().Format(time.RFC3339)})
	}
	OK(c, gin.H{"items": items, "page": result.Page, "pageSize": result.PageSize, "total": result.Total})
}

func (h *MemoryHandler) failCorrection(c *gin.Context, err error) {
	switch {
	case errors.Is(err, repository.ErrMemoryInvalidInput):
		Fail(c, http.StatusBadRequest, 40001, "修正参数非法")
	case errors.Is(err, repository.ErrMemoryCorrectionTarget), errors.Is(err, repository.ErrNotFound):
		Fail(c, http.StatusNotFound, 40400, "修正目标不存在")
	case errors.Is(err, repository.ErrMemoryIdempotencyConflict):
		Fail(c, http.StatusConflict, 40901, "幂等键已绑定不同请求")
	case errors.Is(err, repository.ErrMemoryCorrectionConflict):
		Fail(c, http.StatusConflict, 40902, "修正目标状态不允许该操作")
	default:
		Fail(c, http.StatusInternalServerError, 50000, "修正失败")
	}
}

func memoryTopicToDTO(value model.MemoryTopicMasteryCurrent) memoryTopicDTO {
	return memoryTopicDTO{TopicKey: value.TopicKey, TopicLabel: value.TopicLabel, MasteryScore: value.MasteryScore, Confidence: value.Confidence, Trend: value.Trend, Status: value.Status, TimesSeen: value.TimesSeen, EvidenceCount: value.EvidenceCount, FirstSeenAt: memoryTimePtr(value.FirstSeenAt), LastSeenAt: memoryTimePtr(value.LastSeenAt), LastEventID: value.LastEventID}
}

func memoryFindingToDTO(value model.MemoryFindingCurrent) memoryFindingDTO {
	aliases := []string{}
	if len(value.Aliases) > 0 {
		_ = json.Unmarshal(value.Aliases, &aliases)
	}
	return memoryFindingDTO{CanonicalFingerprint: value.CanonicalFingerprint, SubjectType: value.SubjectType, Title: value.Title, Observation: value.Observation, Status: value.Status, Severity: value.Severity, Confidence: value.Confidence, TimesSeen: value.TimesSeen, EvidenceCount: value.EvidenceCount, Aliases: aliases, MergedIntoFingerprint: value.MergedIntoFingerprint, FirstSeenAt: memoryTimePtr(value.FirstSeenAt), LastSeenAt: memoryTimePtr(value.LastSeenAt), LastEventID: value.LastEventID}
}

func memoryTimePtr(value *time.Time) *string {
	if value == nil {
		return nil
	}
	formatted := value.UTC().Format(time.RFC3339)
	return &formatted
}

func parseMemoryPagination(c *gin.Context) (int, int, error) {
	page, err := parsePositiveQuery(c.Query("page"), 1)
	if err != nil || page < 1 {
		return 0, 0, errors.New("page 参数非法")
	}
	pageSize, err := parsePositiveQuery(c.Query("pageSize"), 20)
	if err != nil || pageSize < 1 || pageSize > 50 {
		return 0, 0, errors.New("pageSize 范围必须为 1-50")
	}
	return page, pageSize, nil
}

func parseMemoryIncludes(value string) (bool, bool, error) {
	if strings.TrimSpace(value) == "" {
		return true, true, nil
	}
	topics, findings := false, false
	for _, item := range strings.Split(value, ",") {
		switch strings.TrimSpace(item) {
		case "topics":
			topics = true
		case "findings", "signals":
			findings = true
		case "timelineSummary":
		default:
			return false, false, errors.New("include 参数非法")
		}
	}
	return topics, findings, nil
}

func validMemoryFindingStatus(value string) bool {
	return value == "" || map[string]bool{"active": true, "improved": true, "regressed": true, "archived": true, "invalid": true, "merged": true}[value]
}
func validMemorySubjectType(value string) bool {
	return value == "" || map[string]bool{memory.SubjectFinding: true, memory.SubjectStrength: true, memory.SubjectBehavior: true, memory.SubjectCommunication: true, memory.SubjectThinking: true}[value]
}
func validMemoryEventType(value string) bool {
	return value == "" || value == memory.EventReviewApply || value == memory.EventReviewReplace || value == memory.EventReviewDelete
}
func validMemoryEventStatus(value string) bool {
	return value == "" || value == "all" || value == "effective" || value == "superseded" || value == "invalidated"
}
func validMemoryCorrectionType(value string) bool {
	return value == "" || value == memory.CorrectionMarkInvalid || value == memory.CorrectionArchive || value == memory.CorrectionMerge || value == memory.CorrectionRestore
}
func validMemoryCorrectionTarget(value string) bool {
	return value == "" || value == memory.SubjectFinding || value == memory.SubjectTopic || value == "memory_event"
}
func validMemoryIdempotencyKey(value string) bool {
	if len(value) == 0 || len(value) > 128 {
		return false
	}
	for i := 0; i < len(value); i++ {
		if value[i] < 0x21 || value[i] > 0x7e {
			return false
		}
	}
	return true
}

func validMemoryOutboxStatus(value string) bool {
	return value == "" || value == "pending" || value == "leased" || value == "sent" || value == "retry" || value == "dead_letter"
}
