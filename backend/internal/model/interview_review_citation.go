package model

import (
	"time"

	"gorm.io/gorm"
)

// InterviewReviewCitation 对应 interview_review_citation 表。
type InterviewReviewCitation struct {
	ID                 uint64         `gorm:"column:id;primaryKey;autoIncrement"`
	OwnerID            uint64         `gorm:"column:owner_id;not null"`
	ReviewID           uint64         `gorm:"column:review_id;not null"`
	QuestionID         *uint64        `gorm:"column:question_id"`
	ScopeKey           string         `gorm:"column:scope_key;size:128;not null"`
	SourceType         string         `gorm:"column:source_type;size:32;not null"`
	SourceKey          string         `gorm:"column:source_key;size:128;not null"`
	SourceTitle        string         `gorm:"column:source_title;size:255;not null;default:''"`
	SourceURL          *string        `gorm:"column:source_url;size:1024"`
	NotionPageID       *string        `gorm:"column:notion_page_id;size:64"`
	SourceLastEditedAt *time.Time     `gorm:"column:source_last_edited_at"`
	ContentHash        *string        `gorm:"column:content_hash;size:64"`
	RetrievedAt        time.Time      `gorm:"column:retrieved_at;not null"`
	CreatedAt          time.Time      `gorm:"column:created_at;not null"`
	UpdatedAt          time.Time      `gorm:"column:updated_at;not null"`
	DeletedAt          gorm.DeletedAt `gorm:"column:deleted_at;index:idx_deleted_at"`
}

func (InterviewReviewCitation) TableName() string { return "interview_review_citation" }
