package handler

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"mime"
	"mime/multipart"
	"net/http"
	"net/textproto"
	"path/filepath"
	"strconv"
	"strings"
	"time"

	"github.com/gin-gonic/gin"
	"github.com/google/uuid"
	"gorm.io/datatypes"

	"github.com/jiangyixi/personal-profile/backend/internal/config"
	"github.com/jiangyixi/personal-profile/backend/internal/memory"
	"github.com/jiangyixi/personal-profile/backend/internal/model"
	"github.com/jiangyixi/personal-profile/backend/internal/repository"
)

const maxInterviewMaterialSize int64 = 10 * 1024 * 1024
const maxInterviewReviewBatchDeleteSize = 50
const interviewRetrievalQueryVersion = "fixed-labeled-v1"

var errAgentUnavailable = errors.New("agent service unavailable")

type InterviewReviewHandler struct {
	reviewRepo   *repository.InterviewReviewRepo
	questionRepo *repository.InterviewReviewQuestionRepo
	actionRepo   *repository.InterviewReviewActionRepo
	runRepo      *repository.InterviewReviewRunRepo
}

func NewInterviewReviewHandler(
	reviewRepo *repository.InterviewReviewRepo,
	questionRepo *repository.InterviewReviewQuestionRepo,
	actionRepo *repository.InterviewReviewActionRepo,
	runRepo *repository.InterviewReviewRunRepo,
) *InterviewReviewHandler {
	return &InterviewReviewHandler{reviewRepo: reviewRepo, questionRepo: questionRepo, actionRepo: actionRepo, runRepo: runRepo}
}

type interviewReviewListItemDTO struct {
	ID                 uint64  `json:"id"`
	Title              string  `json:"title"`
	Company            string  `json:"company"`
	Position           string  `json:"position"`
	InterviewRound     string  `json:"interviewRound"`
	InterviewDate      *string `json:"interviewDate"`
	Status             string  `json:"status"`
	KnowledgeStatus    string  `json:"knowledgeStatus"`
	QuestionCount      int64   `json:"questionCount"`
	PendingActionCount int64   `json:"pendingActionCount"`
	UpdatedAt          string  `json:"updatedAt"`
}

type interviewReviewQuestionDTO struct {
	ID                         uint64          `json:"id,omitempty"`
	SortOrder                  int             `json:"sortOrder"`
	Question                   string          `json:"question"`
	Answer                     string          `json:"answer"`
	QuestionType               string          `json:"questionType"`
	QuestionTypeSource         string          `json:"questionTypeSource"`
	Analysis                   json.RawMessage `json:"analysis,omitempty"`
	ReferenceAnswer            *string         `json:"referenceAnswer,omitempty"`
	ReferenceAnswerGeneratedAt *string         `json:"referenceAnswerGeneratedAt,omitempty"`
}

type interviewReviewCitationDTO struct {
	ID                 uint64  `json:"id"`
	QuestionID         *uint64 `json:"questionId"`
	ScopeKey           string  `json:"scopeKey"`
	SourceType         string  `json:"sourceType"`
	SourceKey          string  `json:"sourceKey"`
	SourceTitle        string  `json:"sourceTitle"`
	SourceURL          *string `json:"sourceUrl"`
	NotionPageID       *string `json:"notionPageId"`
	SourceLastEditedAt *string `json:"sourceLastEditedAt"`
	ContentHash        *string `json:"contentHash"`
	RetrievedAt        string  `json:"retrievedAt"`
}

type interviewReviewDTO struct {
	ID              uint64                       `json:"id"`
	Title           string                       `json:"title"`
	Company         string                       `json:"company"`
	Position        string                       `json:"position"`
	InterviewRound  string                       `json:"interviewRound"`
	InterviewDate   *string                      `json:"interviewDate"`
	Status          string                       `json:"status"`
	FailureStage    *string                      `json:"failureStage"`
	FailureMessage  *string                      `json:"failureMessage"`
	JDSummary       *string                      `json:"jdSummary"`
	ResumeSummary   json.RawMessage              `json:"resumeSummary"`
	KnowledgeStatus string                       `json:"knowledgeStatus"`
	Report          json.RawMessage              `json:"report"`
	Questions       []interviewReviewQuestionDTO `json:"questions"`
	Citations       []interviewReviewCitationDTO `json:"citations"`
	Actions         []interviewReviewActionDTO   `json:"actions"`
	UpdatedAt       string                       `json:"updatedAt"`
}

type interviewReviewActionDTO struct {
	ID                 uint64          `json:"id"`
	ReviewID           uint64          `json:"reviewId"`
	FindingFingerprint string          `json:"findingFingerprint"`
	ActionType         string          `json:"actionType"`
	Status             string          `json:"status"`
	GoalID             *uint64         `json:"goalId"`
	Title              string          `json:"title"`
	Description        *string         `json:"description"`
	Reason             *string         `json:"reason"`
	Payload            json.RawMessage `json:"payload"`
	Evidence           json.RawMessage `json:"evidence"`
	ResolvedAt         *string         `json:"resolvedAt"`
	CreatedAt          string          `json:"createdAt"`
	UpdatedAt          string          `json:"updatedAt"`
}

type interviewReviewMetadataReq struct {
	Title          string  `json:"title"`
	Company        string  `json:"company"`
	Position       string  `json:"position"`
	InterviewRound string  `json:"interviewRound"`
	InterviewDate  *string `json:"interviewDate"`
}

type interviewReviewBatchDeleteReq struct {
	IDs []uint64 `json:"ids"`
}

type interviewReviewQuestionReq struct {
	ID                 uint64 `json:"id"`
	SortOrder          int    `json:"sortOrder"`
	Question           string `json:"question"`
	Answer             string `json:"answer"`
	QuestionType       string `json:"questionType"`
	QuestionTypeSource string `json:"questionTypeSource"`
}

type interviewReviewDraftReq struct {
	interviewReviewMetadataReq
	JDSummary     *string                      `json:"jdSummary"`
	ResumeSummary *json.RawMessage             `json:"resumeSummary"`
	Questions     []interviewReviewQuestionReq `json:"questions"`
}

type interviewReviewParseResponse struct {
	ID            uint64                       `json:"id"`
	Status        string                       `json:"status"`
	JDSummary     *string                      `json:"jdSummary"`
	ResumeSummary json.RawMessage              `json:"resumeSummary"`
	Questions     []interviewReviewQuestionDTO `json:"questions"`
}

type agentParseResponse struct {
	Questions     []interviewReviewQuestionDTO `json:"questions"`
	JDSummary     *string                      `json:"jdSummary"`
	ResumeSummary json.RawMessage              `json:"resumeSummary"`
}

type agentAnalyzeRequest struct {
	RunID          string                      `json:"runId"`
	OwnerID        uint64                      `json:"ownerId"`
	ReviewID       uint64                      `json:"reviewId"`
	Title          string                      `json:"title"`
	Company        string                      `json:"company"`
	Position       string                      `json:"position"`
	InterviewRound string                      `json:"interviewRound"`
	InterviewDate  *string                     `json:"interviewDate"`
	JDSummary      *string                     `json:"jdSummary"`
	ResumeSummary  json.RawMessage             `json:"resumeSummary"`
	Questions      []agentAnalyzeQuestionInput `json:"questions"`
}

type agentAnalyzeQuestionInput struct {
	QuestionID         uint64 `json:"questionId"`
	SortOrder          int    `json:"sortOrder"`
	Question           string `json:"question"`
	Answer             string `json:"answer"`
	QuestionType       string `json:"questionType"`
	QuestionTypeSource string `json:"questionTypeSource"`
}

type agentAnalyzeResponse struct {
	RunID               string                       `json:"runId"`
	KnowledgeStatus     string                       `json:"knowledgeStatus"`
	KnowledgeSnapshotAt *string                      `json:"knowledgeSnapshotAt"`
	AnalysisVersion     string                       `json:"analysisVersion"`
	Report              json.RawMessage              `json:"report"`
	Questions           []agentAnalyzeQuestionResult `json:"questions"`
	Citations           []agentAnalyzeCitation       `json:"citations"`
	Suggestions         []agentAnalyzeSuggestion     `json:"suggestions"`
	MemoryCandidates    json.RawMessage              `json:"memoryCandidates"`
	Trace               agentRunTraceSummary         `json:"trace"`
}

type agentRunTraceSummary struct {
	QuestionCount    int                       `json:"questionCount"`
	HitCount         int                       `json:"hitCount"`
	NoMatchCount     int                       `json:"noMatchCount"`
	UnavailableCount int                       `json:"unavailableCount"`
	CitationCount    int                       `json:"citationCount"`
	Phase            string                    `json:"phase"`
	LLMCalls         int                       `json:"llmCalls"`
	TokensUsed       *uint                     `json:"tokensUsed"`
	DurationMs       uint64                    `json:"durationMs"`
	PromptVersion    string                    `json:"promptVersion"`
	QueryVersion     string                    `json:"queryVersion"`
	Notion           agentRetrievalTraceSource `json:"notion"`
	Resume           agentRetrievalTraceSource `json:"resume"`
}

type agentRetrievalTraceSource struct {
	HitCount         int `json:"hitCount"`
	NoMatchCount     int `json:"noMatchCount"`
	UnavailableCount int `json:"unavailableCount"`
	SelectedCount    int `json:"selectedCount"`
}

type interviewReviewRunDTO struct {
	ID               uint64          `json:"id"`
	ReviewID         uint64          `json:"reviewId"`
	RunID            string          `json:"runId"`
	RunType          string          `json:"runType"`
	Status           string          `json:"status"`
	PromptVersion    string          `json:"promptVersion"`
	RetrievalSummary json.RawMessage `json:"retrievalSummary"`
	ToolSummary      json.RawMessage `json:"toolSummary"`
	TokensUsed       *uint           `json:"tokensUsed"`
	DurationMs       *uint64         `json:"durationMs"`
	ErrorType        *string         `json:"errorType"`
	ErrorMessage     *string         `json:"errorMessage"`
	StartedAt        string          `json:"startedAt"`
	FinishedAt       *string         `json:"finishedAt"`
}

