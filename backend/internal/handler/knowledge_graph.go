package handler

import (
	"encoding/json"
	"errors"
	"io"
	"net/http"
	"sort"
	"strconv"
	"strings"
	"time"

	"github.com/gin-gonic/gin"
	"gorm.io/datatypes"

	"github.com/jiangyixi/personal-profile/backend/internal/model"
	"github.com/jiangyixi/personal-profile/backend/internal/repository"
)

var (
	validKnowledgeNodeTypes = map[string]bool{
		"skill": true, "concept": true, "project": true, "goal": true, "weakness": true, "resource": true,
	}
	validKnowledgeStatuses = map[string]bool{
		"active": true, "archived": true,
	}
	validKnowledgeMasteryLevels = map[string]bool{
		"unknown": true, "learning": true, "familiar": true, "proficient": true,
	}
	validKnowledgeEdgeTypes = map[string]bool{
		"depends_on": true, "contains": true, "supports_goal": true, "used_in_project": true,
		"has_weakness": true, "recommended_resource": true, "next_step": true, "proves": true,
	}
	validKnowledgeSuggestionTypes = map[string]bool{
		"weakness": true, "resource": true, "context_update": true, "edge": true,
		"goal_update": true, "plan_update": true,
	}
	validKnowledgeSuggestionStatuses = map[string]bool{
		"pending": true, "accepted": true, "rejected": true, "expired": true,
	}
)

type KnowledgeGraphHandler struct {
	nodeRepo       *repository.KnowledgeNodeRepo
	edgeRepo       *repository.KnowledgeEdgeRepo
	goalRepo       *repository.LearningGoalRepo
	bootstrapRepo  *repository.KnowledgeBootstrapRepo
	suggestionRepo *repository.KnowledgeSuggestionRepo
	syncRepo       *repository.KnowledgeSyncRepo
}

func NewKnowledgeGraphHandler(
	nodeRepo *repository.KnowledgeNodeRepo,
	edgeRepo *repository.KnowledgeEdgeRepo,
	goalRepo *repository.LearningGoalRepo,
	bootstrapRepo *repository.KnowledgeBootstrapRepo,
	suggestionRepo *repository.KnowledgeSuggestionRepo,
	syncRepo *repository.KnowledgeSyncRepo,
) *KnowledgeGraphHandler {
	return &KnowledgeGraphHandler{
		nodeRepo:       nodeRepo,
		edgeRepo:       edgeRepo,
		goalRepo:       goalRepo,
		bootstrapRepo:  bootstrapRepo,
		suggestionRepo: suggestionRepo,
		syncRepo:       syncRepo,
	}
}

type knowledgeNodeDTO struct {
	ID           uint64         `json:"id"`
	NodeType     string         `json:"nodeType"`
	Name         string         `json:"name"`
	Slug         string         `json:"slug"`
	Description  *string        `json:"description"`
	Status       string         `json:"status"`
	MasteryLevel string         `json:"masteryLevel"`
	Importance   int            `json:"importance"`
	Metadata     map[string]any `json:"metadata"`
	CreatedAt    string         `json:"createdAt"`
	UpdatedAt    string         `json:"updatedAt"`
}

type knowledgeEdgeDTO struct {
	ID           uint64         `json:"id"`
	SourceNodeID uint64         `json:"sourceNodeId"`
	TargetNodeID uint64         `json:"targetNodeId"`
	EdgeType     string         `json:"edgeType"`
	Weight       int            `json:"weight"`
	Description  *string        `json:"description"`
	Metadata     map[string]any `json:"metadata"`
	CreatedAt    string         `json:"createdAt"`
	UpdatedAt    string         `json:"updatedAt"`
}

type knowledgeNodeReq struct {
	NodeType     string         `json:"nodeType"`
	Name         string         `json:"name"`
	Slug         string         `json:"slug"`
	Description  *string        `json:"description"`
	Status       string         `json:"status"`
	MasteryLevel string         `json:"masteryLevel"`
	Importance   int            `json:"importance"`
	Metadata     map[string]any `json:"metadata"`
}

type knowledgeEdgeReq struct {
	SourceNodeID uint64         `json:"sourceNodeId"`
	TargetNodeID uint64         `json:"targetNodeId"`
	EdgeType     string         `json:"edgeType"`
	Weight       int            `json:"weight"`
	Description  *string        `json:"description"`
	Metadata     map[string]any `json:"metadata"`
}

type knowledgeInitializeReq struct {
	Sources       []string `json:"sources"`
	OverwriteAuto *bool    `json:"overwriteAuto"`
}

type knowledgeSyncReq struct {
	GoalID uint64   `json:"goalId"`
	Scope  []string `json:"scope"`
	DryRun bool     `json:"dryRun"`
}

