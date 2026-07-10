package repository

import (
	"encoding/json"
	"errors"
	"fmt"
	"strings"

	"gorm.io/datatypes"
	"gorm.io/gorm"

	"github.com/jiangyixi/personal-profile/backend/internal/model"
)

// KnowledgeInitializeResult 初始化统计。
type KnowledgeInitializeResult struct {
	NodeCreated int
	NodeUpdated int
	NodeSkipped int
	EdgeCreated int
	EdgeUpdated int
	EdgeSkipped int
	Sources     []string
}

// KnowledgeBootstrapRepo 负责从业务真源初始化知识图谱。
type KnowledgeBootstrapRepo struct {
	db *gorm.DB
}

func NewKnowledgeBootstrapRepo(db *gorm.DB) *KnowledgeBootstrapRepo {
	return &KnowledgeBootstrapRepo{db: db}
}

func (r *KnowledgeBootstrapRepo) Initialize(ownerID uint64, sources []string, overwriteAuto bool) (*KnowledgeInitializeResult, error) {
	selected := normalizeKnowledgeSources(sources)
	result := &KnowledgeInitializeResult{Sources: selected}
	nodeRepo := NewKnowledgeNodeRepo(r.db)
	edgeRepo := NewKnowledgeEdgeRepo(r.db)

	if len(selected) == 0 {
		return result, nil
	}

	goalNodesByGoalID := map[uint64]*model.KnowledgeNode{}
	skillNodesBySkillID := map[uint64]*model.KnowledgeNode{}
	projectNodesByProjectID := map[uint64]*model.KnowledgeNode{}

	if containsKnowledgeSource(selected, "goals") {
		goals, err := NewLearningGoalRepo(r.db).FindAllByOwnerID(ownerID)
		if err != nil {
			return nil, err
		}
		for i := range goals {
			meta := map[string]any{
				"source":   "learning_goal",
				"sourceId": goals[i].ID,
			}
			if goals[i].Status != "" {
				meta["goalStatus"] = goals[i].Status
			}
			node := &model.KnowledgeNode{
				OwnerID:      ownerID,
				NodeType:     "goal",
				Name:         goals[i].Title,
				Slug:         fmt.Sprintf("goal-%d", goals[i].ID),
				Description:  goals[i].Description,
				Status:       "active",
				MasteryLevel: "unknown",
				Importance:   maxKnowledgeImportance(goals[i].Priority),
				Metadata:     model.JSONMapToDatatypesJSON(meta),
			}
			saved, action, err := upsertKnowledgeNode(nodeRepo, node, overwriteAuto)
			if err != nil {
				return nil, err
			}
			switch action {
			case "created":
				result.NodeCreated++
			case "updated":
				result.NodeUpdated++
			default:
				result.NodeSkipped++
			}
			goalNodesByGoalID[goals[i].ID] = saved
		}
	}

	if containsKnowledgeSource(selected, "skills") {
		skills, err := NewPublicSkillRepo(r.db).FindAllByOwnerID(ownerID)
		if err != nil {
			return nil, err
		}
		for i := range skills {
			meta := map[string]any{
				"source":   "public_skill",
				"sourceId": skills[i].ID,
				"category": skills[i].Category,
			}
			description := skills[i].Description
			descPtr := &description
			if strings.TrimSpace(description) == "" {
				descPtr = nil
			}
			node := &model.KnowledgeNode{
				OwnerID:      ownerID,
				NodeType:     "skill",
				Name:         skills[i].Name,
				Slug:         fmt.Sprintf("skill-%d", skills[i].ID),
				Description:  descPtr,
				Status:       "active",
				MasteryLevel: mapSkillProficiency(skills[i].ProficiencyLevel),
				Importance:   maxKnowledgeImportance(skills[i].SortOrder),
				Metadata:     model.JSONMapToDatatypesJSON(meta),
			}
			saved, action, err := upsertKnowledgeNode(nodeRepo, node, overwriteAuto)
			if err != nil {
				return nil, err
			}
			switch action {
			case "created":
				result.NodeCreated++
			case "updated":
				result.NodeUpdated++
			default:
				result.NodeSkipped++
			}
			skillNodesBySkillID[skills[i].ID] = saved
		}
	}

	if containsKnowledgeSource(selected, "projects") {
		projects, err := NewPortfolioProjectRepo(r.db).FindAllByOwnerID(ownerID)
		if err != nil {
			return nil, err
		}
		for i := range projects {
			description := projects[i].ShortDescription
			descPtr := &description
			if strings.TrimSpace(description) == "" {
				descPtr = nil
			}
			meta := map[string]any{
				"source":   "portfolio_project",
				"sourceId": projects[i].ID,
				"slug":     projects[i].Slug,
			}
			node := &model.KnowledgeNode{
				OwnerID:      ownerID,
				NodeType:     "project",
				Name:         projects[i].Title,
				Slug:         fmt.Sprintf("project-%d", projects[i].ID),
				Description:  descPtr,
				Status:       "active",
				MasteryLevel: "proficient",
				Importance:   maxKnowledgeImportance(projects[i].SortOrder),
				Metadata:     model.JSONMapToDatatypesJSON(meta),
			}
			saved, action, err := upsertKnowledgeNode(nodeRepo, node, overwriteAuto)
			if err != nil {
				return nil, err
			}
			switch action {
			case "created":
				result.NodeCreated++
			case "updated":
				result.NodeUpdated++
			default:
				result.NodeSkipped++
			}
			projectNodesByProjectID[projects[i].ID] = saved
		}
	}

	if containsKnowledgeSource(selected, "plans") {
		plans, err := NewLearningPlanRepo(r.db).FindAllByOwnerID(ownerID)
		if err != nil {
			return nil, err
		}
		taskRepo := NewLearningTaskRepo(r.db)
		for i := range plans {
			if plans[i].GoalID == nil {
				continue
			}
			goalNode := goalNodesByGoalID[*plans[i].GoalID]
			if goalNode == nil {
				continue
			}

			tasks, err := taskRepo.FindByPlanID(plans[i].ID)
			if err != nil {
				return nil, err
			}
			for j := range tasks {
				taskName := strings.TrimSpace(tasks[j].Title)
				if taskName == "" {
					continue
				}
				taskType := inferKnowledgeNodeTypeFromTask(tasks[j].TaskType)
				desc := tasks[j].Description
				node := &model.KnowledgeNode{
					OwnerID:      ownerID,
					NodeType:     taskType,
					Name:         taskName,
					Slug:         fmt.Sprintf("plan-task-%d", tasks[j].ID),
					Description:  desc,
					Status:       "active",
					MasteryLevel: inferMasteryLevelFromTaskStatus(tasks[j].Status),
					Importance:   maxKnowledgeImportance(tasks[j].Priority),
					Metadata: model.JSONMapToDatatypesJSON(map[string]any{
						"source":   "learning_task",
						"sourceId": tasks[j].ID,
						"planId":   tasks[j].PlanID,
						"taskType": tasks[j].TaskType,
					}),
				}
				saved, action, err := upsertKnowledgeNode(nodeRepo, node, overwriteAuto)
				if err != nil {
					return nil, err
				}
				switch action {
				case "created":
					result.NodeCreated++
				case "updated":
					result.NodeUpdated++
				default:
					result.NodeSkipped++
				}
				if saved != nil {
					edge, edgeAction, err := upsertKnowledgeEdge(edgeRepo, &model.KnowledgeEdge{
						OwnerID:      ownerID,
						SourceNodeID: saved.ID,
						TargetNodeID: goalNode.ID,
						EdgeType:     "supports_goal",
						Weight:       maxKnowledgeImportance(tasks[j].Priority),
						Metadata: model.JSONMapToDatatypesJSON(map[string]any{
							"source":   "learning_task",
							"sourceId": tasks[j].ID,
						}),
					}, overwriteAuto)
					_ = edge
					if err != nil {
						return nil, err
					}
					switch edgeAction {
					case "created":
						result.EdgeCreated++
					case "updated":
						result.EdgeUpdated++
					default:
						result.EdgeSkipped++
					}
				}
			}
		}
	}

	_ = skillNodesBySkillID
	_ = projectNodesByProjectID

	return result, nil
}

