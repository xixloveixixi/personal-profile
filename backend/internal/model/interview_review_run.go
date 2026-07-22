package model

import (
	"time"

	"gorm.io/datatypes"
	"gorm.io/gorm"
)

// InterviewReviewRun stores a redacted trace summary for one review operation.
type InterviewReviewRun struct {
	ID               uint64         `gorm:"column:id;primaryKey;autoIncrement"`
	OwnerID          uint64         `gorm:"column:owner_id;not null"`
	ReviewID         uint64         `gorm:"column:review_id;not null"`
	RunID            string         `gorm:"column:run_id;size:96;not null;uniqueIndex:uk_owner_run"`
	RunType          string         `gorm:"column:run_type;size:32;not null"`
	Status           string         `gorm:"column:status;size:32;not null;default:running"`
	PromptVersion    string         `gorm:"column:prompt_version;size:64;not null;default:''"`
	RetrievalSummary datatypes.JSON `gorm:"column:retrieval_summary;type:json"`
	ToolSummary      datatypes.JSON `gorm:"column:tool_summary;type:json"`
	TokensUsed       *uint          `gorm:"column:tokens_used"`
	DurationMs       *uint64        `gorm:"column:duration_ms"`
	ErrorType        *string        `gorm:"column:error_type;size:64"`
	ErrorMessage     *string        `gorm:"column:error_message;size:512"`
	StartedAt        time.Time      `gorm:"column:started_at;not null"`
	FinishedAt       *time.Time     `gorm:"column:finished_at"`
	CreatedAt        time.Time      `gorm:"column:created_at;not null"`
	UpdatedAt        time.Time      `gorm:"column:updated_at;not null"`
	DeletedAt        gorm.DeletedAt `gorm:"column:deleted_at;index:idx_deleted_at"`
}

func (InterviewReviewRun) TableName() string { return "interview_review_run" }