type knowledgeNextPathStep struct {
	Node                 *model.KnowledgeNode
	Edge                 *model.KnowledgeEdge
	Metadata             map[string]any
	RelatedWeaknesses    []string
	RecommendedResources []string
}

func toKnowledgeNodeDTO(node *model.KnowledgeNode) knowledgeNodeDTO {
	return knowledgeNodeDTO{
		ID:           node.ID,
		NodeType:     node.NodeType,
		Name:         node.Name,
		Slug:         node.Slug,
		Description:  node.Description,
		Status:       node.Status,
		MasteryLevel: node.MasteryLevel,
		Importance:   node.Importance,
		Metadata:     toKnowledgeMetadataMap(node.Metadata),
		CreatedAt:    node.CreatedAt.Format("2006-01-02T15:04:05Z07:00"),
		UpdatedAt:    node.UpdatedAt.Format("2006-01-02T15:04:05Z07:00"),
	}
}

func toKnowledgeEdgeDTO(edge *model.KnowledgeEdge) knowledgeEdgeDTO {
	return knowledgeEdgeDTO{
		ID:           edge.ID,
		SourceNodeID: edge.SourceNodeID,
		TargetNodeID: edge.TargetNodeID,
		EdgeType:     edge.EdgeType,
		Weight:       edge.Weight,
		Description:  edge.Description,
		Metadata:     toKnowledgeMetadataMap(edge.Metadata),
		CreatedAt:    edge.CreatedAt.Format("2006-01-02T15:04:05Z07:00"),
		UpdatedAt:    edge.UpdatedAt.Format("2006-01-02T15:04:05Z07:00"),
	}
}

func toKnowledgeMetadataMap(data datatypes.JSON) map[string]any {
	if len(data) == 0 {
		return map[string]any{}
	}
	var out map[string]any
	if err := json.Unmarshal(data, &out); err != nil {
		return map[string]any{}
	}
	if out == nil {
		return map[string]any{}
	}
	return out
}

func (h *KnowledgeGraphHandler) GetNodes(c *gin.Context) {
	ownerID := getOwnerIDFromContext(c)
	nodes, err := h.nodeRepo.FindAllByOwnerID(
		ownerID,
		strings.TrimSpace(c.Query("nodeType")),
		strings.TrimSpace(c.Query("status")),
		strings.TrimSpace(c.Query("keyword")),
	)
	if err != nil {
		Fail(c, http.StatusInternalServerError, 50000, "查询失败")
		return
	}
	list := make([]knowledgeNodeDTO, len(nodes))
	for i := range nodes {
		list[i] = toKnowledgeNodeDTO(&nodes[i])
	}
	OK(c, list)
}

func (h *KnowledgeGraphHandler) CreateNode(c *gin.Context) {
	var req knowledgeNodeReq
	if err := c.ShouldBindJSON(&req); err != nil {
		Fail(c, http.StatusBadRequest, 40001, "参数错误")
		return
	}
	node, message := buildKnowledgeNodeForCreate(getOwnerIDFromContext(c), &req)
	if message != "" {
		Fail(c, http.StatusBadRequest, 40001, message)
		return
	}
	if _, err := h.nodeRepo.FindByOwnerIDAndSlug(node.OwnerID, node.Slug); err == nil {
		Fail(c, http.StatusBadRequest, 40001, "slug 已存在")
		return
	} else if !errors.Is(err, repository.ErrNotFound) {
		Fail(c, http.StatusInternalServerError, 50000, "查询失败")
		return
	}
	if err := h.nodeRepo.Create(node); err != nil {
		Fail(c, http.StatusInternalServerError, 50000, "创建失败")
		return
	}
	OK(c, toKnowledgeNodeDTO(node))
}

func (h *KnowledgeGraphHandler) UpdateNode(c *gin.Context) {
	id, err := strconv.ParseUint(c.Param("id"), 10, 64)
	if err != nil {
		Fail(c, http.StatusBadRequest, 40001, "id 格式错误")
		return
	}
	ownerID := getOwnerIDFromContext(c)
	node, err := h.nodeRepo.FindByIDAndOwnerID(id, ownerID)
	if errors.Is(err, repository.ErrNotFound) {
		Fail(c, http.StatusNotFound, 40400, "节点不存在")
		return
	}
	if err != nil {
		Fail(c, http.StatusInternalServerError, 50000, "查询失败")
		return
	}

	var req knowledgeNodeReq
	if err := c.ShouldBindJSON(&req); err != nil {
		Fail(c, http.StatusBadRequest, 40001, "参数错误")
		return
	}
	if message := applyKnowledgeNodeUpdate(node, &req); message != "" {
		Fail(c, http.StatusBadRequest, 40001, message)
		return
	}
	if req.Slug != "" {
		existing, err := h.nodeRepo.FindByOwnerIDAndSlug(ownerID, strings.TrimSpace(req.Slug))
		if err == nil && existing.ID != node.ID {
			Fail(c, http.StatusBadRequest, 40001, "slug 已存在")
			return
		}
		if err != nil && !errors.Is(err, repository.ErrNotFound) {
			Fail(c, http.StatusInternalServerError, 50000, "查询失败")
			return
		}
	}
	if err := h.nodeRepo.Update(node); err != nil {
		Fail(c, http.StatusInternalServerError, 50000, "更新失败")
		return
	}
	OK(c, toKnowledgeNodeDTO(node))
}

