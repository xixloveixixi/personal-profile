package model

import (
	"time"

	"gorm.io/datatypes"
)

// MemoryFindingCurrent stores the current canonical finding projection.
type MemoryFindingCurrent struct {
	ID                      uint64         `gorm:"column:id;primaryKey;autoIncrement;index:idx_finding_owner_last_seen,priority:3"`
	OwnerID                 uint64         `gorm:"column:owner_id;not null;uniqueIndex:uk_finding_owner_fingerprint,priority:1;index:idx_finding_owner_status_type,priority:1;index:idx_finding_owner_last_seen,priority:1;index:idx_finding_owner_merged_into,priority:1;index:idx_finding_owner_last_event,priority:1"`
	CanonicalFingerprint    string         `gorm:"column:canonical_fingerprint;size:128;not null;uniqueIndex:uk_finding_owner_fingerprint,priority:2"`
	SubjectType             string         `gorm:"column:subject_type;size:32;not null;index:idx_finding_owner_status_type,priority:3"`
	Title                   string         `gorm:"column:title;size:160;not null"`
	Observation             string         `gorm:"column:observation;size:1000;not null"`
	Aliases                 datatypes.JSON `gorm:"column:aliases;type:json"`
	Severity                string         `gorm:"column:severity;size:16;not null;default:none"`
	Status                  string         `gorm:"column:status;size:16;not null;default:active;index:idx_finding_owner_status_type,priority:2"`
	Confidence              float64        `gorm:"column:confidence;type:decimal(4,3);not null;default:0.000"`
	TimesSeen               uint           `gorm:"column:times_seen;not null;default:0"`
	EvidenceCount           uint           `gorm:"column:evidence_count;not null;default:0"`
	FirstSeenAt             *time.Time     `gorm:"column:first_seen_at"`
	LastSeenAt              *time.Time     `gorm:"column:last_seen_at;index:idx_finding_owner_last_seen,priority:2"`
	LastEventID             *uint64        `gorm:"column:last_event_id;index:idx_finding_owner_last_event,priority:2"`
	MergedIntoFingerprint   *string        `gorm:"column:merged_into_fingerprint;size:128;index:idx_finding_owner_merged_into,priority:2"`
	EvidenceSummary         datatypes.JSON `gorm:"column:evidence_summary;type:json"`
	UpdatedAt               time.Time      `gorm:"column:updated_at;not null;index:idx_finding_owner_status_type,priority:4"`
}

func (MemoryFindingCurrent) TableName() string { return "memory_finding_current" }