type agentAnalyzeQuestionResult struct {
	QuestionID uint64          `json:"questionId"`
	Analysis   json.RawMessage `json:"analysis"`
}

type agentAnalyzeFinding struct {
	Fingerprint          string   `json:"fingerprint"`
	Title                string   `json:"title"`
	Observation          string   `json:"observation"`
	EvidenceQuestionIDs  []uint64 `json:"evidenceQuestionIds"`
	EvidenceCitationKeys []string `json:"evidenceCitationKeys"`
	Status               string   `json:"status"`
}

type agentAnalyzeReportBullet struct {
	Title        string   `json:"title"`
	Description  string   `json:"description"`
	CitationKeys []string `json:"citationKeys"`
}

type agentAnalyzeReport struct {
	AverageScore        float64                    `json:"averageScore"`
	OverallSummary      string                     `json:"overallSummary"`
	ReportMarkdown      string                     `json:"reportMarkdown"`
	ExpressionHabits    []string                   `json:"expressionHabits"`
	ThinkingStrengths   []string                   `json:"thinkingStrengths"`
	ThinkingWeaknesses  []string                   `json:"thinkingWeaknesses"`
	HistoricalProgress  []string                   `json:"historicalProgress"`
	PersistentProblems  []string                   `json:"persistentProblems"`
	NewFindings         []string                   `json:"newFindings"`
	Findings            []agentAnalyzeFinding      `json:"findings"`
	Strengths           []agentAnalyzeReportBullet `json:"strengths"`
	Risks               []agentAnalyzeReportBullet `json:"risks"`
	ActionSuggestionIDs []uint64                   `json:"actionSuggestionIds"`
}

type agentAnalyzeCitation struct {
	SourceKey          string  `json:"sourceKey"`
	SourceType         string  `json:"sourceType"`
	SourceTitle        string  `json:"sourceTitle"`
	SourceURL          *string `json:"sourceUrl"`
	NotionPageID       *string `json:"notionPageId"`
	SourceLastEditedAt *string `json:"sourceLastEditedAt"`
	ContentHash        *string `json:"contentHash"`
}

type agentAnalyzeSuggestion struct {
	SuggestionType       string         `json:"suggestionType"`
	FindingFingerprint   string         `json:"findingFingerprint"`
	Title                string         `json:"title"`
	Description          string         `json:"description"`
	Reason               string         `json:"reason"`
	EvidenceQuestionIDs  []uint64       `json:"evidenceQuestionIds"`
	EvidenceCitationKeys []string       `json:"evidenceCitationKeys"`
	Payload              map[string]any `json:"payload"`
}

type interviewReferenceAnswerDTO struct {
	QuestionID      uint64                                `json:"questionId"`
	ReferenceAnswer string                                `json:"referenceAnswer"`
	GeneratedAt     string                                `json:"generatedAt"`
	Citations       []interviewReferenceAnswerCitationDTO `json:"citations"`
}

type interviewReferenceAnswerCitationDTO struct {
	ID          uint64  `json:"id"`
	SourceType  string  `json:"sourceType"`
	SourceTitle string  `json:"sourceTitle"`
	SourceURL   *string `json:"sourceUrl"`
}

type agentReferenceAnswerRequest struct {
	RunID          string          `json:"runId"`
	OwnerID        uint64          `json:"ownerId"`
	ReviewID       uint64          `json:"reviewId"`
	QuestionID     uint64          `json:"questionId"`
	Title          string          `json:"title"`
	Company        string          `json:"company"`
	Position       string          `json:"position"`
	InterviewRound string          `json:"interviewRound"`
	InterviewDate  *string         `json:"interviewDate"`
	JDSummary      *string         `json:"jdSummary"`
	ResumeSummary  json.RawMessage `json:"resumeSummary,omitempty"`
	Question       string          `json:"question"`
	Answer         string          `json:"answer"`
}

type agentReferenceAnswerResponse struct {
	RunID           string                 `json:"runId"`
	QuestionID      uint64                 `json:"questionId"`
	ReferenceAnswer string                 `json:"referenceAnswer"`
	GeneratedAt     string                 `json:"generatedAt"`
	Citations       []agentAnalyzeCitation `json:"citations"`
	Trace           agentRunTraceSummary   `json:"trace"`
}

func (h *InterviewReviewHandler) List(c *gin.Context) {
	page, pageSize, err := parseInterviewPagination(c)
	if err != nil {
		Fail(c, http.StatusBadRequest, 40001, err.Error())
		return
	}

	reviews, total, err := h.reviewRepo.FindPageByOwnerID(getOwnerIDFromContext(c), repository.InterviewReviewListFilters{
		Page: page, PageSize: pageSize, Status: c.Query("status"), Keyword: c.Query("keyword"),
	})
	if err != nil {
		Fail(c, http.StatusInternalServerError, 50000, "查询失败")
		return
	}

	ids := make([]uint64, 0, len(reviews))
	for _, review := range reviews {
		ids = append(ids, review.ID)
	}
	ownerID := getOwnerIDFromContext(c)
	questionCounts, err := h.reviewRepo.CountQuestionsByReviewIDs(ownerID, ids)
	if err != nil {
		Fail(c, http.StatusInternalServerError, 50000, "查询问题数量失败")
		return
	}
	pendingCounts, err := h.actionRepo.CountPendingByReviewIDs(ownerID, ids)
	if err != nil {
		Fail(c, http.StatusInternalServerError, 50000, "查询待确认行动数量失败")
		return
	}

	items := make([]interviewReviewListItemDTO, 0, len(reviews))
	for _, review := range reviews {
		items = append(items, interviewReviewListItemDTO{
			ID: review.ID, Title: review.Title, Company: review.Company, Position: review.Position,
			InterviewRound: review.InterviewRound, InterviewDate: formatDate(review.InterviewDate),
			Status: review.Status, KnowledgeStatus: review.KnowledgeStatus,
			QuestionCount: questionCounts[review.ID], PendingActionCount: pendingCounts[review.ID],
			UpdatedAt: review.UpdatedAt.UTC().Format(time.RFC3339),
		})
	}
	OK(c, gin.H{"items": items, "page": page, "pageSize": pageSize, "total": total})
}

func (h *InterviewReviewHandler) Create(c *gin.Context) {
	var req interviewReviewMetadataReq
	if err := c.ShouldBindJSON(&req); err != nil {
		Fail(c, http.StatusBadRequest, 40001, "参数错误")
		return
	}
	if err := validateReviewMetadata(req); err != nil {
		Fail(c, http.StatusBadRequest, 40001, err.Error())
		return
	}
	interviewDate, err := parseDate(req.InterviewDate)
	if err != nil {
		Fail(c, http.StatusBadRequest, 40001, err.Error())
		return
	}

	review := &model.InterviewReview{
		OwnerID: getOwnerIDFromContext(c), Title: strings.TrimSpace(req.Title), Company: strings.TrimSpace(req.Company),
		Position: strings.TrimSpace(req.Position), InterviewRound: strings.TrimSpace(req.InterviewRound),
		InterviewDate: interviewDate, Status: "draft", KnowledgeStatus: "not_used",
	}
	if err := h.reviewRepo.Create(review); err != nil {
		Fail(c, http.StatusInternalServerError, 50000, "创建失败")
		return
	}
	OK(c, h.toDTO(c, review, nil, nil, nil))
}

func (h *InterviewReviewHandler) Get(c *gin.Context) {
	id, err := parseReviewID(c)
	if err != nil {
		Fail(c, http.StatusBadRequest, 40001, err.Error())
		return
	}
	review, err := h.reviewRepo.FindByIDAndOwnerID(id, getOwnerIDFromContext(c))
	if errors.Is(err, repository.ErrNotFound) {
		Fail(c, http.StatusNotFound, 40400, "复盘不存在")
		return
	}
	if err != nil {
		Fail(c, http.StatusInternalServerError, 50000, "查询失败")
		return
	}
	questions, err := h.questionRepo.FindAllByReviewIDAndOwnerID(id, getOwnerIDFromContext(c))
	if err != nil {
		Fail(c, http.StatusInternalServerError, 50000, "查询问题失败")
		return
	}
	citations, err := h.reviewRepo.FindCitationsByReviewIDAndOwnerID(id, getOwnerIDFromContext(c))
	if err != nil {
		Fail(c, http.StatusInternalServerError, 50000, "查询引用失败")
		return
	}
	actions, err := h.actionRepo.FindByReviewIDAndOwnerID(id, getOwnerIDFromContext(c))
	if err != nil {
		Fail(c, http.StatusInternalServerError, 50000, "查询行动失败")
		return
	}
	OK(c, h.toDTO(c, review, questions, citations, actions))
}

func (h *InterviewReviewHandler) GetRunTrace(c *gin.Context) {
	reviewID, err := parseReviewID(c)
	if err != nil {
		Fail(c, http.StatusBadRequest, 40001, err.Error())
		return
	}
	runID := strings.TrimSpace(c.Param("runId"))
	if runID == "" || len([]rune(runID)) > 96 {
		Fail(c, http.StatusBadRequest, 40001, "runId 格式错误")
		return
	}
	ownerID := getOwnerIDFromContext(c)
	run, err := h.runRepo.FindByRunIDAndOwnerID(ownerID, reviewID, runID)
	if errors.Is(err, repository.ErrNotFound) {
		Fail(c, http.StatusNotFound, 40400, "运行追踪不存在")
		return
	}
	if err != nil {
		Fail(c, http.StatusInternalServerError, 50000, "查询运行追踪失败")
		return
	}
	OK(c, interviewReviewRunDTO{
		ID: run.ID, ReviewID: run.ReviewID, RunID: run.RunID, RunType: run.RunType, Status: run.Status,
		PromptVersion: run.PromptVersion, RetrievalSummary: rawJSON(run.RetrievalSummary), ToolSummary: rawJSON(run.ToolSummary),
		TokensUsed: run.TokensUsed, DurationMs: run.DurationMs, ErrorType: run.ErrorType, ErrorMessage: run.ErrorMessage,
		StartedAt: run.StartedAt.UTC().Format(time.RFC3339), FinishedAt: formatDateTime(run.FinishedAt),
	})
}