func (h *KnowledgeGraphHandler) DeleteNode(c *gin.Context) {
	id, err := strconv.ParseUint(c.Param("id"), 10, 64)
	if err != nil {
		Fail(c, http.StatusBadRequest, 40001, "id 格式错误")
		return
	}
	ownerID := getOwnerIDFromContext(c)
	if _, err := h.nodeRepo.FindByIDAndOwnerID(id, ownerID); errors.Is(err, repository.ErrNotFound) {
		Fail(c, http.StatusNotFound, 40400, "节点不存在")
		return
	} else if err != nil {
		Fail(c, http.StatusInternalServerError, 50000, "查询失败")
		return
	}
	if err := h.nodeRepo.Delete(id); err != nil {
		Fail(c, http.StatusInternalServerError, 50000, "删除失败")
		return
	}
	if err := h.edgeRepo.SoftDeleteByNodeID(ownerID, id); err != nil {
		Fail(c, http.StatusInternalServerError, 50000, "删除关联关系失败")
		return
	}
	OK(c, gin.H{"id": id})
}

func (h *KnowledgeGraphHandler) GetEdges(c *gin.Context) {
	ownerID := getOwnerIDFromContext(c)
	sourceNodeID, _ := strconv.ParseUint(c.Query("sourceNodeId"), 10, 64)
	targetNodeID, _ := strconv.ParseUint(c.Query("targetNodeId"), 10, 64)
	edges, err := h.edgeRepo.FindAllByOwnerID(ownerID, strings.TrimSpace(c.Query("edgeType")), sourceNodeID, targetNodeID)
	if err != nil {
		Fail(c, http.StatusInternalServerError, 50000, "查询失败")
		return
	}
	list := make([]knowledgeEdgeDTO, len(edges))
	for i := range edges {
		list[i] = toKnowledgeEdgeDTO(&edges[i])
	}
	OK(c, list)
}

func (h *KnowledgeGraphHandler) CreateEdge(c *gin.Context) {
	var req knowledgeEdgeReq
	if err := c.ShouldBindJSON(&req); err != nil {
		Fail(c, http.StatusBadRequest, 40001, "参数错误")
		return
	}
	edge, message := h.buildKnowledgeEdgeForCreate(getOwnerIDFromContext(c), &req)
	if message != "" {
		Fail(c, http.StatusBadRequest, 40001, message)
		return
	}
	if _, err := h.edgeRepo.FindByUnique(edge.OwnerID, edge.SourceNodeID, edge.TargetNodeID, edge.EdgeType); err == nil {
		Fail(c, http.StatusBadRequest, 40001, "关系已存在")
		return
	} else if !errors.Is(err, repository.ErrNotFound) {
		Fail(c, http.StatusInternalServerError, 50000, "查询失败")
		return
	}
	if err := h.edgeRepo.Create(edge); err != nil {
		Fail(c, http.StatusInternalServerError, 50000, "创建失败")
		return
	}
	OK(c, toKnowledgeEdgeDTO(edge))
}

func (h *KnowledgeGraphHandler) UpdateEdge(c *gin.Context) {
	id, err := strconv.ParseUint(c.Param("id"), 10, 64)
	if err != nil {
		Fail(c, http.StatusBadRequest, 40001, "id 格式错误")
		return
	}
	ownerID := getOwnerIDFromContext(c)
	edge, err := h.edgeRepo.FindByIDAndOwnerID(id, ownerID)
	if errors.Is(err, repository.ErrNotFound) {
		Fail(c, http.StatusNotFound, 40400, "关系不存在")
		return
	}
	if err != nil {
		Fail(c, http.StatusInternalServerError, 50000, "查询失败")
		return
	}

	var req knowledgeEdgeReq
	if err := c.ShouldBindJSON(&req); err != nil {
		Fail(c, http.StatusBadRequest, 40001, "参数错误")
		return
	}
	if message := h.applyKnowledgeEdgeUpdate(ownerID, edge, &req); message != "" {
		Fail(c, http.StatusBadRequest, 40001, message)
		return
	}
	existing, err := h.edgeRepo.FindByUnique(ownerID, edge.SourceNodeID, edge.TargetNodeID, edge.EdgeType)
	if err == nil && existing.ID != edge.ID {
		Fail(c, http.StatusBadRequest, 40001, "关系已存在")
		return
	}
	if err != nil && !errors.Is(err, repository.ErrNotFound) {
		Fail(c, http.StatusInternalServerError, 50000, "查询失败")
		return
	}
	if err := h.edgeRepo.Update(edge); err != nil {
		Fail(c, http.StatusInternalServerError, 50000, "更新失败")
		return
	}
	OK(c, toKnowledgeEdgeDTO(edge))
}

