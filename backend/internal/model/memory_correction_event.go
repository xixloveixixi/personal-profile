package model

import (
	"time"

	"gorm.io/datatypes"
)

// MemoryCorrectionEvent stores one immutable owner correction.
type MemoryCorrectionEvent struct {
	ID                       uint64         `gorm:"column:id;primaryKey;autoIncrement"`
	OwnerID                  uint64         `gorm:"column:owner_id;not null;uniqueIndex:uk_correction_owner_sequence,priority:1;uniqueIndex:uk_correction_owner_idempotency,priority:1;index:idx_correction_owner_target,priority:1;index:idx_correction_owner_type_sequence,priority:1;index:idx_correction_owner_review_event,priority:1"`
	OwnerSequence            uint64         `gorm:"column:owner_sequence;not null;uniqueIndex:uk_correction_owner_sequence,priority:2;index:idx_correction_owner_type_sequence,priority:3"`
	CorrectionType           string         `gorm:"column:correction_type;size:16;not null;index:idx_correction_owner_type_sequence,priority:2"`
	TargetType               string         `gorm:"column:target_type;size:32;not null;index:idx_correction_owner_target,priority:2"`
	TargetKey                string         `gorm:"column:target_key;size:128;not null;index:idx_correction_owner_target,priority:3"`
	TargetEventID            *uint64        `gorm:"column:target_event_id;index:idx_correction_owner_review_event,priority:2"`
	MergeTargetFingerprint   *string        `gorm:"column:merge_target_fingerprint;size:128"`
	ReversalOfCorrectionID   *uint64        `gorm:"column:reversal_of_correction_id"`
	Reason                   string         `gorm:"column:reason;size:500;not null"`
	Payload                  datatypes.JSON `gorm:"column:payload;type:json;not null"`
	IdempotencyKey           string         `gorm:"column:idempotency_key;size:128;not null;uniqueIndex:uk_correction_owner_idempotency,priority:2"`
	CreatedAt                time.Time      `gorm:"column:created_at;not null;index:idx_correction_owner_target,priority:4"`
}

func (MemoryCorrectionEvent) TableName() string { return "memory_correction_event" }
