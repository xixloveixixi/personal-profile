package model

import (
	"time"

	"gorm.io/datatypes"
	"gorm.io/gorm"
)

// InterviewReview 对应 interview_review 表。
type InterviewReview struct {
	ID                  uint64         `gorm:"column:id;primaryKey;autoIncrement"`
	OwnerID             uint64         `gorm:"column:owner_id;not null"`
	Title               string         `gorm:"column:title;size:128;not null"`
	Company             string         `gorm:"column:company;size:128;not null;default:''"`
	Position            string         `gorm:"column:position;size:128;not null;default:''"`
	InterviewRound      string         `gorm:"column:interview_round;size:64;not null;default:''"`
	InterviewDate       *time.Time     `gorm:"column:interview_date;type:date"`
	Status              string         `gorm:"column:status;size:32;not null;default:'draft'"`
	FailureStage        *string        `gorm:"column:failure_stage;size:32"`
	FailureMessage      *string        `gorm:"column:failure_message;size:512"`
	JDSummary           *string        `gorm:"column:jd_summary;type:text"`
	ResumeSummary       datatypes.JSON `gorm:"column:resume_summary;type:json"`
	ReportPayload       datatypes.JSON `gorm:"column:report_payload;type:json"`
	KnowledgeStatus     string         `gorm:"column:knowledge_status;size:32;not null;default:'not_used'"`
	KnowledgeSnapshotAt *time.Time     `gorm:"column:knowledge_snapshot_at"`
	AnalysisVersion     string         `gorm:"column:analysis_version;size:64;not null;default:''"`
	CreatedAt           time.Time      `gorm:"column:created_at;not null"`
	UpdatedAt           time.Time      `gorm:"column:updated_at;not null"`
	DeletedAt           gorm.DeletedAt `gorm:"column:deleted_at;index:idx_deleted_at"`
}

func (InterviewReview) TableName() string { return "interview_review" }
