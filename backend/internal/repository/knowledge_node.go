package repository

import (
	"encoding/json"
	"errors"
	"strings"

	"gorm.io/gorm"

	"github.com/jiangyixi/personal-profile/backend/internal/model"
)

// KnowledgeNodeRepo knowledge_node 表操作。
type KnowledgeNodeRepo struct {
	db *gorm.DB
}

func NewKnowledgeNodeRepo(db *gorm.DB) *KnowledgeNodeRepo {
	return &KnowledgeNodeRepo{db: db}
}

func (r *KnowledgeNodeRepo) FindAllByOwnerID(ownerID uint64, nodeType, status, keyword string) ([]model.KnowledgeNode, error) {
	query := r.db.Where("owner_id = ?", ownerID)
	if nodeType != "" {
		query = query.Where("node_type = ?", nodeType)
	}
	if status != "" {
		query = query.Where("status = ?", status)
	}
	if trimmed := strings.TrimSpace(keyword); trimmed != "" {
		query = query.Where("name LIKE ?", "%"+trimmed+"%")
	}

	var nodes []model.KnowledgeNode
	err := query.Order("importance DESC, id ASC").Find(&nodes).Error
	if err != nil {
		return nil, err
	}
	return nodes, nil
}

func (r *KnowledgeNodeRepo) Create(node *model.KnowledgeNode) error {
	return r.db.Create(node).Error
}

func (r *KnowledgeNodeRepo) FindByID(id uint64) (*model.KnowledgeNode, error) {
	var node model.KnowledgeNode
	err := r.db.First(&node, id).Error
	if errors.Is(err, gorm.ErrRecordNotFound) {
		return nil, ErrNotFound
	}
	if err != nil {
		return nil, err
	}
	return &node, nil
}

func (r *KnowledgeNodeRepo) FindByIDAndOwnerID(id, ownerID uint64) (*model.KnowledgeNode, error) {
	var node model.KnowledgeNode
	err := r.db.Where("id = ? AND owner_id = ?", id, ownerID).First(&node).Error
	if errors.Is(err, gorm.ErrRecordNotFound) {
		return nil, ErrNotFound
	}
	if err != nil {
		return nil, err
	}
	return &node, nil
}

func (r *KnowledgeNodeRepo) FindByOwnerIDAndSlug(ownerID uint64, slug string) (*model.KnowledgeNode, error) {
	var node model.KnowledgeNode
	err := r.db.Where("owner_id = ? AND slug = ?", ownerID, slug).First(&node).Error
	if errors.Is(err, gorm.ErrRecordNotFound) {
		return nil, ErrNotFound
	}
	if err != nil {
		return nil, err
	}
	return &node, nil
}

func (r *KnowledgeNodeRepo) FindBySource(ownerID uint64, nodeType, source string, sourceID uint64) (*model.KnowledgeNode, error) {
	var nodes []model.KnowledgeNode
	err := r.db.Where("owner_id = ? AND node_type = ?", ownerID, nodeType).Find(&nodes).Error
	if err != nil {
		return nil, err
	}

	for i := range nodes {
		if len(nodes[i].Metadata) == 0 {
			continue
		}
		var metadata map[string]any
		if err := json.Unmarshal(nodes[i].Metadata, &metadata); err != nil {
			continue
		}
		if metadata["source"] != source {
			continue
		}
		if value, ok := metadata["sourceId"].(float64); ok && uint64(value) == sourceID {
			return &nodes[i], nil
		}
	}

	return nil, ErrNotFound
}

func (r *KnowledgeNodeRepo) Update(node *model.KnowledgeNode) error {
	return r.db.Save(node).Error
}

func (r *KnowledgeNodeRepo) Delete(id uint64) error {
	return r.db.Delete(&model.KnowledgeNode{}, id).Error
}

func (r *KnowledgeNodeRepo) CountByOwnerIDAndType(ownerID uint64, nodeType string) (int64, error) {
	query := r.db.Model(&model.KnowledgeNode{}).Where("owner_id = ?", ownerID)
	if nodeType != "" {
		query = query.Where("node_type = ?", nodeType)
	}
	var count int64
	err := query.Count(&count).Error
	return count, err
}

func (r *KnowledgeNodeRepo) CountCoveredGoalNodes(ownerID uint64) (int64, error) {
	var count int64
	err := r.db.
		Model(&model.KnowledgeNode{}).
		Joins("JOIN knowledge_edge ON knowledge_edge.target_node_id = knowledge_node.id AND knowledge_edge.owner_id = knowledge_node.owner_id AND knowledge_edge.deleted_at IS NULL").
		Where("knowledge_node.owner_id = ? AND knowledge_node.node_type = ?", ownerID, "goal").
		Group("knowledge_node.id").
		Count(&count).Error
	return count, err
}