func (h *InterviewReviewHandler) Delete(c *gin.Context) {
	id, err := parseReviewID(c)
	if err != nil {
		Fail(c, http.StatusBadRequest, 40001, err.Error())
		return
	}
	if err := h.reviewRepo.DeleteByIDAndOwnerID(id, getOwnerIDFromContext(c)); errors.Is(err, repository.ErrNotFound) {
		Fail(c, http.StatusNotFound, 40400, "复盘不存在")
		return
	} else if err != nil {
		Fail(c, http.StatusInternalServerError, 50000, "删除失败")
		return
	}
	OK(c, gin.H{"id": id})
}

func (h *InterviewReviewHandler) BatchDelete(c *gin.Context) {
	var req interviewReviewBatchDeleteReq
	if err := c.ShouldBindJSON(&req); err != nil {
		Fail(c, http.StatusBadRequest, 40001, "参数错误")
		return
	}
	ids, err := normalizeInterviewReviewDeleteIDs(req.IDs)
	if err != nil {
		Fail(c, http.StatusBadRequest, 40001, err.Error())
		return
	}
	if err := h.reviewRepo.DeleteByIDsAndOwnerID(ids, getOwnerIDFromContext(c)); errors.Is(err, repository.ErrNotFound) {
		Fail(c, http.StatusNotFound, 40400, "复盘不存在")
		return
	} else if err != nil {
		Fail(c, http.StatusInternalServerError, 50000, "批量删除失败")
		return
	}
	OK(c, gin.H{"ids": ids, "count": len(ids)})
}

func (h *InterviewReviewHandler) Analyze(c *gin.Context) {
	h.startAnalysis(c, false)
}

func (h *InterviewReviewHandler) Retry(c *gin.Context) {
	h.startAnalysis(c, true)
}

func (h *InterviewReviewHandler) AcceptAction(c *gin.Context) {
	reviewID, err := parseReviewID(c)
	if err != nil {
		Fail(c, http.StatusBadRequest, 40001, err.Error())
		return
	}
	actionID, err := parseActionID(c)
	if err != nil {
		Fail(c, http.StatusBadRequest, 40001, err.Error())
		return
	}
	var req struct {
		EditedPayload map[string]any `json:"editedPayload"`
		Note          string         `json:"note"`
	}
	if c.Request.ContentLength != 0 {
		if err := c.ShouldBindJSON(&req); err != nil && !errors.Is(err, io.EOF) {
			Fail(c, http.StatusBadRequest, 40001, "参数错误")
			return
		}
	}
	result, err := h.actionRepo.Accept(repository.InterviewReviewActionAcceptInput{OwnerID: getOwnerIDFromContext(c), ReviewID: reviewID, ActionID: actionID, EditedPayload: req.EditedPayload, Note: req.Note})
	if errors.Is(err, repository.ErrNotFound) {
		Fail(c, http.StatusNotFound, 40400, "行动不存在")
		return
	}
	if errors.Is(err, repository.ErrInvalidInterviewReviewActionStatus) {
		Fail(c, http.StatusBadRequest, 40001, "行动当前状态不允许确认")
		return
	}
	if errors.Is(err, repository.ErrInvalidInterviewReviewActionType) {
		Fail(c, http.StatusBadRequest, 40001, "行动 payload 不合法")
		return
	}
	if err != nil {
		Fail(c, http.StatusInternalServerError, 50000, "确认行动失败")
		return
	}
	OK(c, interviewReviewActionAcceptDTO(result))
}

func (h *InterviewReviewHandler) RejectAction(c *gin.Context) {
	reviewID, err := parseReviewID(c)
	if err != nil {
		Fail(c, http.StatusBadRequest, 40001, err.Error())
		return
	}
	actionID, err := parseActionID(c)
	if err != nil {
		Fail(c, http.StatusBadRequest, 40001, err.Error())
		return
	}
	var req struct {
		Reason string `json:"reason"`
	}
	if c.Request.ContentLength != 0 {
		if err := c.ShouldBindJSON(&req); err != nil && !errors.Is(err, io.EOF) {
			Fail(c, http.StatusBadRequest, 40001, "参数错误")
			return
		}
	}
	action, err := h.actionRepo.Reject(getOwnerIDFromContext(c), reviewID, actionID, req.Reason)
	if errors.Is(err, repository.ErrNotFound) {
		Fail(c, http.StatusNotFound, 40400, "行动不存在")
		return
	}
	if errors.Is(err, repository.ErrInvalidInterviewReviewActionStatus) {
		Fail(c, http.StatusBadRequest, 40001, "行动当前状态不允许拒绝")
		return
	}
	if err != nil {
		Fail(c, http.StatusInternalServerError, 50000, "拒绝行动失败")
		return
	}
	OK(c, toInterviewReviewActionDTO(action))
}

func interviewReviewActionAcceptDTO(result *repository.InterviewReviewActionAcceptResult) gin.H {
	response := gin.H{"action": toInterviewReviewActionDTO(result.Action), "applied": gin.H{}}
	applied := response["applied"].(gin.H)
	if result.Goal != nil {
		applied["goal"] = result.Goal.ID
	}
	if result.Plan != nil {
		applied["plan"] = result.Plan.ID
		taskIDs := make([]uint64, len(result.Tasks))
		for i := range result.Tasks {
			taskIDs[i] = result.Tasks[i].ID
		}
		applied["tasks"] = taskIDs
	}
	return response
}

func toInterviewReviewActionDTO(action *model.InterviewReviewAction) interviewReviewActionDTO {
	return interviewReviewActionDTO{ID: action.ID, ReviewID: action.ReviewID, FindingFingerprint: action.FindingFingerprint, ActionType: action.ActionType, Status: action.Status, GoalID: action.GoalID, Title: action.Title, Description: action.Description, Reason: action.Reason, Payload: rawJSON(action.Payload), Evidence: rawJSON(action.Evidence), ResolvedAt: formatDateTime(action.ResolvedAt), CreatedAt: action.CreatedAt.UTC().Format(time.RFC3339), UpdatedAt: action.UpdatedAt.UTC().Format(time.RFC3339)}
}

func (h *InterviewReviewHandler) ReferenceAnswer(c *gin.Context) {
	reviewID, err := parseReviewID(c)
	if err != nil {
		Fail(c, http.StatusBadRequest, 40001, err.Error())
		return
	}
	questionID, err := parseQuestionID(c)
	if err != nil {
		Fail(c, http.StatusBadRequest, 40001, err.Error())
		return
	}
	ownerID := getOwnerIDFromContext(c)
	review, err := h.reviewRepo.FindByIDAndOwnerID(reviewID, ownerID)
	if errors.Is(err, repository.ErrNotFound) {
		Fail(c, http.StatusNotFound, 40400, "复盘不存在")
		return
	}
	if err != nil {
		Fail(c, http.StatusInternalServerError, 50000, "查询复盘失败")
		return
	}
	if review.Status != "completed" {
		Fail(c, http.StatusBadRequest, 40001, "仅已完成的复盘允许生成参考答案")
		return
	}
	question, err := h.questionRepo.FindByIDAndReviewIDAndOwnerID(questionID, reviewID, ownerID)
	if errors.Is(err, repository.ErrNotFound) {
		Fail(c, http.StatusNotFound, 40400, "问题不存在")
		return
	}
	if err != nil {
		Fail(c, http.StatusInternalServerError, 50000, "查询问题失败")
		return
	}
	if question.ReferenceAnswer != nil {
		citations, err := h.reviewRepo.FindCitationsByReviewIDAndOwnerID(reviewID, ownerID)
		if err != nil {
			Fail(c, http.StatusInternalServerError, 50000, "查询引用失败")
			return
		}
		OK(c, buildReferenceAnswerDTO(question, referenceCitations(citations, questionID)))
		return
	}

	runID := uuid.NewString()
	traceStartedAt := time.Now()
	if err := h.runRepo.CreateRunning(ownerID, reviewID, runID, "reference_answer"); err != nil {
		Fail(c, http.StatusInternalServerError, 50000, "创建运行追踪失败")
		return
	}
	traceCompleted := false
	traceFail := func(message string) {
		_ = h.runRepo.Fail(ownerID, reviewID, runID, "reference_answer_error", message, uint64(time.Since(traceStartedAt).Milliseconds()))
	}
	defer func() {
		if !traceCompleted {
			traceFail("参考答案生成失败")
		}
	}()

	agentRequest := agentReferenceAnswerRequest{
		RunID: runID, OwnerID: ownerID, ReviewID: reviewID, QuestionID: questionID,
		Title: review.Title, Company: review.Company, Position: review.Position,
		InterviewRound: review.InterviewRound, InterviewDate: formatDate(review.InterviewDate),
		JDSummary: review.JDSummary, ResumeSummary: rawJSON(review.ResumeSummary),
		Question: question.Question, Answer: question.Answer,
	}
	body, err := json.Marshal(agentRequest)
	if err != nil {
		traceFail("构造参考答案请求失败")
		Fail(c, http.StatusInternalServerError, 50000, "构造参考答案请求失败")
		return
	}
	agentReq, err := http.NewRequestWithContext(c.Request.Context(), http.MethodPost, agentServiceURL()+"/internal/interview-reviews/reference-answer", bytes.NewReader(body))
	if err != nil {
		traceFail("创建参考答案请求失败")
		Fail(c, http.StatusInternalServerError, 50000, "创建参考答案请求失败")
		return
	}
	agentReq.Header.Set("Content-Type", "application/json")
	agentReq.Header.Set("X-Internal-Service-Token", config.AgentServiceInternalToken)
	resp, err := http.DefaultClient.Do(agentReq)
	if err != nil {
		traceFail("Agent 服务不可用")
		Fail(c, http.StatusBadGateway, 50200, "Agent 服务不可用")
		return
	}
	defer resp.Body.Close()
	responseBody, readErr := io.ReadAll(io.LimitReader(resp.Body, 4*1024*1024))
	if readErr != nil {
		traceFail("读取 Agent 响应失败")
		Fail(c, http.StatusBadGateway, 50200, "读取 Agent 响应失败")
		return
	}
	if resp.StatusCode < 200 || resp.StatusCode >= 300 {
		traceFail("Agent 参考答案失败")
		Fail(c, resp.StatusCode, agentStatusBizCode(resp.StatusCode), agentErrorMessage(responseBody, resp.Status))
		return
	}
	var agentResult agentReferenceAnswerResponse
	if err := json.Unmarshal(responseBody, &agentResult); err != nil || agentResult.RunID != runID || validateAgentRetrievalTrace(agentResult.Trace, 1) != nil {
		traceFail("Agent 响应格式错误")
		Fail(c, http.StatusBadGateway, 50200, "Agent 响应格式错误")
		return
	}
	generatedAt, err := parseReferenceGeneratedAt(agentResult, questionID)
	if err != nil {
		traceFail(err.Error())
		Fail(c, http.StatusBadGateway, 50200, err.Error())
		return
	}
	citationInputs, err := referenceCitationInputs(agentResult.Citations, questionID)
	if err != nil {
		traceFail(err.Error())
		Fail(c, http.StatusBadGateway, 50200, err.Error())
		return
	}
	saved, err := h.reviewRepo.SaveReferenceAnswer(ownerID, reviewID, questionID, agentResult.ReferenceAnswer, generatedAt, citationInputs)
	if errors.Is(err, repository.ErrNotFound) {
		traceFail("复盘或问题不存在")
		Fail(c, http.StatusNotFound, 40400, "复盘或问题不存在")
		return
	}
	if errors.Is(err, repository.ErrInterviewReviewInvalidState) {
		traceFail("仅已完成的复盘允许生成参考答案")
		Fail(c, http.StatusBadRequest, 40001, "仅已完成的复盘允许生成参考答案")
		return
	}
	if err != nil {
		traceFail("保存参考答案失败")
		Fail(c, http.StatusInternalServerError, 50000, "保存参考答案失败")
		return
	}
	retrievalSummary, _ := json.Marshal(redactedRetrievalSummary(agentResult.Trace, len(agentResult.Citations)))
	toolSummary, _ := json.Marshal(gin.H{"phase": "reference_answer", "llmCalls": agentResult.Trace.LLMCalls})
	_ = h.runRepo.Complete(ownerID, reviewID, runID, agentResult.Trace.PromptVersion, retrievalSummary, toolSummary, agentResult.Trace.TokensUsed, uint64(time.Since(traceStartedAt).Milliseconds()))
	traceCompleted = true
	OK(c, buildReferenceAnswerDTO(&saved.Question, saved.Citations))
}

