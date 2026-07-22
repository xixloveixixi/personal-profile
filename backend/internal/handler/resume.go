package handler

import (
	"bytes"
	"context"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"mime/multipart"
	"net/http"
	"strings"
	"time"

	"github.com/gin-gonic/gin"

	"github.com/jiangyixi/personal-profile/backend/internal/config"
	"github.com/jiangyixi/personal-profile/backend/internal/model"
	"github.com/jiangyixi/personal-profile/backend/internal/repository"
)

const maxResumeSize int64 = 20 * 1024 * 1024

var pdfSignature = []byte("%PDF-")

type ResumeHandler struct {
	repo *repository.ResumeDocumentRepo
}

func NewResumeHandler(repo *repository.ResumeDocumentRepo) *ResumeHandler {
	return &ResumeHandler{repo: repo}
}

type resumeDTO struct {
	ID             uint64  `json:"id"`
	Version        int     `json:"version"`
	Filename       string  `json:"filename"`
	SizeBytes      uint64  `json:"sizeBytes"`
	Status         string  `json:"status"`
	ChunkCount     int     `json:"chunkCount"`
	FailureMessage *string `json:"failureMessage"`
	UpdatedAt      string  `json:"updatedAt"`
}

func toResumeDTO(document *model.ResumeDocument) resumeDTO {
	return resumeDTO{
		ID: document.ID, Version: document.Version, Filename: document.OriginalFilename,
		SizeBytes: document.FileSizeBytes, Status: document.Status, ChunkCount: document.ChunkCount,
		FailureMessage: document.FailureMessage,
		UpdatedAt:      document.UpdatedAt.UTC().Format(time.RFC3339),
	}
}

func (h *ResumeHandler) Get(c *gin.Context) {
	ownerID := getOwnerIDFromContext(c)
	document, err := h.repo.FindByOwnerID(ownerID)
	if errors.Is(err, repository.ErrNotFound) {
		OK(c, nil)
		return
	}
	if err != nil {
		Fail(c, http.StatusInternalServerError, 50000, "查询简历失败")
		return
	}
	OK(c, toResumeDTO(document))
}

func (h *ResumeHandler) Put(c *gin.Context) {
	ownerID := getOwnerIDFromContext(c)
	if ownerID == 0 {
		Fail(c, http.StatusUnauthorized, 40100, "未登录或Token失效")
		return
	}
	if !strings.HasPrefix(strings.ToLower(c.GetHeader("Content-Type")), "multipart/form-data") {
		Fail(c, http.StatusBadRequest, 40001, "Content-Type 必须为 multipart/form-data")
		return
	}
	header, err := c.FormFile("resume")
	if err != nil {
		Fail(c, http.StatusBadRequest, 40001, "resume 文件必填")
		return
	}
	if err := validateResumeHeader(header); err != nil {
		Fail(c, http.StatusBadRequest, 40001, err.Error())
		return
	}
	data, err := readResumeUpload(header)
	if err != nil {
		Fail(c, http.StatusBadRequest, 40001, err.Error())
		return
	}
	if len(data) < len(pdfSignature) || string(data[:len(pdfSignature)]) != string(pdfSignature) {
		Fail(c, http.StatusBadRequest, 40001, "简历文件头不是有效的 PDF 签名")
		return
	}
	filename := sanitizeResumeFilename(header.Filename)
	digest := sha256.Sum256(data)
	storageKey := fmt.Sprintf("resume/%d/current.pdf", ownerID)
	document := &model.ResumeDocument{
		OwnerID: ownerID, OriginalFilename: filename, StorageKey: storageKey,
		MimeType: "application/pdf", FileSizeBytes: uint64(len(data)),
		SHA256: hex.EncodeToString(digest[:]), Status: "processing", ChunkCount: 0,
		CreatedAt: time.Now().UTC(), UpdatedAt: time.Now().UTC(),
	}
	if err := h.repo.BeginReplacement(ownerID, document); err != nil {
		Fail(c, http.StatusInternalServerError, 50000, "保存简历状态失败")
		return
	}
	go h.processAsync(ownerID, document.ID, data, filename)
	Accepted(c, gin.H{"id": document.ID, "status": document.Status, "version": document.Version})
}

type resumeProcessResponse struct {
	ChunkCount int `json:"chunkCount"`
}