func (h *KnowledgeGraphHandler) DeleteEdge(c *gin.Context) {
	id, err := strconv.ParseUint(c.Param("id"), 10, 64)
	if err != nil {
		Fail(c, http.StatusBadRequest, 40001, "id 格式错误")
		return
	}
	ownerID := getOwnerIDFromContext(c)
	if _, err := h.edgeRepo.FindByIDAndOwnerID(id, ownerID); errors.Is(err, repository.ErrNotFound) {
		Fail(c, http.StatusNotFound, 40400, "关系不存在")
		return
	} else if err != nil {
		Fail(c, http.StatusInternalServerError, 50000, "查询失败")
		return
	}
	if err := h.edgeRepo.Delete(id); err != nil {
		Fail(c, http.StatusInternalServerError, 50000, "删除失败")
		return
	}
	OK(c, gin.H{"id": id})
}

func (h *KnowledgeGraphHandler) Initialize(c *gin.Context) {
	var req knowledgeInitializeReq
	if err := c.ShouldBindJSON(&req); err != nil && !errors.Is(err, io.EOF) {
		Fail(c, http.StatusBadRequest, 40001, "参数错误")
		return
	}
	overwriteAuto := true
	if req.OverwriteAuto != nil {
		overwriteAuto = *req.OverwriteAuto
	}
	result, err := h.bootstrapRepo.Initialize(getOwnerIDFromContext(c), req.Sources, overwriteAuto)
	if err != nil {
		Fail(c, http.StatusInternalServerError, 50000, "初始化失败")
		return
	}
	OK(c, gin.H{
		"nodeSummary": gin.H{
			"created": result.NodeCreated,
			"updated": result.NodeUpdated,
			"skipped": result.NodeSkipped,
		},
		"edgeSummary": gin.H{
			"created": result.EdgeCreated,
			"updated": result.EdgeUpdated,
			"skipped": result.EdgeSkipped,
		},
		"sources": result.Sources,
	})
}

func (h *KnowledgeGraphHandler) GetIntegrity(c *gin.Context) {
	goalID, err := strconv.ParseUint(c.Query("goalId"), 10, 64)
	if err != nil || goalID == 0 {
		Fail(c, http.StatusBadRequest, 40001, "goalId 格式错误")
		return
	}
	result, err := h.syncRepo.CheckIntegrity(getOwnerIDFromContext(c), goalID)
	if errors.Is(err, repository.ErrNotFound) {
		Fail(c, http.StatusNotFound, 40400, "目标不存在")
		return
	}
	if err != nil {
		Fail(c, http.StatusInternalServerError, 50000, "完整性检查失败")
		return
	}
	OK(c, result)
}

func (h *KnowledgeGraphHandler) SyncKnowledge(c *gin.Context) {
	var req knowledgeSyncReq
	if err := c.ShouldBindJSON(&req); err != nil {
		Fail(c, http.StatusBadRequest, 40001, "参数错误")
		return
	}
	if req.GoalID == 0 {
		Fail(c, http.StatusBadRequest, 40001, "goalId 不能为空")
		return
	}
	result, err := h.syncRepo.SyncGoal(repository.KnowledgeSyncInput{
		OwnerID: getOwnerIDFromContext(c),
		GoalID:  req.GoalID,
		Scope:   req.Scope,
		DryRun:  req.DryRun,
	})
	if errors.Is(err, repository.ErrInvalidKnowledgeSyncInput) {
		Fail(c, http.StatusBadRequest, 40001, "scope 非法")
		return
	}
	if errors.Is(err, repository.ErrNotFound) {
		Fail(c, http.StatusNotFound, 40400, "目标不存在")
		return
	}
	if err != nil {
		Fail(c, http.StatusInternalServerError, 50000, "同步失败")
		return
	}
	OK(c, result)
}