func parseQuestionID(c *gin.Context) (uint64, error) {
	id, err := strconv.ParseUint(c.Param("questionId"), 10, 64)
	if err != nil || id == 0 {
		return 0, errors.New("questionId 格式错误")
	}
	return id, nil
}

func parseActionID(c *gin.Context) (uint64, error) {
	id, err := strconv.ParseUint(c.Param("actionId"), 10, 64)
	if err != nil || id == 0 {
		return 0, errors.New("actionId 格式错误")
	}
	return id, nil
}

func parseReferenceGeneratedAt(result agentReferenceAnswerResponse, questionID uint64) (time.Time, error) {
	if result.QuestionID != questionID || strings.TrimSpace(result.ReferenceAnswer) == "" || strings.TrimSpace(result.GeneratedAt) == "" {
		return time.Time{}, errors.New("Agent 参考答案响应格式错误")
	}
	value, err := time.Parse(time.RFC3339, result.GeneratedAt)
	if err != nil {
		return time.Time{}, errors.New("Agent 参考答案时间格式错误")
	}
	return value.UTC(), nil
}

func referenceCitationInputs(citations []agentAnalyzeCitation, questionID uint64) ([]repository.InterviewReviewCitationInput, error) {
	result := make([]repository.InterviewReviewCitationInput, 0, len(citations))
	seen := make(map[string]struct{}, len(citations))
	for _, citation := range citations {
		if !validInterviewCitationType(citation.SourceType) || strings.TrimSpace(citation.SourceKey) == "" || strings.TrimSpace(citation.SourceTitle) == "" {
			return nil, errors.New("Agent 参考答案引用不合法")
		}
		if _, exists := seen[citation.SourceKey]; exists {
			return nil, errors.New("Agent 参考答案包含重复引用")
		}
		seen[citation.SourceKey] = struct{}{}
		switch citation.SourceType {
		case "answer":
			if citation.SourceKey != fmt.Sprintf("answer:question:%d", questionID) || citation.SourceTitle != "本次回答" {
				return nil, errors.New("本次回答引用不在 allowlist")
			}
		case "resume":
			if !validResumeCitation(citation.SourceKey, citation.SourceTitle) {
				return nil, errors.New("本次简历引用不在 allowlist")
			}
		case "ai_general":
			if citation.SourceKey != "ai_general" || citation.SourceTitle != "AI 通用建议" {
				return nil, errors.New("通用建议引用不在 allowlist")
			}
		case "notion":
			if !strings.HasPrefix(citation.SourceKey, "notion:") {
				return nil, errors.New("Notion 引用 source key 不合法")
			}
		}
		if citation.SourceType == "notion" && (citation.NotionPageID == nil || citation.SourceURL == nil || strings.TrimSpace(*citation.NotionPageID) == "" || strings.TrimSpace(*citation.SourceURL) == "") {
			return nil, errors.New("Notion 引用缺少页面元数据")
		}
		var lastEditedAt *time.Time
		if citation.SourceLastEditedAt != nil {
			parsed, err := time.Parse(time.RFC3339, *citation.SourceLastEditedAt)
			if err != nil {
				return nil, errors.New("引用时间格式错误")
			}
			parsed = parsed.UTC()
			lastEditedAt = &parsed
		}
		qid := questionID
		result = append(result, repository.InterviewReviewCitationInput{
			QuestionID: &qid, ScopeKey: fmt.Sprintf("question:%d:reference", questionID),
			SourceType: citation.SourceType, SourceKey: citation.SourceKey, SourceTitle: citation.SourceTitle,
			SourceURL: citation.SourceURL, NotionPageID: citation.NotionPageID, SourceLastEditedAt: lastEditedAt,
			ContentHash: citation.ContentHash, RetrievedAt: time.Now().UTC(),
		})
	}
	return result, nil
}

func validResumeCitation(sourceKey, sourceTitle string) bool {
	if sourceKey == "resume:summary" && sourceTitle == "本次简历" {
		return true
	}
	parts := strings.Split(sourceKey, ":")
	if len(parts) != 3 || parts[0] != "resume" || strings.TrimSpace(parts[1]) == "" {
		return false
	}
	chunkIndex, err := strconv.Atoi(parts[2])
	if err != nil || chunkIndex < 0 {
		return false
	}
	return sourceTitle == fmt.Sprintf("简历片段 %d", chunkIndex+1)
}

func referenceCitations(citations []model.InterviewReviewCitation, questionID uint64) []model.InterviewReviewCitation {
	result := make([]model.InterviewReviewCitation, 0, len(citations))
	for _, citation := range citations {
		if citation.QuestionID != nil && *citation.QuestionID == questionID && citation.ScopeKey == fmt.Sprintf("question:%d:reference", questionID) {
			result = append(result, citation)
		}
	}
	return result
}

func buildReferenceAnswerDTO(question *model.InterviewReviewQuestion, citations []model.InterviewReviewCitation) interviewReferenceAnswerDTO {
	items := make([]interviewReferenceAnswerCitationDTO, 0, len(citations))
	for _, citation := range citations {
		items = append(items, interviewReferenceAnswerCitationDTO{ID: citation.ID, SourceType: citation.SourceType, SourceTitle: citation.SourceTitle, SourceURL: citation.SourceURL})
	}
	generatedAt := ""
	if question.ReferenceAnswerGeneratedAt != nil {
		generatedAt = question.ReferenceAnswerGeneratedAt.UTC().Format(time.RFC3339)
	}
	return interviewReferenceAnswerDTO{QuestionID: question.ID, ReferenceAnswer: valueOrEmpty(question.ReferenceAnswer), GeneratedAt: generatedAt, Citations: items}
}

func valueOrEmpty(value *string) string {
	if value == nil {
		return ""
	}
	return *value
}

func (h *InterviewReviewHandler) startAnalysis(c *gin.Context, retry bool) {
	id, err := parseReviewID(c)
	if err != nil {
		Fail(c, http.StatusBadRequest, 40001, err.Error())
		return
	}
	ownerID := getOwnerIDFromContext(c)
	current, err := h.reviewRepo.FindByIDAndOwnerID(id, ownerID)
	if errors.Is(err, repository.ErrNotFound) {
		Fail(c, http.StatusNotFound, 40400, "复盘不存在")
		return
	}
	if err != nil {
		Fail(c, http.StatusInternalServerError, 50000, "查询复盘失败")
		return
	}
	if retry {
		if current.Status != "failed" || current.FailureStage == nil || *current.FailureStage != "analysis" {
			Fail(c, http.StatusBadRequest, 40001, "仅分析失败的复盘允许重试")
			return
		}
	} else if current.Status == "failed" && current.FailureStage != nil && *current.FailureStage == "analysis" {
		Fail(c, http.StatusBadRequest, 40001, "请使用 retry 重试分析失败任务")
		return
	}
	runID := uuid.NewString()
	runType := "analyze"
	if retry {
		runType = "retry"
	}
	review, result, err := h.reviewRepo.BeginAnalysis(ownerID, id, runID)
	if errors.Is(err, repository.ErrNotFound) {
		Fail(c, http.StatusNotFound, 40400, "复盘不存在")
		return
	}
	if errors.Is(err, repository.ErrInterviewReviewInvalidState) || errors.Is(err, repository.ErrInterviewReviewEmptyQuestions) {
		Fail(c, http.StatusBadRequest, 40001, "当前状态不允许分析")
		return
	}
	if err != nil {
		Fail(c, http.StatusInternalServerError, 50000, "启动分析失败")
		return
	}
	if result.Started {
		if err := h.runRepo.CreateRunning(ownerID, id, runID, runType); err != nil {
			_ = h.reviewRepo.FailAnalysis(ownerID, id, "创建运行追踪失败")
			Fail(c, http.StatusInternalServerError, 50000, "创建运行追踪失败")
			return
		}
		analysisCtx, cancel := context.WithTimeout(context.Background(), 2*time.Minute)
		go func() {
			defer cancel()
			h.runAnalysis(analysisCtx, ownerID, review, runID)
		}()
	}
	Accepted(c, gin.H{"id": id, "status": "analyzing"})
}

