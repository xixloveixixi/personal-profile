package model

import (
	"time"

	"gorm.io/datatypes"
	"gorm.io/gorm"
)

// InterviewReviewQuestion 对应 interview_review_question 表。
type InterviewReviewQuestion struct {
	ID                         uint64         `gorm:"column:id;primaryKey;autoIncrement"`
	OwnerID                    uint64         `gorm:"column:owner_id;not null"`
	ReviewID                   uint64         `gorm:"column:review_id;not null"`
	SortOrder                  int            `gorm:"column:sort_order;not null;default:0"`
	Question                   string         `gorm:"column:question;type:text;not null"`
	Answer                     string         `gorm:"column:answer;type:longtext;not null"`
	QuestionType               string         `gorm:"column:question_type;type:varchar(32);not null;default:general_technical"`
	QuestionTypeSource         string         `gorm:"column:question_type_source;type:varchar(16);not null;default:model"`
	AnalysisPayload            datatypes.JSON `gorm:"column:analysis_payload;type:json"`
	ReferenceAnswer            *string        `gorm:"column:reference_answer;type:longtext"`
	ReferenceAnswerGeneratedAt *time.Time     `gorm:"column:reference_answer_generated_at"`
	CreatedAt                  time.Time      `gorm:"column:created_at;not null"`
	UpdatedAt                  time.Time      `gorm:"column:updated_at;not null"`
	DeletedAt                  gorm.DeletedAt `gorm:"column:deleted_at;index:idx_deleted_at"`
}

func (InterviewReviewQuestion) TableName() string { return "interview_review_question" }