func upsertKnowledgeNode(repo *KnowledgeNodeRepo, node *model.KnowledgeNode, overwriteAuto bool) (*model.KnowledgeNode, string, error) {
	existing, err := repo.FindByOwnerIDAndSlug(node.OwnerID, node.Slug)
	if errors.Is(err, ErrNotFound) {
		if err := repo.Create(node); err != nil {
			return nil, "", err
		}
		return node, "created", nil
	}
	if err != nil {
		return nil, "", err
	}
	if !overwriteAuto {
		return existing, "skipped", nil
	}

	existing.NodeType = node.NodeType
	existing.Name = node.Name
	existing.Description = node.Description
	existing.Status = node.Status
	existing.MasteryLevel = node.MasteryLevel
	existing.Importance = node.Importance
	existing.Metadata = mergeKnowledgeMetadata(existing.Metadata, node.Metadata)
	if err := repo.Update(existing); err != nil {
		return nil, "", err
	}
	return existing, "updated", nil
}

func upsertKnowledgeEdge(repo *KnowledgeEdgeRepo, edge *model.KnowledgeEdge, overwriteAuto bool) (*model.KnowledgeEdge, string, error) {
	existing, err := repo.FindByUnique(edge.OwnerID, edge.SourceNodeID, edge.TargetNodeID, edge.EdgeType)
	if errors.Is(err, ErrNotFound) {
		if err := repo.Create(edge); err != nil {
			return nil, "", err
		}
		return edge, "created", nil
	}
	if err != nil {
		return nil, "", err
	}
	if !overwriteAuto {
		return existing, "skipped", nil
	}

	existing.Weight = edge.Weight
	existing.Description = edge.Description
	existing.Metadata = mergeKnowledgeMetadata(existing.Metadata, edge.Metadata)
	if err := repo.Update(existing); err != nil {
		return nil, "", err
	}
	return existing, "updated", nil
}