func (h *InterviewReviewHandler) ParseMaterials(c *gin.Context) {
	id, err := parseReviewID(c)
	if err != nil {
		Fail(c, http.StatusBadRequest, 40001, err.Error())
		return
	}
	ownerID := getOwnerIDFromContext(c)
	review, err := h.reviewRepo.FindByIDAndOwnerID(id, ownerID)
	if errors.Is(err, repository.ErrNotFound) {
		Fail(c, http.StatusNotFound, 40400, "复盘不存在")
		return
	}
	if err != nil {
		Fail(c, http.StatusInternalServerError, 50000, "查询失败")
		return
	}
	if review.Status == "completed" || review.Status == "analyzing" {
		Fail(c, http.StatusBadRequest, 40001, "当前状态不允许重新解析")
		return
	}
	if !strings.HasPrefix(strings.ToLower(c.GetHeader("Content-Type")), "multipart/form-data") {
		Fail(c, http.StatusBadRequest, 40001, "Content-Type 必须为 multipart/form-data")
		return
	}

	qaHeader, err := c.FormFile("qaDocument")
	if err != nil {
		Fail(c, http.StatusBadRequest, 40001, "qaDocument 必填")
		return
	}
	if qaHeader.Size > maxInterviewMaterialSize {
		Fail(c, http.StatusBadRequest, 40001, "单个文件不能超过 10 MB")
		return
	}
	jdText := c.PostForm("jdText")
	if len([]rune(jdText)) > 50000 {
		Fail(c, http.StatusBadRequest, 40001, "jdText 不能超过 50000 字")
		return
	}

	review.Status = "parsing"
	review.FailureStage = nil
	review.FailureMessage = nil
	if err := h.reviewRepo.Update(review); err != nil {
		Fail(c, http.StatusInternalServerError, 50000, "更新解析状态失败")
		return
	}

	parsed, parseErr := callInterviewParser(c, qaHeader, jdText)
	if parseErr != nil {
		review.Status = "failed"
		failureStage := "parse"
		review.FailureStage = &failureStage
		message := truncateString(parseErr.Error(), 512)
		review.FailureMessage = &message
		_ = h.reviewRepo.Update(review)
		if errors.Is(parseErr, errAgentUnavailable) {
			Fail(c, http.StatusBadGateway, 50200, "Agent 服务不可用")
		} else {
			Fail(c, http.StatusBadRequest, 40001, parseErr.Error())
		}
		return
	}
	if err := validateParsedQuestions(parsed.Questions); err != nil {
		failureStage := "parse"
		review.Status = "failed"
		review.FailureStage = &failureStage
		review.FailureMessage = stringPtr(err.Error())
		_ = h.reviewRepo.Update(review)
		Fail(c, http.StatusBadRequest, 40001, err.Error())
		return
	}

	review.Status = "ready"
	review.FailureStage = nil
	review.FailureMessage = nil
	review.JDSummary = parsed.JDSummary
	review.ResumeSummary = normalizeJSON(parsed.ResumeSummary)
	questions := make([]model.InterviewReviewQuestion, len(parsed.Questions))
	for i, question := range parsed.Questions {
		questionType, questionTypeSource, err := normalizeQuestionClassification(question.QuestionType, question.QuestionTypeSource)
		if err != nil {
			failureStage := "parse"
			review.Status = "failed"
			review.FailureStage = &failureStage
			review.FailureMessage = stringPtr(err.Error())
			_ = h.reviewRepo.Update(review)
			Fail(c, http.StatusBadRequest, 40001, err.Error())
			return
		}
		questions[i] = model.InterviewReviewQuestion{SortOrder: i + 1, Question: strings.TrimSpace(question.Question), Answer: strings.TrimSpace(question.Answer), QuestionType: questionType, QuestionTypeSource: questionTypeSource}
	}
	if err := h.reviewRepo.SaveDraft(ownerID, review, questions); err != nil {
		Fail(c, http.StatusInternalServerError, 50000, "保存解析结果失败")
		return
	}
	resultQuestions := make([]interviewReviewQuestionDTO, len(questions))
	for i := range questions {
		resultQuestions[i] = interviewReviewQuestionDTO{SortOrder: i + 1, Question: questions[i].Question, Answer: questions[i].Answer, QuestionType: questions[i].QuestionType, QuestionTypeSource: questions[i].QuestionTypeSource}
	}
	OK(c, interviewReviewParseResponse{ID: review.ID, Status: review.Status, JDSummary: review.JDSummary, ResumeSummary: rawJSON(review.ResumeSummary), Questions: resultQuestions})
}

func (h *InterviewReviewHandler) SaveDraft(c *gin.Context) {
	id, err := parseReviewID(c)
	if err != nil {
		Fail(c, http.StatusBadRequest, 40001, err.Error())
		return
	}
	var req interviewReviewDraftReq
	if err := c.ShouldBindJSON(&req); err != nil {
		Fail(c, http.StatusBadRequest, 40001, "参数错误")
		return
	}
	if err := validateReviewMetadata(req.interviewReviewMetadataReq); err != nil {
		Fail(c, http.StatusBadRequest, 40001, err.Error())
		return
	}
	if len(req.Questions) == 0 {
		Fail(c, http.StatusBadRequest, 40001, "至少需要一组问题和回答")
		return
	}
	questions := make([]model.InterviewReviewQuestion, len(req.Questions))
	for i, question := range req.Questions {
		if strings.TrimSpace(question.Question) == "" || strings.TrimSpace(question.Answer) == "" {
			Fail(c, http.StatusBadRequest, 40001, "问题和回答不能为空")
			return
		}
		questionType, questionTypeSource, err := normalizeQuestionClassification(question.QuestionType, question.QuestionTypeSource)
		if err != nil {
			Fail(c, http.StatusBadRequest, 40001, err.Error())
			return
		}
		questions[i] = model.InterviewReviewQuestion{SortOrder: i + 1, Question: strings.TrimSpace(question.Question), Answer: strings.TrimSpace(question.Answer), QuestionType: questionType, QuestionTypeSource: questionTypeSource}
	}
	interviewDate, err := parseDate(req.InterviewDate)
	if err != nil {
		Fail(c, http.StatusBadRequest, 40001, err.Error())
		return
	}

	ownerID := getOwnerIDFromContext(c)
	review, err := h.reviewRepo.FindByIDAndOwnerID(id, ownerID)
	if errors.Is(err, repository.ErrNotFound) {
		Fail(c, http.StatusNotFound, 40400, "复盘不存在")
		return
	}
	if err != nil {
		Fail(c, http.StatusInternalServerError, 50000, "查询失败")
		return
	}
	if review.Status != "draft" && review.Status != "ready" && !(review.Status == "failed" && review.FailureStage != nil && *review.FailureStage == "parse") {
		Fail(c, http.StatusBadRequest, 40001, "当前状态不允许保存草稿")
		return
	}
	review.Title = strings.TrimSpace(req.Title)
	review.Company = strings.TrimSpace(req.Company)
	review.Position = strings.TrimSpace(req.Position)
	review.InterviewRound = strings.TrimSpace(req.InterviewRound)
	review.InterviewDate = interviewDate
	review.JDSummary = trimOptionalString(req.JDSummary)
	review.ResumeSummary = normalizeJSON(rawFromPointer(req.ResumeSummary))
	review.Status = "ready"
	review.FailureStage = nil
	review.FailureMessage = nil
	if err := h.reviewRepo.SaveDraft(ownerID, review, questions); err != nil {
		if errors.Is(err, repository.ErrNotFound) {
			Fail(c, http.StatusNotFound, 40400, "复盘不存在")
			return
		}
		Fail(c, http.StatusInternalServerError, 50000, "保存失败")
		return
	}
	savedQuestions, err := h.questionRepo.FindAllByReviewIDAndOwnerID(id, ownerID)
	if err != nil {
		Fail(c, http.StatusInternalServerError, 50000, "查询保存结果失败")
		return
	}
	OK(c, h.toDTO(c, review, savedQuestions, nil, nil))
}

