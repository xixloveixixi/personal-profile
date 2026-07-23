package model

import "time"

// MemoryTopicMasteryCurrent stores the current topic mastery projection.
type MemoryTopicMasteryCurrent struct {
	ID             uint64     `gorm:"column:id;primaryKey;autoIncrement;index:idx_topic_owner_last_seen,priority:3"`
	OwnerID        uint64     `gorm:"column:owner_id;not null;uniqueIndex:uk_topic_owner_topic,priority:1;index:idx_topic_owner_status_trend,priority:1;index:idx_topic_owner_last_seen,priority:1;index:idx_topic_last_event,priority:1"`
	TopicKey       string     `gorm:"column:topic_key;size:128;not null;uniqueIndex:uk_topic_owner_topic,priority:2"`
	TopicLabel     string     `gorm:"column:topic_label;size:128;not null"`
	MasteryScore   float64    `gorm:"column:mastery_score;type:decimal(5,2);not null;default:0.00"`
	Confidence     float64    `gorm:"column:confidence;type:decimal(4,3);not null;default:0.000"`
	Trend          string     `gorm:"column:trend;size:16;not null;default:unknown;index:idx_topic_owner_status_trend,priority:3"`
	Status         string     `gorm:"column:status;size:16;not null;default:active;index:idx_topic_owner_status_trend,priority:2"`
	TimesSeen      uint       `gorm:"column:times_seen;not null;default:0"`
	EvidenceCount  uint       `gorm:"column:evidence_count;not null;default:0"`
	FirstSeenAt    *time.Time `gorm:"column:first_seen_at"`
	LastSeenAt     *time.Time `gorm:"column:last_seen_at;index:idx_topic_owner_last_seen,priority:2"`
	LastEventID    *uint64    `gorm:"column:last_event_id;index:idx_topic_last_event,priority:2"`
	UpdatedAt      time.Time  `gorm:"column:updated_at;not null;index:idx_topic_owner_status_trend,priority:4"`
}

func (MemoryTopicMasteryCurrent) TableName() string { return "memory_topic_mastery_current" }