func normalizeKnowledgeSources(sources []string) []string {
	if len(sources) == 0 {
		return []string{"goals", "plans", "skills", "projects"}
	}
	seen := map[string]bool{}
	out := make([]string, 0, len(sources))
	for _, source := range sources {
		trimmed := strings.TrimSpace(strings.ToLower(source))
		switch trimmed {
		case "goals", "plans", "skills", "projects":
			if !seen[trimmed] {
				out = append(out, trimmed)
				seen[trimmed] = true
			}
		}
	}
	return out
}

func containsKnowledgeSource(sources []string, target string) bool {
	for _, source := range sources {
		if source == target {
			return true
		}
	}
	return false
}

func mergeKnowledgeMetadata(existing, incoming datatypes.JSON) datatypes.JSON {
	var base map[string]any
	_ = jsonUnmarshalMap(existing, &base)
	if base == nil {
		base = map[string]any{}
	}

	var extra map[string]any
	_ = jsonUnmarshalMap(incoming, &extra)
	for key, value := range extra {
		base[key] = value
	}
	return model.JSONMapToDatatypesJSON(base)
}

func jsonUnmarshalMap(data datatypes.JSON, out *map[string]any) error {
	if len(data) == 0 {
		return nil
	}
	return json.Unmarshal(data, out)
}

func mapSkillProficiency(value string) string {
	switch strings.TrimSpace(value) {
	case "熟练":
		return "proficient"
	case "掌握":
		return "familiar"
	case "了解":
		return "learning"
	default:
		return "unknown"
	}
}

func inferKnowledgeNodeTypeFromTask(taskType string) string {
	switch strings.TrimSpace(taskType) {
	case "resource":
		return "resource"
	default:
		return "concept"
	}
}

func inferMasteryLevelFromTaskStatus(status string) string {
	switch strings.TrimSpace(status) {
	case "completed":
		return "familiar"
	case "in_progress":
		return "learning"
	default:
		return "unknown"
	}
}

func maxKnowledgeImportance(value int) int {
	if value < 0 {
		return 0
	}
	if value > 100 {
		return 100
	}
	if value == 0 {
		return 50
	}
	return value
}