func (h *InterviewReviewHandler) toDTO(c *gin.Context, review *model.InterviewReview, questions []model.InterviewReviewQuestion, citations []model.InterviewReviewCitation, actions []model.InterviewReviewAction) interviewReviewDTO {
	questionDTOs := make([]interviewReviewQuestionDTO, len(questions))
	for i, question := range questions {
		questionDTOs[i] = interviewReviewQuestionDTO{
			ID: question.ID, SortOrder: question.SortOrder, Question: question.Question, Answer: question.Answer,
			QuestionType: question.QuestionType, QuestionTypeSource: question.QuestionTypeSource,
			Analysis: rawJSON(question.AnalysisPayload), ReferenceAnswer: question.ReferenceAnswer,
			ReferenceAnswerGeneratedAt: formatDateTime(question.ReferenceAnswerGeneratedAt),
		}
	}
	citationDTOs := make([]interviewReviewCitationDTO, len(citations))
	for i, citation := range citations {
		sourceLastEditedAt := formatDateTime(citation.SourceLastEditedAt)
		citationDTOs[i] = interviewReviewCitationDTO{ID: citation.ID, QuestionID: citation.QuestionID, ScopeKey: citation.ScopeKey, SourceType: citation.SourceType, SourceKey: citation.SourceKey, SourceTitle: citation.SourceTitle, SourceURL: citation.SourceURL, NotionPageID: citation.NotionPageID, SourceLastEditedAt: sourceLastEditedAt, ContentHash: citation.ContentHash, RetrievedAt: citation.RetrievedAt.UTC().Format(time.RFC3339)}
	}
	actionDTOs := make([]interviewReviewActionDTO, len(actions))
	for i, action := range actions {
		actionDTOs[i] = interviewReviewActionDTO{
			ID: action.ID, ReviewID: action.ReviewID, FindingFingerprint: action.FindingFingerprint,
			ActionType: action.ActionType, Status: action.Status, GoalID: action.GoalID, Title: action.Title,
			Description: action.Description, Reason: action.Reason, Payload: rawJSON(action.Payload), Evidence: rawJSON(action.Evidence),
			ResolvedAt: formatDateTime(action.ResolvedAt), CreatedAt: action.CreatedAt.UTC().Format(time.RFC3339), UpdatedAt: action.UpdatedAt.UTC().Format(time.RFC3339),
		}
	}
	return interviewReviewDTO{
		ID: review.ID, Title: review.Title, Company: review.Company, Position: review.Position,
		InterviewRound: review.InterviewRound, InterviewDate: formatDate(review.InterviewDate), Status: review.Status,
		FailureStage: review.FailureStage, FailureMessage: review.FailureMessage, JDSummary: review.JDSummary,
		ResumeSummary: rawJSON(review.ResumeSummary), KnowledgeStatus: review.KnowledgeStatus, Report: rawJSON(review.ReportPayload),
		Questions: questionDTOs, Citations: citationDTOs, Actions: actionDTOs, UpdatedAt: review.UpdatedAt.UTC().Format(time.RFC3339),
	}
}

func formatDateTime(value *time.Time) *string {
	if value == nil {
		return nil
	}
	result := value.UTC().Format(time.RFC3339)
	return &result
}

func (h *InterviewReviewHandler) runAnalysis(ctx context.Context, ownerID uint64, review *model.InterviewReview, runID string) {
	startedAt := time.Now()
	completed := false
	failureMessage := "分析失败"
	fail := func(message string) {
		failureMessage = message
		_ = h.reviewRepo.FailAnalysis(ownerID, review.ID, message)
	}
	defer func() {
		if !completed {
			_ = h.runRepo.Fail(ownerID, review.ID, runID, "analysis_error", failureMessage, uint64(time.Since(startedAt).Milliseconds()))
		}
	}()
	questions, err := h.questionRepo.FindAllByReviewIDAndOwnerID(review.ID, ownerID)
	if err != nil {
		fail("读取复盘问题失败")
		return
	}
	agentRequest := agentAnalyzeRequest{
		RunID: runID, OwnerID: ownerID, ReviewID: review.ID, Title: review.Title, Company: review.Company, Position: review.Position,
		InterviewRound: review.InterviewRound, InterviewDate: formatDate(review.InterviewDate), JDSummary: review.JDSummary,
		ResumeSummary: rawJSON(review.ResumeSummary), Questions: make([]agentAnalyzeQuestionInput, len(questions)),
	}
	for i, question := range questions {
		agentRequest.Questions[i] = agentAnalyzeQuestionInput{QuestionID: question.ID, SortOrder: question.SortOrder, Question: question.Question, Answer: question.Answer, QuestionType: question.QuestionType, QuestionTypeSource: question.QuestionTypeSource}
	}
	body, err := json.Marshal(agentRequest)
	if err != nil {
		fail("构造分析请求失败")
		return
	}
	req, err := http.NewRequestWithContext(ctx, http.MethodPost, agentServiceURL()+"/internal/interview-reviews/analyze", bytes.NewReader(body))
	if err != nil {
		fail("创建分析请求失败")
		return
	}
	req.Header.Set("Content-Type", "application/json")
	req.Header.Set("X-Internal-Service-Token", config.AgentServiceInternalToken)
	resp, err := http.DefaultClient.Do(req)
	if err != nil {
		fail("Agent 服务不可用")
		return
	}
	defer resp.Body.Close()
	responseBody, err := io.ReadAll(io.LimitReader(resp.Body, 4*1024*1024))
	if err != nil || resp.StatusCode < 200 || resp.StatusCode >= 300 {
		fail("Agent 分析失败")
		return
	}
	var result agentAnalyzeResponse
	if err := json.Unmarshal(responseBody, &result); err != nil || result.RunID != runID || len(result.Questions) != len(questions) || !json.Valid(result.Report) || result.AnalysisVersion == "" || !validInterviewKnowledgeStatus(result.KnowledgeStatus) || validateAgentRetrievalTrace(result.Trace, len(questions)) != nil {
		fail("Agent 响应格式错误")
		return
	}
	memoryCandidates := make([]memory.Candidate, 0)
	if len(result.MemoryCandidates) > 0 && string(result.MemoryCandidates) != "null" {
		decoded, decodeErr := memory.DecodeCandidates(result.MemoryCandidates)
		if decodeErr != nil {
			fail("Agent 记忆候选格式错误")
			return
		}
		memoryCandidates = decoded
	}
	expectedQuestionIDs := make(map[uint64]bool, len(questions))
	for _, question := range questions {
		expectedQuestionIDs[question.ID] = false
	}
	analyses := make([]repository.InterviewReviewQuestionAnalysis, len(result.Questions))
	citationOwners := make(map[string][]uint64)
	for i, question := range result.Questions {
		if _, exists := expectedQuestionIDs[question.QuestionID]; !exists || expectedQuestionIDs[question.QuestionID] || !json.Valid(question.Analysis) {
			fail("Agent 问题分析不完整")
			return
		}
		expectedQuestionIDs[question.QuestionID] = true
		var analysisPayload struct {
			EvidenceCitationKeys []string `json:"evidenceCitationKeys"`
		}
		if err := json.Unmarshal(question.Analysis, &analysisPayload); err != nil {
			fail("Agent 引用索引格式错误")
			return
		}
		for _, sourceKey := range analysisPayload.EvidenceCitationKeys {
			if !containsUint64(citationOwners[sourceKey], question.QuestionID) {
				citationOwners[sourceKey] = append(citationOwners[sourceKey], question.QuestionID)
			}
		}
		analyses[i] = repository.InterviewReviewQuestionAnalysis{QuestionID: question.QuestionID, Payload: question.Analysis}
	}
	citations := make([]repository.InterviewReviewCitationInput, 0, len(result.Citations))
	for _, citation := range result.Citations {
		if !validInterviewCitationType(citation.SourceType) || strings.TrimSpace(citation.SourceKey) == "" || strings.TrimSpace(citation.SourceTitle) == "" {
			fail("Agent 引用不合法")
			return
		}
		var sourceLastEditedAt *time.Time
		if citation.SourceLastEditedAt != nil {
			if parsed, parseErr := time.Parse(time.RFC3339, *citation.SourceLastEditedAt); parseErr == nil {
				sourceLastEditedAt = &parsed
			}
		}
		owners := citationOwners[citation.SourceKey]
		if len(owners) == 0 && strings.HasPrefix(citation.SourceKey, "answer:question:") {
			if questionID := questionIDForSource(questions, citation.SourceKey); questionID != nil {
				owners = []uint64{*questionID}
			}
		}
		if len(owners) == 0 {
			citations = append(citations, repository.InterviewReviewCitationInput{
				QuestionID: nil, ScopeKey: scopeKeyForCitation(nil), SourceType: citation.SourceType, SourceKey: citation.SourceKey, SourceTitle: citation.SourceTitle,
				SourceURL: citation.SourceURL, NotionPageID: citation.NotionPageID, SourceLastEditedAt: sourceLastEditedAt, ContentHash: citation.ContentHash, RetrievedAt: time.Now().UTC(),
			})
			continue
		}
		for _, owner := range owners {
			questionID := owner
			citations = append(citations, repository.InterviewReviewCitationInput{
				QuestionID: &questionID, ScopeKey: scopeKeyForCitation(&questionID), SourceType: citation.SourceType, SourceKey: citation.SourceKey, SourceTitle: citation.SourceTitle,
				SourceURL: citation.SourceURL, NotionPageID: citation.NotionPageID, SourceLastEditedAt: sourceLastEditedAt, ContentHash: citation.ContentHash, RetrievedAt: time.Now().UTC(),
			})
		}
	}
	actions, err := buildInterviewReviewActions(review.ID, questions, result)
	if err != nil {
		fail(err.Error())
		return
	}
	var snapshot *time.Time
	if result.KnowledgeSnapshotAt != nil {
		if value, parseErr := time.Parse(time.RFC3339, *result.KnowledgeSnapshotAt); parseErr == nil {
			snapshot = &value
		}
	}
	questionOwnership := make(map[uint64]bool, len(questions))
	for _, question := range questions {
		questionOwnership[question.ID] = true
	}
	citationAllowlist := make(map[string]bool, len(result.Citations)+len(questions))
	for _, citation := range result.Citations {
		citationAllowlist[citation.SourceKey] = true
	}
	for _, question := range questions {
		citationAllowlist[fmt.Sprintf("answer:question:%d", question.ID)] = true
	}
	citationQuestionOwnership := make(map[string]map[uint64]bool, len(citationOwners)+len(questions))
	for citationKey, owners := range citationOwners {
		allowedQuestions := make(map[uint64]bool, len(owners))
		for _, questionID := range owners {
			allowedQuestions[questionID] = true
		}
		citationQuestionOwnership[citationKey] = allowedQuestions
	}
	for _, question := range questions {
		citationQuestionOwnership[fmt.Sprintf("answer:question:%d", question.ID)] = map[uint64]bool{question.ID: true}
	}
	if err := h.reviewRepo.SaveAnalysis(ownerID, review.ID, result.Report, analyses, citations, result.KnowledgeStatus, result.AnalysisVersion, snapshot, actions, repository.InterviewReviewMemoryInput{RunID: runID, MemorySchemaVersion: repository.MemorySchemaVersion, NormalizedInputHash: repository.ComputeInterviewReviewMemoryInputHash(*review, questions, result.AnalysisVersion), Candidates: memoryCandidates, Validation: memory.ValidationContext{ReviewID: review.ID, QuestionOwnership: questionOwnership, CitationAllowlist: citationAllowlist, CitationQuestionOwnership: citationQuestionOwnership}}); err != nil {
		fail("保存分析结果失败")
		return
	}
	retrievalSummary, _ := json.Marshal(redactedRetrievalSummary(result.Trace, result.Trace.CitationCount))
	toolSummary, _ := json.Marshal(gin.H{"phase": "analysis", "llmCalls": result.Trace.LLMCalls})
	_ = h.runRepo.Complete(ownerID, review.ID, runID, result.AnalysisVersion, retrievalSummary, toolSummary, result.Trace.TokensUsed, uint64(time.Since(startedAt).Milliseconds()))
	completed = true
}

