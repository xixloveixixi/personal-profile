package model

import (
	"time"

	"gorm.io/datatypes"
)

// MemoryEvent stores one immutable cross-review memory event.
type MemoryEvent struct {
	ID                     uint64         `gorm:"column:id;primaryKey;autoIncrement;index:idx_memory_owner_created,priority:3"`
	OwnerID                uint64         `gorm:"column:owner_id;not null;uniqueIndex:uk_memory_owner_sequence,priority:1;uniqueIndex:uk_memory_owner_idempotency,priority:1;index:idx_memory_owner_review_sequence,priority:1;index:idx_memory_owner_hash,priority:1;index:idx_memory_owner_status_sequence,priority:1;index:idx_memory_owner_created,priority:1"`
	OwnerSequence          uint64         `gorm:"column:owner_sequence;not null;uniqueIndex:uk_memory_owner_sequence,priority:2;index:idx_memory_owner_review_sequence,priority:3;index:idx_memory_owner_status_sequence,priority:3"`
	ReviewID               uint64         `gorm:"column:review_id;not null;index:idx_memory_owner_review_sequence,priority:2"`
	RunID                  string         `gorm:"column:run_id;size:96;not null"`
	EventType              string         `gorm:"column:event_type;size:32;not null"`
	EventStatus            string         `gorm:"column:event_status;size:32;not null;default:effective;index:idx_memory_owner_status_sequence,priority:2"`
	MemorySchemaVersion    string         `gorm:"column:memory_schema_version;size:32;not null"`
	NormalizedInputHash    string         `gorm:"column:normalized_input_hash;size:64;not null;index:idx_memory_owner_hash,priority:2"`
	IdempotencyKey         string         `gorm:"column:idempotency_key;size:256;not null;uniqueIndex:uk_memory_owner_idempotency,priority:2"`
	CandidateCount         uint16         `gorm:"column:candidate_count;not null;default:0"`
	AcceptedCandidateCount uint16         `gorm:"column:accepted_candidate_count;not null;default:0"`
	RejectedCandidateCount uint16         `gorm:"column:rejected_candidate_count;not null;default:0"`
	Payload                datatypes.JSON `gorm:"column:payload;type:json;not null"`
	ValidationSummary      datatypes.JSON `gorm:"column:validation_summary;type:json"`
	CreatedAt              time.Time      `gorm:"column:created_at;not null;index:idx_memory_owner_created,priority:2"`
}

func (MemoryEvent) TableName() string { return "memory_event" }
