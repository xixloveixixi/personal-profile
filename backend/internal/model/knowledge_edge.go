package model

import (
	"time"

	"gorm.io/datatypes"
	"gorm.io/gorm"
)

// KnowledgeEdge 对应 knowledge_edge 表。
type KnowledgeEdge struct {
	ID           uint64         `gorm:"column:id;primaryKey;autoIncrement"`
	OwnerID      uint64         `gorm:"column:owner_id;not null"`
	SourceNodeID uint64         `gorm:"column:source_node_id;not null"`
	TargetNodeID uint64         `gorm:"column:target_node_id;not null"`
	EdgeType     string         `gorm:"column:edge_type;size:64;not null"`
	Weight       int            `gorm:"column:weight;not null;default:0"`
	Description  *string        `gorm:"column:description;type:text"`
	Metadata     datatypes.JSON `gorm:"column:metadata;type:json"`
	CreatedAt    time.Time      `gorm:"column:created_at;not null"`
	UpdatedAt    time.Time      `gorm:"column:updated_at;not null"`
	DeletedAt    gorm.DeletedAt `gorm:"column:deleted_at;index:idx_deleted_at"`
}

func (KnowledgeEdge) TableName() string { return "knowledge_edge" }