func buildInterviewReviewActions(reviewID uint64, questions []model.InterviewReviewQuestion, result agentAnalyzeResponse) ([]repository.InterviewReviewActionInput, error) {
	var report agentAnalyzeReport
	decoder := json.NewDecoder(bytes.NewReader(result.Report))
	decoder.DisallowUnknownFields()
	if err := decoder.Decode(&report); err != nil {
		return nil, errors.New("Agent 报告格式错误")
	}
	if report.AverageScore < 0 || report.AverageScore > 10 || strings.TrimSpace(report.OverallSummary) == "" {
		return nil, errors.New("Agent 报告评分或整体结论格式错误")
	}
	if len(report.ExpressionHabits) == 0 || len(report.ThinkingStrengths) == 0 || len(report.ThinkingWeaknesses) == 0 || len(report.HistoricalProgress) == 0 || len(report.PersistentProblems) == 0 || len(report.NewFindings) == 0 {
		return nil, errors.New("Agent 报告总结字段不完整")
	}
	questionIDs := make(map[uint64]struct{}, len(questions))
	for _, question := range questions {
		questionIDs[question.ID] = struct{}{}
	}
	citationKeys := make(map[string]struct{}, len(result.Citations))
	for _, citation := range result.Citations {
		if strings.TrimSpace(citation.SourceKey) == "" {
			return nil, errors.New("Agent 引用 source key 不能为空")
		}
		if _, exists := citationKeys[citation.SourceKey]; exists {
			return nil, errors.New("Agent 引用重复")
		}
		citationKeys[citation.SourceKey] = struct{}{}
	}
	findings := make(map[string]struct{}, len(report.Findings))
	for _, finding := range report.Findings {
		if strings.TrimSpace(finding.Fingerprint) == "" || strings.TrimSpace(finding.Title) == "" || strings.TrimSpace(finding.Observation) == "" || finding.Status != "candidate" {
			return nil, errors.New("Agent 报告待加强项格式错误")
		}
		if _, exists := findings[finding.Fingerprint]; exists {
			return nil, errors.New("Agent 报告包含重复待加强项")
		}
		findings[finding.Fingerprint] = struct{}{}
		if err := validateEvidence(questionIDs, citationKeys, finding.EvidenceQuestionIDs, finding.EvidenceCitationKeys); err != nil {
			return nil, err
		}
	}
	for _, bullet := range append(append([]agentAnalyzeReportBullet{}, report.Strengths...), report.Risks...) {
		if err := validateCitationKeys(citationKeys, bullet.CitationKeys); err != nil {
			return nil, err
		}
	}
	for _, question := range result.Questions {
		var analysis struct {
			Score                *float64 `json:"score"`
			ScoreRationale       string   `json:"scoreRationale"`
			AnswerEvidence       []string `json:"answerEvidence"`
			Understanding        string   `json:"understanding"`
			Strengths            []string `json:"strengths"`
			Weaknesses           []string `json:"weaknesses"`
			ImprovementAdvice    []string `json:"improvementAdvice"`
			MissingKeyPoints     []string `json:"missingKeyPoints"`
			EvidenceCitationKeys []string `json:"evidenceCitationKeys"`
			QuestionType         string   `json:"questionType"`
			QuestionTypeSource   string   `json:"questionTypeSource"`
			RetrievalStatus      string   `json:"retrievalStatus"`
			EvidenceUsage        string   `json:"evidenceUsage"`
		}
		if err := json.Unmarshal(question.Analysis, &analysis); err != nil {
			return nil, errors.New("Agent 问题分析格式错误")
		}
		if analysis.Score == nil || *analysis.Score < 0 || *analysis.Score > 10 || strings.TrimSpace(analysis.ScoreRationale) == "" || strings.TrimSpace(analysis.Understanding) == "" || len(analysis.AnswerEvidence) == 0 || len(analysis.Strengths) == 0 || len(analysis.Weaknesses) == 0 || len(analysis.ImprovementAdvice) == 0 || len(analysis.MissingKeyPoints) == 0 {
			return nil, errors.New("Agent 问题评分字段不完整")
		}
		storedQuestion, ok := questionByID(questions, question.QuestionID)
		if !ok {
			return nil, errors.New("Agent 问题不存在")
		}
		if analysis.QuestionType == "" || analysis.QuestionTypeSource == "" || analysis.RetrievalStatus == "" || analysis.EvidenceUsage == "" {
			return nil, errors.New("Agent 问题证据状态字段不完整")
		}
		if _, _, err := normalizeQuestionClassification(analysis.QuestionType, analysis.QuestionTypeSource); err != nil {
			return nil, err
		}
		if analysis.QuestionType != storedQuestion.QuestionType || analysis.QuestionTypeSource != storedQuestion.QuestionTypeSource {
			return nil, errors.New("Agent 问题分类与草稿不一致")
		}
		if analysis.RetrievalStatus != "hit" && analysis.RetrievalStatus != "no_match" && analysis.RetrievalStatus != "unavailable" {
			return nil, errors.New("Agent 检索状态不合法")
		}
		if analysis.EvidenceUsage != "used" && analysis.EvidenceUsage != "discarded" && analysis.EvidenceUsage != "not_applicable" {
			return nil, errors.New("Agent 证据使用状态不合法")
		}
		if analysis.QuestionType == "general_technical" {
			if analysis.EvidenceUsage != "discarded" {
				return nil, errors.New("普通八股不得使用个人证据")
			}
			for _, key := range analysis.EvidenceCitationKeys {
				if strings.HasPrefix(key, "resume:") || strings.HasPrefix(key, "notion:") {
					return nil, errors.New("普通八股不得引用个人证据")
				}
			}
		}
		if err := validateCitationKeys(citationKeys, analysis.EvidenceCitationKeys); err != nil {
			return nil, err
		}
	}
	actions := make([]repository.InterviewReviewActionInput, 0, len(result.Suggestions))
	seenActions := make(map[string]struct{}, len(result.Suggestions))
	for _, suggestion := range result.Suggestions {
		if suggestion.SuggestionType != "goal_update" && suggestion.SuggestionType != "plan_update" {
			return nil, errors.New("Agent 行动类型不合法")
		}
		if _, exists := findings[suggestion.FindingFingerprint]; !exists {
			return nil, errors.New("Agent 行动缺少对应待加强项")
		}
		if strings.TrimSpace(suggestion.Title) == "" || suggestion.Payload == nil {
			return nil, errors.New("Agent 行动 payload 不完整")
		}
		if err := validateEvidence(questionIDs, citationKeys, suggestion.EvidenceQuestionIDs, suggestion.EvidenceCitationKeys); err != nil {
			return nil, err
		}
		key := suggestion.FindingFingerprint + "|" + suggestion.SuggestionType
		if _, exists := seenActions[key]; exists {
			return nil, errors.New("Agent 行动重复")
		}
		seenActions[key] = struct{}{}
		actions = append(actions, repository.InterviewReviewActionInput{ReviewID: reviewID, FindingFingerprint: suggestion.FindingFingerprint, ActionType: suggestion.SuggestionType, Title: suggestion.Title, Description: suggestion.Description, Reason: suggestion.Reason, Payload: suggestion.Payload, Evidence: repository.InterviewReviewActionEvidence{QuestionIDs: suggestion.EvidenceQuestionIDs, CitationKeys: suggestion.EvidenceCitationKeys}})
	}
	return actions, nil
}

func validateEvidence(questionIDs map[uint64]struct{}, citationKeys map[string]struct{}, evidenceQuestionIDs []uint64, evidenceCitationKeys []string) error {
	seenQuestions := make(map[uint64]struct{}, len(evidenceQuestionIDs))
	for _, questionID := range evidenceQuestionIDs {
		if _, ok := questionIDs[questionID]; !ok {
			return errors.New("Agent 证据问题不属于当前复盘")
		}
		if _, duplicate := seenQuestions[questionID]; duplicate {
			return errors.New("Agent 证据问题重复")
		}
		seenQuestions[questionID] = struct{}{}
	}
	return validateCitationKeys(citationKeys, evidenceCitationKeys)
}

func questionByID(questions []model.InterviewReviewQuestion, questionID uint64) (model.InterviewReviewQuestion, bool) {
	for _, question := range questions {
		if question.ID == questionID {
			return question, true
		}
	}
	return model.InterviewReviewQuestion{}, false
}

func validateCitationKeys(allowed map[string]struct{}, keys []string) error {
	seen := make(map[string]struct{}, len(keys))
	for _, key := range keys {
		if _, ok := allowed[key]; !ok {
			return errors.New("Agent 引用不在 allowlist")
		}
		if _, duplicate := seen[key]; duplicate {
			return errors.New("Agent 引用重复")
		}
		seen[key] = struct{}{}
	}
	return nil
}

func validInterviewKnowledgeStatus(value string) bool {
	return value == "fresh" || value == "cached" || value == "unavailable"
}

