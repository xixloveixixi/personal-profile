package model

import (
	"encoding/json"
	"time"

	"gorm.io/datatypes"
	"gorm.io/gorm"
)

// KnowledgeNode 对应 knowledge_node 表。
type KnowledgeNode struct {
	ID           uint64         `gorm:"column:id;primaryKey;autoIncrement"`
	OwnerID      uint64         `gorm:"column:owner_id;not null"`
	NodeType     string         `gorm:"column:node_type;size:32;not null"`
	Name         string         `gorm:"column:name;size:128;not null"`
	Slug         string         `gorm:"column:slug;size:160;not null"`
	Description  *string        `gorm:"column:description;type:text"`
	Status       string         `gorm:"column:status;size:32;not null;default:'active'"`
	MasteryLevel string         `gorm:"column:mastery_level;size:32;not null;default:'unknown'"`
	Importance   int            `gorm:"column:importance;not null;default:0"`
	Metadata     datatypes.JSON `gorm:"column:metadata;type:json"`
	CreatedAt    time.Time      `gorm:"column:created_at;not null"`
	UpdatedAt    time.Time      `gorm:"column:updated_at;not null"`
	DeletedAt    gorm.DeletedAt `gorm:"column:deleted_at;index:idx_deleted_at"`
}

func (KnowledgeNode) TableName() string { return "knowledge_node" }

// JSONMapToDatatypesJSON 将 map 序列化为 GORM JSON 类型。
func JSONMapToDatatypesJSON(value map[string]any) datatypes.JSON {
	if len(value) == 0 {
		return datatypes.JSON(`{}`)
	}
	bs, _ := json.Marshal(value)
	return datatypes.JSON(bs)
}
