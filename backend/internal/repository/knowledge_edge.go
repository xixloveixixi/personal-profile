package repository

import (
	"errors"

	"gorm.io/gorm"

	"github.com/jiangyixi/personal-profile/backend/internal/model"
)

// KnowledgeEdgeRepo knowledge_edge 表操作。
type KnowledgeEdgeRepo struct {
	db *gorm.DB
}

func NewKnowledgeEdgeRepo(db *gorm.DB) *KnowledgeEdgeRepo {
	return &KnowledgeEdgeRepo{db: db}
}

func (r *KnowledgeEdgeRepo) FindAllByOwnerID(ownerID uint64, edgeType string, sourceNodeID, targetNodeID uint64) ([]model.KnowledgeEdge, error) {
	query := r.db.Where("owner_id = ?", ownerID)
	if edgeType != "" {
		query = query.Where("edge_type = ?", edgeType)
	}
	if sourceNodeID > 0 {
		query = query.Where("source_node_id = ?", sourceNodeID)
	}
	if targetNodeID > 0 {
		query = query.Where("target_node_id = ?", targetNodeID)
	}

	var edges []model.KnowledgeEdge
	err := query.Order("weight DESC, id ASC").Find(&edges).Error
	if err != nil {
		return nil, err
	}
	return edges, nil
}

func (r *KnowledgeEdgeRepo) Create(edge *model.KnowledgeEdge) error {
	return r.db.Create(edge).Error
}

func (r *KnowledgeEdgeRepo) FindByID(id uint64) (*model.KnowledgeEdge, error) {
	var edge model.KnowledgeEdge
	err := r.db.First(&edge, id).Error
	if errors.Is(err, gorm.ErrRecordNotFound) {
		return nil, ErrNotFound
	}
	if err != nil {
		return nil, err
	}
	return &edge, nil
}

func (r *KnowledgeEdgeRepo) FindByIDAndOwnerID(id, ownerID uint64) (*model.KnowledgeEdge, error) {
	var edge model.KnowledgeEdge
	err := r.db.Where("id = ? AND owner_id = ?", id, ownerID).First(&edge).Error
	if errors.Is(err, gorm.ErrRecordNotFound) {
		return nil, ErrNotFound
	}
	if err != nil {
		return nil, err
	}
	return &edge, nil
}

func (r *KnowledgeEdgeRepo) FindByUnique(ownerID, sourceNodeID, targetNodeID uint64, edgeType string) (*model.KnowledgeEdge, error) {
	var edge model.KnowledgeEdge
	err := r.db.
		Where("owner_id = ? AND source_node_id = ? AND target_node_id = ? AND edge_type = ?", ownerID, sourceNodeID, targetNodeID, edgeType).
		First(&edge).Error
	if errors.Is(err, gorm.ErrRecordNotFound) {
		return nil, ErrNotFound
	}
	if err != nil {
		return nil, err
	}
	return &edge, nil
}

func (r *KnowledgeEdgeRepo) Update(edge *model.KnowledgeEdge) error {
	return r.db.Save(edge).Error
}

func (r *KnowledgeEdgeRepo) Delete(id uint64) error {
	return r.db.Delete(&model.KnowledgeEdge{}, id).Error
}

func (r *KnowledgeEdgeRepo) CountByOwnerID(ownerID uint64) (int64, error) {
	var count int64
	err := r.db.Model(&model.KnowledgeEdge{}).Where("owner_id = ?", ownerID).Count(&count).Error
	return count, err
}

func (r *KnowledgeEdgeRepo) SoftDeleteByNodeID(ownerID, nodeID uint64) error {
	return r.db.
		Where("owner_id = ? AND (source_node_id = ? OR target_node_id = ?)", ownerID, nodeID, nodeID).
		Delete(&model.KnowledgeEdge{}).Error
}