func validateAgentRetrievalTrace(trace agentRunTraceSummary, questionCount int) error {
	if questionCount <= 0 || trace.QuestionCount != questionCount || trace.QueryVersion != interviewRetrievalQueryVersion {
		return errors.New("Agent 检索 trace 版本或题目数量错误")
	}
	if trace.HitCount < 0 || trace.NoMatchCount < 0 || trace.UnavailableCount < 0 ||
		trace.HitCount+trace.NoMatchCount+trace.UnavailableCount != questionCount {
		return errors.New("Agent 检索 trace 总状态计数错误")
	}
	for _, source := range []agentRetrievalTraceSource{trace.Notion, trace.Resume} {
		if source.HitCount < 0 || source.NoMatchCount < 0 || source.UnavailableCount < 0 || source.SelectedCount < 0 ||
			source.HitCount+source.NoMatchCount+source.UnavailableCount != questionCount ||
			source.SelectedCount > questionCount*3 {
			return errors.New("Agent 来源检索 trace 计数错误")
		}
	}
	return nil
}

func redactedRetrievalSummary(trace agentRunTraceSummary, citationCount int) gin.H {
	return gin.H{
		"queryVersion":     trace.QueryVersion,
		"questionCount":    trace.QuestionCount,
		"hitCount":         trace.HitCount,
		"noMatchCount":     trace.NoMatchCount,
		"unavailableCount": trace.UnavailableCount,
		"citationCount":    citationCount,
		"notion":           trace.Notion,
		"resume":           trace.Resume,
	}
}

func validInterviewCitationType(value string) bool {
	return value == "answer" || value == "resume" || value == "notion" || value == "ai_general"
}

func questionIDForSource(questions []model.InterviewReviewQuestion, sourceKey string) *uint64 {
	parts := strings.Split(sourceKey, ":")
	if len(parts) != 3 {
		return nil
	}
	value, err := strconv.ParseUint(parts[2], 10, 64)
	if err != nil {
		return nil
	}
	for _, question := range questions {
		if question.ID == value {
			return &value
		}
	}
	return nil
}

func containsUint64(values []uint64, target uint64) bool {
	for _, value := range values {
		if value == target {
			return true
		}
	}
	return false
}

func scopeKeyForCitation(questionID *uint64) string {
	if questionID == nil {
		return "overall:analysis"
	}
	return fmt.Sprintf("question:%d:analysis", *questionID)
}

func parseInterviewPagination(c *gin.Context) (int, int, error) {
	page, err := parsePositiveQuery(c.Query("page"), 1)
	if err != nil {
		return 0, 0, errors.New("page 格式错误")
	}
	pageSize, err := parsePositiveQuery(c.Query("pageSize"), 20)
	if err != nil || pageSize > 50 {
		return 0, 0, errors.New("pageSize 范围必须为 1-50")
	}
	return page, pageSize, nil
}

func parsePositiveQuery(value string, fallback int) (int, error) {
	if value == "" {
		return fallback, nil
	}
	n, err := strconv.Atoi(value)
	if err != nil || n < 1 {
		if err == nil {
			err = errors.New("must be positive")
		}
		return 0, err
	}
	return n, nil
}

func parseReviewID(c *gin.Context) (uint64, error) {
	id, err := strconv.ParseUint(c.Param("id"), 10, 64)
	if err != nil || id == 0 {
		return 0, errors.New("id 格式错误")
	}
	return id, nil
}

func normalizeInterviewReviewDeleteIDs(ids []uint64) ([]uint64, error) {
	if len(ids) == 0 {
		return nil, errors.New("ids 不能为空")
	}
	if len(ids) > maxInterviewReviewBatchDeleteSize {
		return nil, errors.New("一次最多删除 50 条复盘")
	}

	result := make([]uint64, 0, len(ids))
	seen := make(map[uint64]struct{}, len(ids))
	for _, id := range ids {
		if id == 0 {
			return nil, errors.New("ids 必须为正整数")
		}
		if _, ok := seen[id]; ok {
			continue
		}
		seen[id] = struct{}{}
		result = append(result, id)
	}
	return result, nil
}

func validateReviewMetadata(req interviewReviewMetadataReq) error {
	if length := len([]rune(strings.TrimSpace(req.Title))); length < 1 || length > 128 {
		return errors.New("title 长度必须为 1-128 字")
	}
	if len([]rune(req.Company)) > 128 || len([]rune(req.Position)) > 128 {
		return errors.New("company 和 position 不能超过 128 字")
	}
	if len([]rune(req.InterviewRound)) > 64 {
		return errors.New("interviewRound 不能超过 64 字")
	}
	return nil
}

func parseDate(value *string) (*time.Time, error) {
	if value == nil || strings.TrimSpace(*value) == "" {
		return nil, nil
	}
	parsed, err := time.Parse("2006-01-02", strings.TrimSpace(*value))
	if err != nil {
		return nil, errors.New("interviewDate 格式必须为 YYYY-MM-DD")
	}
	return &parsed, nil
}

func formatDate(value *time.Time) *string {
	if value == nil {
		return nil
	}
	formatted := value.Format("2006-01-02")
	return &formatted
}

func validateParsedQuestions(questions []interviewReviewQuestionDTO) error {
	if len(questions) == 0 {
		return errors.New("未识别到至少一组完整的问题和回答")
	}
	for _, question := range questions {
		if strings.TrimSpace(question.Question) == "" || strings.TrimSpace(question.Answer) == "" {
			return errors.New("解析结果包含空的问题或回答")
		}
		if _, _, err := normalizeQuestionClassification(question.QuestionType, question.QuestionTypeSource); err != nil {
			return err
		}
	}
	return nil
}

const defaultInterviewQuestionType = "general_technical"

func normalizeQuestionClassification(questionType, source string) (string, string, error) {
	if questionType == "" {
		questionType = defaultInterviewQuestionType
	}
	if source == "" {
		source = "model"
	}
	switch questionType {
	case "project_experience", "internship_experience", "general_technical", "mixed":
	default:
		return "", "", errors.New("questionType 不合法")
	}
	switch source {
	case "model", "user":
	default:
		return "", "", errors.New("questionTypeSource 不合法")
	}
	return questionType, source, nil
}

func readUpload(header *multipart.FileHeader) ([]byte, error) {
	if header == nil {
		return nil, nil
	}
	file, err := header.Open()
	if err != nil {
		return nil, err
	}
	defer file.Close()
	var buffer bytes.Buffer
	if _, err := io.Copy(&buffer, io.LimitReader(file, maxInterviewMaterialSize+1)); err != nil {
		return nil, err
	}
	if int64(buffer.Len()) > maxInterviewMaterialSize {
		return nil, errors.New("单个文件不能超过 10 MB")
	}
	return buffer.Bytes(), nil
}

func addMultipartFile(writer *multipart.Writer, field string, header *multipart.FileHeader, data []byte) error {
	filename := filepath.Base(header.Filename)
	disposition := mime.FormatMediaType("form-data", map[string]string{"name": field, "filename": filename})
	partHeader := textproto.MIMEHeader{}
	partHeader.Set("Content-Disposition", disposition)
	contentType := header.Header.Get("Content-Type")
	if contentType == "" {
		contentType = "application/octet-stream"
	}
	partHeader.Set("Content-Type", contentType)
	part, err := writer.CreatePart(partHeader)
	if err != nil {
		return err
	}
	_, err = part.Write(data)
	return err
}

func callInterviewParser(c *gin.Context, qaHeader *multipart.FileHeader, jdText string) (*agentParseResponse, error) {
	qaData, err := readUpload(qaHeader)
	if err != nil {
		return nil, err
	}
	var body bytes.Buffer
	writer := multipart.NewWriter(&body)
	if err := addMultipartFile(writer, "qaDocument", qaHeader, qaData); err != nil {
		return nil, err
	}
	if jdText != "" {
		if err := writer.WriteField("jdText", jdText); err != nil {
			return nil, err
		}
	}
	if err := writer.Close(); err != nil {
		return nil, err
	}

	url := agentServiceURL() + "/internal/interview-reviews/parse"
	req, err := http.NewRequestWithContext(c.Request.Context(), http.MethodPost, url, &body)
	if err != nil {
		return nil, err
	}
	req.Header.Set("Content-Type", writer.FormDataContentType())
	req.Header.Set("X-Internal-Service-Token", config.AgentServiceInternalToken)
	resp, err := http.DefaultClient.Do(req)
	if err != nil {
		return nil, fmt.Errorf("%w: %v", errAgentUnavailable, err)
	}
	defer resp.Body.Close()
	responseBody, err := io.ReadAll(io.LimitReader(resp.Body, 2*1024*1024))
	if err != nil {
		return nil, fmt.Errorf("%w: %v", errAgentUnavailable, err)
	}
	if resp.StatusCode < 200 || resp.StatusCode >= 300 {
		message := agentErrorMessage(responseBody, resp.Status)
		if resp.StatusCode >= 500 {
			return nil, fmt.Errorf("%w: %s", errAgentUnavailable, message)
		}
		return nil, errors.New(message)
	}
	var parsed agentParseResponse
	if err := json.Unmarshal(responseBody, &parsed); err != nil {
		return nil, fmt.Errorf("%w: Agent 响应格式错误", errAgentUnavailable)
	}
	return &parsed, nil
}

func rawJSON(value datatypes.JSON) json.RawMessage {
	if len(value) == 0 || string(value) == "null" {
		return nil
	}
	return json.RawMessage(append([]byte(nil), value...))
}

func normalizeJSON(value json.RawMessage) datatypes.JSON {
	if len(value) == 0 || string(value) == "null" {
		return nil
	}
	if !json.Valid(value) {
		return nil
	}
	return datatypes.JSON(append([]byte(nil), value...))
}

func rawFromPointer(value *json.RawMessage) json.RawMessage {
	if value == nil {
		return nil
	}
	return *value
}

func trimOptionalString(value *string) *string {
	if value == nil {
		return nil
	}
	trimmed := strings.TrimSpace(*value)
	if trimmed == "" {
		return nil
	}
	return &trimmed
}

func stringPtr(value string) *string { return &value }

func truncateString(value string, max int) string {
	runes := []rune(value)
	if len(runes) <= max {
		return value
	}
	return string(runes[:max])
}