func (h *KnowledgeGraphHandler) GetSummary(c *gin.Context) {
	ownerID := getOwnerIDFromContext(c)
	nodeCount, err := h.nodeRepo.CountByOwnerIDAndType(ownerID, "")
	if err != nil {
		Fail(c, http.StatusInternalServerError, 50000, "查询失败")
		return
	}
	edgeCount, err := h.edgeRepo.CountByOwnerID(ownerID)
	if err != nil {
		Fail(c, http.StatusInternalServerError, 50000, "查询失败")
		return
	}
	goalCount, err := h.nodeRepo.CountByOwnerIDAndType(ownerID, "goal")
	if err != nil {
		Fail(c, http.StatusInternalServerError, 50000, "查询失败")
		return
	}
	weaknessCount, err := h.nodeRepo.CountByOwnerIDAndType(ownerID, "weakness")
	if err != nil {
		Fail(c, http.StatusInternalServerError, 50000, "查询失败")
		return
	}
	resourceCount, err := h.nodeRepo.CountByOwnerIDAndType(ownerID, "resource")
	if err != nil {
		Fail(c, http.StatusInternalServerError, 50000, "查询失败")
		return
	}
	skillCount, err := h.nodeRepo.CountByOwnerIDAndType(ownerID, "skill")
	if err != nil {
		Fail(c, http.StatusInternalServerError, 50000, "查询失败")
		return
	}
	projectCount, err := h.nodeRepo.CountByOwnerIDAndType(ownerID, "project")
	if err != nil {
		Fail(c, http.StatusInternalServerError, 50000, "查询失败")
		return
	}
	coveredGoals, err := h.nodeRepo.CountCoveredGoalNodes(ownerID)
	if err != nil {
		Fail(c, http.StatusInternalServerError, 50000, "查询失败")
		return
	}
	OK(c, gin.H{
		"nodeCount":     nodeCount,
		"edgeCount":     edgeCount,
		"goalCount":     goalCount,
		"weaknessCount": weaknessCount,
		"resourceCount": resourceCount,
		"coverage": gin.H{
			"goalsLinked":    coveredGoals,
			"skillsLinked":   skillCount,
			"projectsLinked": projectCount,
		},
	})
}

func (h *KnowledgeGraphHandler) GetGoalGraph(c *gin.Context) {
	goalID, err := strconv.ParseUint(c.Param("goalId"), 10, 64)
	if err != nil {
		Fail(c, http.StatusBadRequest, 40001, "goalId 格式错误")
		return
	}
	ownerID := getOwnerIDFromContext(c)
	goal, err := h.goalRepo.FindByID(goalID)
	if errors.Is(err, repository.ErrNotFound) {
		Fail(c, http.StatusNotFound, 40400, "目标不存在")
		return
	}
	if err != nil || goal.OwnerID != ownerID {
		Fail(c, http.StatusNotFound, 40400, "目标不存在")
		return
	}
	goalNode, err := h.nodeRepo.FindBySource(ownerID, "goal", "learning_goal", goalID)
	if errors.Is(err, repository.ErrNotFound) {
		Fail(c, http.StatusNotFound, 40400, "目标尚未关联图谱节点")
		return
	}
	if err != nil {
		Fail(c, http.StatusInternalServerError, 50000, "查询失败")
		return
	}
	edges, err := h.edgeRepo.FindAllByOwnerID(ownerID, "", 0, goalNode.ID)
	if err != nil {
		Fail(c, http.StatusInternalServerError, 50000, "查询失败")
		return
	}

	nodeMap := map[uint64]*model.KnowledgeNode{goalNode.ID: goalNode}
	filteredEdges := make([]knowledgeEdgeDTO, 0, len(edges))
	for i := range edges {
		if edges[i].TargetNodeID != goalNode.ID {
			continue
		}
		sourceNode, err := h.nodeRepo.FindByIDAndOwnerID(edges[i].SourceNodeID, ownerID)
		if err != nil {
			continue
		}
		nodeMap[sourceNode.ID] = sourceNode
		filteredEdges = append(filteredEdges, toKnowledgeEdgeDTO(&edges[i]))
	}

	nodes := make([]knowledgeNodeDTO, 0, len(nodeMap))
	for _, node := range nodeMap {
		nodes = append(nodes, toKnowledgeNodeDTO(node))
	}

	missingSignals := make([]string, 0, 2)
	if !hasKnowledgeEdgeType(filteredEdges, "recommended_resource") {
		missingSignals = append(missingSignals, "该目标尚未关联 recommended_resource")
	}
	if !hasKnowledgeEdgeType(filteredEdges, "has_weakness") {
		missingSignals = append(missingSignals, "该目标尚未关联 has_weakness")
	}

	OK(c, gin.H{
		"goal": gin.H{
			"id":    goal.ID,
			"title": goal.Title,
		},
		"nodes":          nodes,
		"edges":          filteredEdges,
		"missingSignals": missingSignals,
	})
}