func (h *ResumeHandler) processAsync(ownerID, documentID uint64, data []byte, filename string) {
	status := "ready"
	chunkCount := 0
	var failureMessage *string

	ctx, cancel := context.WithTimeout(context.Background(), 2*time.Minute)
	defer cancel()
	chunkCount, err := callResumeProcessor(ctx, ownerID, data, filename)
	if err != nil {
		status = "failed"
		message := truncateResumeError(err.Error(), 512)
		failureMessage = &message
	}
	_ = h.repo.UpdateProcessingResult(ownerID, documentID, status, chunkCount, failureMessage)
}

func callResumeProcessor(ctx context.Context, ownerID uint64, data []byte, filename string) (int, error) {
	var body bytes.Buffer
	writer := multipart.NewWriter(&body)
	if err := writer.WriteField("ownerId", fmt.Sprintf("%d", ownerID)); err != nil {
		return 0, err
	}
	part, err := writer.CreateFormFile("resume", sanitizeResumeFilename(filename))
	if err != nil {
		return 0, err
	}
	if _, err := part.Write(data); err != nil {
		return 0, err
	}
	if err := writer.Close(); err != nil {
		return 0, err
	}

	req, err := http.NewRequestWithContext(ctx, http.MethodPost, agentServiceURL()+"/internal/learning/resume/process", &body)
	if err != nil {
		return 0, err
	}
	req.Header.Set("Content-Type", writer.FormDataContentType())
	req.Header.Set("X-Internal-Service-Token", config.AgentServiceInternalToken)
	resp, err := http.DefaultClient.Do(req)
	if err != nil {
		return 0, fmt.Errorf("Agent 服务不可用: %w", err)
	}
	defer resp.Body.Close()
	responseBody, err := io.ReadAll(io.LimitReader(resp.Body, 64*1024))
	if err != nil {
		return 0, fmt.Errorf("读取 Agent 响应失败: %w", err)
	}
	if resp.StatusCode < 200 || resp.StatusCode >= 300 {
		return 0, fmt.Errorf("Agent 简历处理失败: %s", agentResumeErrorMessage(responseBody, resp.Status))
	}
	var result resumeProcessResponse
	if err := json.Unmarshal(responseBody, &result); err != nil {
		return 0, fmt.Errorf("Agent 响应格式错误: %w", err)
	}
	if result.ChunkCount <= 0 {
		return 0, errors.New("简历未生成有效向量分块")
	}
	return result.ChunkCount, nil
}

func agentResumeErrorMessage(body []byte, fallback string) string {
	var payload map[string]any
	if err := json.Unmarshal(body, &payload); err == nil {
		if detail, ok := payload["detail"].(string); ok && strings.TrimSpace(detail) != "" {
			return detail
		}
	}
	return fallback
}

func truncateResumeError(value string, max int) string {
	value = strings.TrimSpace(value)
	if len([]rune(value)) <= max {
		return value
	}
	return string([]rune(value)[:max])
}

func validateResumeHeader(header *multipart.FileHeader) error {
	if strings.ToLower(filepathExt(header.Filename)) != ".pdf" {
		return errors.New("简历只支持 PDF 文件")
	}
	if header.Size > maxResumeSize {
		return errors.New("简历文件不能超过 20 MB")
	}
	return nil
}

func readResumeUpload(header *multipart.FileHeader) ([]byte, error) {
	file, err := header.Open()
	if err != nil {
		return nil, errors.New("读取简历文件失败")
	}
	defer file.Close()
	data, err := io.ReadAll(io.LimitReader(file, maxResumeSize+1))
	if err != nil {
		return nil, errors.New("读取简历文件失败")
	}
	if int64(len(data)) > maxResumeSize {
		return nil, errors.New("简历文件不能超过 20 MB")
	}
	return data, nil
}

func filepathExt(name string) string {
	index := strings.LastIndex(name, ".")
	if index < 0 {
		return ""
	}
	return name[index:]
}

func sanitizeResumeFilename(name string) string {
	name = strings.TrimSpace(name)
	if name == "" {
		return "resume.pdf"
	}
	name = strings.NewReplacer("\\", "_", "/", "_", "\r", "_", "\n", "_").Replace(name)
	if len([]rune(name)) > 255 {
		name = string([]rune(name)[:255])
	}
	return name
}
