package model

import (
	"time"

	"gorm.io/datatypes"
	"gorm.io/gorm"
)

// KnowledgeSuggestion 对应 knowledge_suggestion 表。
type KnowledgeSuggestion struct {
	ID                      uint64         `gorm:"column:id;primaryKey;autoIncrement"`
	OwnerID                 uint64         `gorm:"column:owner_id;not null"`
	SuggestionType          string         `gorm:"column:suggestion_type;size:64;not null"`
	Status                  string         `gorm:"column:status;size:32;not null;default:'pending'"`
	GoalID                  *uint64        `gorm:"column:goal_id"`
	SourceConversationID    *uint64        `gorm:"column:source_conversation_id"`
	SourceMessageID         *uint64        `gorm:"column:source_message_id"`
	SourceInterviewReviewID *uint64        `gorm:"column:source_interview_review_id"`
	Title                   string         `gorm:"column:title;size:128;not null"`
	Description             *string        `gorm:"column:description;type:text"`
	Payload                 datatypes.JSON `gorm:"column:payload;type:json;not null"`
	Reason                  *string        `gorm:"column:reason;type:text"`
	DedupeKey               string         `gorm:"column:dedupe_key;size:191;not null"`
	CreatedAt               time.Time      `gorm:"column:created_at;not null"`
	UpdatedAt               time.Time      `gorm:"column:updated_at;not null"`
	ResolvedAt              *time.Time     `gorm:"column:resolved_at"`
	DeletedAt               gorm.DeletedAt `gorm:"column:deleted_at;index:idx_deleted_at"`
}

func (KnowledgeSuggestion) TableName() string { return "knowledge_suggestion" }