func (h *KnowledgeGraphHandler) GetGoalNextPath(c *gin.Context) {
	goalID, err := strconv.ParseUint(c.Param("goalId"), 10, 64)
	if err != nil {
		Fail(c, http.StatusBadRequest, 40001, "goalId 格式错误")
		return
	}
	ownerID := getOwnerIDFromContext(c)
	goal, err := h.goalRepo.FindByID(goalID)
	if errors.Is(err, repository.ErrNotFound) {
		Fail(c, http.StatusNotFound, 40400, "目标不存在")
		return
	}
	if err != nil || goal.OwnerID != ownerID {
		Fail(c, http.StatusNotFound, 40400, "目标不存在")
		return
	}
	goalNode, err := h.nodeRepo.FindBySource(ownerID, "goal", "learning_goal", goalID)
	if errors.Is(err, repository.ErrNotFound) {
		Fail(c, http.StatusNotFound, 40400, "目标尚未关联图谱节点")
		return
	}
	if err != nil {
		Fail(c, http.StatusInternalServerError, 50000, "查询失败")
		return
	}

	edges, err := h.edgeRepo.FindAllByOwnerID(ownerID, "", 0, goalNode.ID)
	if err != nil {
		Fail(c, http.StatusInternalServerError, 50000, "查询失败")
		return
	}
	steps := make([]knowledgeNextPathStep, 0)
	for i := range edges {
		if edges[i].TargetNodeID != goalNode.ID {
			continue
		}
		if edges[i].EdgeType != "supports_goal" && edges[i].EdgeType != "next_step" {
			continue
		}
		node, err := h.nodeRepo.FindByIDAndOwnerID(edges[i].SourceNodeID, ownerID)
		if err != nil {
			continue
		}
		relatedWeaknesses, resources := h.collectKnowledgeRelatedSignals(ownerID, node.ID)
		steps = append(steps, knowledgeNextPathStep{
			Node:                 node,
			Edge:                 &edges[i],
			Metadata:             toKnowledgeMetadataMap(node.Metadata),
			RelatedWeaknesses:    relatedWeaknesses,
			RecommendedResources: resources,
		})
	}
	sort.SliceStable(steps, func(i, j int) bool {
		return compareKnowledgeNextPathStep(steps[i], steps[j])
	})
	stepDTOs := make([]gin.H, 0, len(steps))
	for _, step := range steps {
		stepDTOs = append(stepDTOs, knowledgeNextPathStepDTO(step))
	}
	OK(c, gin.H{
		"goal": gin.H{
			"id":    goal.ID,
			"title": goal.Title,
		},
		"steps": stepDTOs,
	})
}

func buildKnowledgeNodeForCreate(ownerID uint64, req *knowledgeNodeReq) (*model.KnowledgeNode, string) {
	nodeType := strings.TrimSpace(req.NodeType)
	if !validKnowledgeNodeTypes[nodeType] {
		return nil, "nodeType 非法"
	}
	name := strings.TrimSpace(req.Name)
	if name == "" {
		return nil, "name 不能为空"
	}
	if len([]rune(name)) > 128 {
		return nil, "name 长度不能超过 128"
	}
	slug := strings.TrimSpace(req.Slug)
	if slug == "" {
		return nil, "slug 不能为空"
	}
	if len([]rune(slug)) > 160 || !isValidKnowledgeSlug(slug) {
		return nil, "slug 格式非法"
	}
	status := defaultStr(req.Status, "active")
	if !validKnowledgeStatuses[status] {
		return nil, "status 非法"
	}
	masteryLevel := defaultStr(req.MasteryLevel, "unknown")
	if !validKnowledgeMasteryLevels[masteryLevel] {
		return nil, "masteryLevel 非法"
	}
	return &model.KnowledgeNode{
		OwnerID:      ownerID,
		NodeType:     nodeType,
		Name:         name,
		Slug:         slug,
		Description:  req.Description,
		Status:       status,
		MasteryLevel: masteryLevel,
		Importance:   req.Importance,
		Metadata:     model.JSONMapToDatatypesJSON(req.Metadata),
	}, ""
}

func applyKnowledgeNodeUpdate(node *model.KnowledgeNode, req *knowledgeNodeReq) string {
	if req.NodeType != "" {
		nodeType := strings.TrimSpace(req.NodeType)
		if !validKnowledgeNodeTypes[nodeType] {
			return "nodeType 非法"
		}
		node.NodeType = nodeType
	}
	if req.Name != "" {
		name := strings.TrimSpace(req.Name)
		if len([]rune(name)) > 128 {
			return "name 长度不能超过 128"
		}
		node.Name = name
	}
	if req.Slug != "" {
		slug := strings.TrimSpace(req.Slug)
		if len([]rune(slug)) > 160 || !isValidKnowledgeSlug(slug) {
			return "slug 格式非法"
		}
		node.Slug = slug
	}
	if req.Description != nil {
		node.Description = req.Description
	}
	if req.Status != "" {
		status := strings.TrimSpace(req.Status)
		if !validKnowledgeStatuses[status] {
			return "status 非法"
		}
		node.Status = status
	}
	if req.MasteryLevel != "" {
		level := strings.TrimSpace(req.MasteryLevel)
		if !validKnowledgeMasteryLevels[level] {
			return "masteryLevel 非法"
		}
		node.MasteryLevel = level
	}
	node.Importance = req.Importance
	if req.Metadata != nil {
		node.Metadata = model.JSONMapToDatatypesJSON(req.Metadata)
	}
	return ""
}

