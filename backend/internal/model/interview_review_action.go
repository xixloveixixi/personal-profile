package model

import (
	"time"

	"gorm.io/datatypes"
	"gorm.io/gorm"
)

// InterviewReviewAction stores a user-confirmable training action from one review.
type InterviewReviewAction struct {
	ID                 uint64         `gorm:"column:id;primaryKey;autoIncrement"`
	OwnerID            uint64         `gorm:"column:owner_id;not null"`
	ReviewID           uint64         `gorm:"column:review_id;not null"`
	FindingFingerprint string         `gorm:"column:finding_fingerprint;size:128;not null;default:''"`
	ActionType         string         `gorm:"column:action_type;size:32;not null"`
	Status             string         `gorm:"column:status;size:32;not null;default:'pending'"`
	GoalID             *uint64        `gorm:"column:goal_id"`
	Title              string         `gorm:"column:title;size:128;not null"`
	Description        *string        `gorm:"column:description;type:text"`
	Reason             *string        `gorm:"column:reason;type:text"`
	Payload            datatypes.JSON `gorm:"column:payload;type:json;not null"`
	Evidence           datatypes.JSON `gorm:"column:evidence;type:json"`
	DedupeKey          string         `gorm:"column:dedupe_key;size:128;not null;uniqueIndex:uk_owner_dedupe"`
	ResolvedAt         *time.Time     `gorm:"column:resolved_at"`
	CreatedAt          time.Time      `gorm:"column:created_at;not null"`
	UpdatedAt          time.Time      `gorm:"column:updated_at;not null"`
	DeletedAt          gorm.DeletedAt `gorm:"column:deleted_at;index:idx_deleted_at"`
}

func (InterviewReviewAction) TableName() string { return "interview_review_action" }
