package handler

import (
	"encoding/json"
	"errors"
	"io"
	"net/http"
	"os"
	"strconv"
	"strings"

	"github.com/gin-gonic/gin"

	"github.com/jiangyixi/personal-profile/backend/internal/repository"
)

// AgentConversationHandler Agent 对话接口。
type AgentConversationHandler struct {
	convRepo *repository.AgentConversationRepo
	msgRepo  *repository.AgentMessageRepo
}

func NewAgentConversationHandler(convRepo *repository.AgentConversationRepo, msgRepo *repository.AgentMessageRepo) *AgentConversationHandler {
	return &AgentConversationHandler{convRepo: convRepo, msgRepo: msgRepo}
}

type agentConversationDTO struct {
	ID        uint64 `json:"id"`
	Title     string `json:"title"`
	Status    string `json:"status"`
	CreatedAt string `json:"createdAt"`
	UpdatedAt string `json:"updatedAt"`
}

// GetConversations GET /api/private/agent/conversations
func (h *AgentConversationHandler) GetConversations(c *gin.Context) {
	ownerID := getOwnerIDFromContext(c)
	convs, err := h.convRepo.FindByOwnerID(ownerID)
	if err != nil {
		Fail(c, http.StatusInternalServerError, 50000, "查询失败")
		return
	}
	list := make([]agentConversationDTO, len(convs))
	for i := range convs {
		list[i] = agentConversationDTO{
			ID:        convs[i].ID,
			Title:     convs[i].Title,
			Status:    convs[i].Status,
			CreatedAt: convs[i].CreatedAt.UTC().Format("2006-01-02T15:04:05Z"),
			UpdatedAt: convs[i].UpdatedAt.UTC().Format("2006-01-02T15:04:05Z"),
		}
	}
	OK(c, list)
}

// DeleteConversation DELETE /api/private/agent/conversations/:id
func (h *AgentConversationHandler) DeleteConversation(c *gin.Context) {
	id, err := strconv.ParseUint(c.Param("id"), 10, 64)
	if err != nil {
		Fail(c, http.StatusBadRequest, 40001, "id 格式错误")
		return
	}
	// 验证存在
	_, err = h.convRepo.FindByID(id)
	if errors.Is(err, repository.ErrNotFound) {
		Fail(c, http.StatusNotFound, 40400, "对话不存在")
		return
	}
	if err != nil {
		Fail(c, http.StatusInternalServerError, 50000, "查询失败")
		return
	}
	// 级联删除消息
	_ = h.msgRepo.DeleteByConversationID(id)
	if err := h.convRepo.Delete(id); err != nil {
		Fail(c, http.StatusInternalServerError, 50000, "删除失败")
		return
	}
	OK(c, gin.H{"id": id})
}

// ProxyConversationHistory 代理调用 Python agent-service 的聊天历史接口。
func (h *AgentConversationHandler) ProxyConversationHistory(c *gin.Context) {
	id, err := strconv.ParseUint(c.Param("id"), 10, 64)
	if err != nil {
		Fail(c, http.StatusBadRequest, 40001, "id 格式错误")
		return
	}

	conv, err := h.convRepo.FindByID(id)
	if errors.Is(err, repository.ErrNotFound) {
		Fail(c, http.StatusNotFound, 40400, "对话不存在")
		return
	}
	if err != nil {
		Fail(c, http.StatusInternalServerError, 50000, "查询失败")
		return
	}
	if conv.OwnerID != getOwnerIDFromContext(c) {
		Fail(c, http.StatusNotFound, 40400, "对话不存在")
		return
	}

	url := agentServiceURL() + "/api/chat/history/" + strconv.FormatUint(id, 10)
	if c.Request.URL.RawQuery != "" {
		url += "?" + c.Request.URL.RawQuery
	}

	req, err := http.NewRequestWithContext(c.Request.Context(), http.MethodGet, url, nil)
	if err != nil {
		Fail(c, http.StatusInternalServerError, 50000, "构建请求失败")
		return
	}
	if auth := c.GetHeader("Authorization"); auth != "" {
		req.Header.Set("Authorization", auth)
	}

	proxyAgentJSON(c, req)
}

func proxyAgentJSON(c *gin.Context, req *http.Request) {
	resp, err := http.DefaultClient.Do(req)
	if err != nil {
		Fail(c, http.StatusBadGateway, 50200, "Agent 服务不可用")
		return
	}
	defer resp.Body.Close()

	body, err := io.ReadAll(resp.Body)
	if err != nil {
		Fail(c, http.StatusInternalServerError, 50000, "读取 Agent 响应失败")
		return
	}

	if resp.StatusCode < http.StatusOK || resp.StatusCode >= http.StatusMultipleChoices {
		Fail(c, resp.StatusCode, agentStatusBizCode(resp.StatusCode), agentErrorMessage(body, resp.Status))
		return
	}

	if strings.TrimSpace(string(body)) == "" {
		OK(c, gin.H{})
		return
	}

	var payload any
	if err := json.Unmarshal(body, &payload); err != nil {
		Fail(c, http.StatusBadGateway, 50200, "Agent 响应格式错误")
		return
	}

	OK(c, payload)
}

func agentStatusBizCode(status int) int {
	switch status {
	case http.StatusBadRequest, http.StatusUnprocessableEntity:
		return 40001
	case http.StatusUnauthorized:
		return 40100
	case http.StatusForbidden:
		return 40300
	case http.StatusNotFound:
		return 40400
	default:
		return 50000
	}
}

func agentErrorMessage(body []byte, fallback string) string {
	var payload map[string]any
	if err := json.Unmarshal(body, &payload); err != nil {
		return fallback
	}
	for _, key := range []string{"detail", "message", "error"} {
		value, ok := payload[key]
		if !ok {
			continue
		}
		if text, ok := value.(string); ok && strings.TrimSpace(text) != "" {
			return text
		}
	}
	return fallback
}

// agentServiceURL 返回 Python Agent 服务地址。
func agentServiceURL() string {
	if v := os.Getenv("AGENT_SERVICE_URL"); v != "" {
		return v
	}
	return "http://localhost:8000"
}

// ProxyGeneratePlan 代理调用 Python agent-service 的 generate plan 接口。
func ProxyGeneratePlan(c *gin.Context) {
	url := agentServiceURL() + "/api/generate/plan"

	req, err := http.NewRequestWithContext(c.Request.Context(), http.MethodPost, url, c.Request.Body)
	if err != nil {
		Fail(c, http.StatusInternalServerError, 50000, "构建请求失败")
		return
	}
	req.Header.Set("Content-Type", "application/json")
	if auth := c.GetHeader("Authorization"); auth != "" {
		req.Header.Set("Authorization", auth)
	}

	resp, err := http.DefaultClient.Do(req)
	if err != nil {
		Fail(c, http.StatusBadGateway, 50200, "Agent 服务不可用")
		return
	}
	defer resp.Body.Close()

	c.Status(resp.StatusCode)
	for k, vs := range resp.Header {
		for _, v := range vs {
			c.Header(k, v)
		}
	}
	io.Copy(c.Writer, resp.Body)
}