func (h *KnowledgeGraphHandler) buildKnowledgeEdgeForCreate(ownerID uint64, req *knowledgeEdgeReq) (*model.KnowledgeEdge, string) {
	if req.SourceNodeID == 0 || req.TargetNodeID == 0 {
		return nil, "sourceNodeId 和 targetNodeId 不能为空"
	}
	if req.SourceNodeID == req.TargetNodeID {
		return nil, "sourceNodeId 和 targetNodeId 不能相同"
	}
	edgeType := strings.TrimSpace(req.EdgeType)
	if !validKnowledgeEdgeTypes[edgeType] {
		return nil, "edgeType 非法"
	}
	if _, err := h.nodeRepo.FindByIDAndOwnerID(req.SourceNodeID, ownerID); err != nil {
		return nil, "sourceNodeId 对应节点不存在"
	}
	if _, err := h.nodeRepo.FindByIDAndOwnerID(req.TargetNodeID, ownerID); err != nil {
		return nil, "targetNodeId 对应节点不存在"
	}
	return &model.KnowledgeEdge{
		OwnerID:      ownerID,
		SourceNodeID: req.SourceNodeID,
		TargetNodeID: req.TargetNodeID,
		EdgeType:     edgeType,
		Weight:       req.Weight,
		Description:  req.Description,
		Metadata:     model.JSONMapToDatatypesJSON(req.Metadata),
	}, ""
}

func (h *KnowledgeGraphHandler) applyKnowledgeEdgeUpdate(ownerID uint64, edge *model.KnowledgeEdge, req *knowledgeEdgeReq) string {
	if req.SourceNodeID > 0 {
		if _, err := h.nodeRepo.FindByIDAndOwnerID(req.SourceNodeID, ownerID); err != nil {
			return "sourceNodeId 对应节点不存在"
		}
		edge.SourceNodeID = req.SourceNodeID
	}
	if req.TargetNodeID > 0 {
		if _, err := h.nodeRepo.FindByIDAndOwnerID(req.TargetNodeID, ownerID); err != nil {
			return "targetNodeId 对应节点不存在"
		}
		edge.TargetNodeID = req.TargetNodeID
	}
	if edge.SourceNodeID == edge.TargetNodeID {
		return "sourceNodeId 和 targetNodeId 不能相同"
	}
	if req.EdgeType != "" {
		edgeType := strings.TrimSpace(req.EdgeType)
		if !validKnowledgeEdgeTypes[edgeType] {
			return "edgeType 非法"
		}
		edge.EdgeType = edgeType
	}
	edge.Weight = req.Weight
	if req.Description != nil {
		edge.Description = req.Description
	}
	if req.Metadata != nil {
		edge.Metadata = model.JSONMapToDatatypesJSON(req.Metadata)
	}
	return ""
}

func (h *KnowledgeGraphHandler) collectKnowledgeRelatedSignals(ownerID, nodeID uint64) ([]string, []string) {
	weaknessEdges, _ := h.edgeRepo.FindAllByOwnerID(ownerID, "has_weakness", nodeID, 0)
	resourceEdges, _ := h.edgeRepo.FindAllByOwnerID(ownerID, "recommended_resource", nodeID, 0)

	weaknesses := make([]string, 0, len(weaknessEdges))
	for i := range weaknessEdges {
		node, err := h.nodeRepo.FindByIDAndOwnerID(weaknessEdges[i].TargetNodeID, ownerID)
		if err == nil {
			weaknesses = append(weaknesses, node.Name)
		}
	}

	resources := make([]string, 0, len(resourceEdges))
	for i := range resourceEdges {
		node, err := h.nodeRepo.FindByIDAndOwnerID(resourceEdges[i].TargetNodeID, ownerID)
		if err == nil {
			resources = append(resources, node.Name)
		}
	}
	return weaknesses, resources
}

func buildKnowledgeReason(edgeType string, weaknesses, resources []string) string {
	switch edgeType {
	case "next_step":
		return "该节点通过 next_step 被标记为当前目标的下一步"
	default:
		if len(weaknesses) > 0 {
			return "该节点通过 supports_goal 直接支撑目标，且存在薄弱点关联"
		}
		if len(resources) > 0 {
			return "该节点通过 supports_goal 直接支撑目标，且已关联推荐资料"
		}
		return "该节点通过 supports_goal 直接支撑目标"
	}
}

func compareKnowledgeNextPathStep(a, b knowledgeNextPathStep) bool {
	aTask := a.Metadata["source"] == "learning_task"
	bTask := b.Metadata["source"] == "learning_task"
	if aTask != bTask {
		return aTask
	}
	if aTask && bTask {
		if aDone, bDone := knowledgeStepDone(a), knowledgeStepDone(b); aDone != bDone {
			return !aDone
		}
		if aFuture, bFuture := knowledgeStepFuture(a), knowledgeStepFuture(b); aFuture != bFuture {
			return !aFuture
		}
		if aDate, bDate := knowledgeStepString(a, "planStartDate"), knowledgeStepString(b, "planStartDate"); aDate != bDate {
			if aDate == "" {
				return false
			}
			if bDate == "" {
				return true
			}
			return aDate < bDate
		}
		if aSort, bSort := knowledgeStepInt(a, "taskSortOrder"), knowledgeStepInt(b, "taskSortOrder"); aSort != bSort {
			return aSort < bSort
		}
		if aDue, bDue := knowledgeStepString(a, "dueDate"), knowledgeStepString(b, "dueDate"); aDue != bDue {
			if aDue == "" {
				return false
			}
			if bDue == "" {
				return true
			}
			return aDue < bDue
		}
	}
	if aRank, bRank := knowledgeFallbackEdgeRank(a.Edge.EdgeType), knowledgeFallbackEdgeRank(b.Edge.EdgeType); aRank != bRank {
		return aRank < bRank
	}
	if a.Edge.Weight != b.Edge.Weight {
		return a.Edge.Weight > b.Edge.Weight
	}
	if a.Node.Importance != b.Node.Importance {
		return a.Node.Importance > b.Node.Importance
	}
	return a.Node.ID < b.Node.ID
}

func knowledgeNextPathStepDTO(step knowledgeNextPathStep) gin.H {
	out := gin.H{
		"nodeId":               step.Node.ID,
		"name":                 step.Node.Name,
		"nodeType":             step.Node.NodeType,
		"reason":               buildKnowledgeReason(step.Edge.EdgeType, step.RelatedWeaknesses, step.RecommendedResources),
		"relatedWeaknesses":    step.RelatedWeaknesses,
		"recommendedResources": step.RecommendedResources,
	}
	if source := knowledgeStepString(step, "source"); source != "" {
		out["source"] = source
	}
	if planID := knowledgeStepUint(step, "planId"); planID > 0 {
		out["planId"] = planID
	}
	if taskID := knowledgeStepUint(step, "sourceId"); taskID > 0 && knowledgeStepString(step, "source") == "learning_task" {
		out["taskId"] = taskID
	} else if taskID := knowledgeStepUint(step, "taskId"); taskID > 0 {
		out["taskId"] = taskID
	}
	if planStartDate := knowledgeStepString(step, "planStartDate"); planStartDate != "" {
		out["planStartDate"] = planStartDate
	}
	out["taskSortOrder"] = knowledgeStepInt(step, "taskSortOrder")
	if status := knowledgeStepString(step, "taskStatus"); status != "" {
		out["status"] = status
	}
	return out
}

func knowledgeStepDone(step knowledgeNextPathStep) bool {
	status := knowledgeStepString(step, "taskStatus")
	return status == "completed" || status == "skipped"
}

func knowledgeStepFuture(step knowledgeNextPathStep) bool {
	start := knowledgeStepString(step, "planStartDate")
	return start != "" && start > time.Now().Format("2006-01-02")
}

func knowledgeFallbackEdgeRank(edgeType string) int {
	switch edgeType {
	case "next_step":
		return 0
	case "has_weakness":
		return 1
	case "recommended_resource":
		return 2
	case "supports_goal":
		return 3
	default:
		return 4
	}
}

func knowledgeStepString(step knowledgeNextPathStep, key string) string {
	value, _ := step.Metadata[key].(string)
	return value
}

func knowledgeStepInt(step knowledgeNextPathStep, key string) int {
	switch value := step.Metadata[key].(type) {
	case float64:
		return int(value)
	case int:
		return value
	case int64:
		return int(value)
	default:
		return 0
	}
}

func knowledgeStepUint(step knowledgeNextPathStep, key string) uint64 {
	switch value := step.Metadata[key].(type) {
	case float64:
		return uint64(value)
	case int:
		return uint64(value)
	case int64:
		return uint64(value)
	case uint64:
		return value
	default:
		return 0
	}
}

func hasKnowledgeEdgeType(edges []knowledgeEdgeDTO, edgeType string) bool {
	for _, edge := range edges {
		if edge.EdgeType == edgeType {
			return true
		}
	}
	return false
}

func isValidKnowledgeSlug(value string) bool {
	for _, ch := range value {
		if (ch >= 'a' && ch <= 'z') || (ch >= '0' && ch <= '9') || ch == '-' {
			continue
		}
		return false
	}
	return true
}
