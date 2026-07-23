package model

import "time"

// TransactionalOutbox stores reliable delivery work for derived memory indexes.
type TransactionalOutbox struct {
	ID                uint64     `gorm:"column:id;primaryKey;autoIncrement;index:idx_outbox_worker_status_retry,priority:3"`
	OwnerID           uint64     `gorm:"column:owner_id;not null;uniqueIndex:uk_outbox_owner_aggregate_operation,priority:1;index:idx_outbox_owner_status_updated,priority:1;index:idx_outbox_owner_event,priority:1"`
	AggregateType     string     `gorm:"column:aggregate_type;size:32;not null;uniqueIndex:uk_outbox_owner_aggregate_operation,priority:2"`
	AggregateID       uint64     `gorm:"column:aggregate_id;not null;uniqueIndex:uk_outbox_owner_aggregate_operation,priority:3"`
	EventID           *uint64    `gorm:"column:event_id;index:idx_outbox_owner_event,priority:2"`
	OperationType     string     `gorm:"column:operation_type;size:32;not null;uniqueIndex:uk_outbox_owner_aggregate_operation,priority:4"`
	Status            string     `gorm:"column:status;size:16;not null;default:pending;index:idx_outbox_worker_status_retry,priority:1;index:idx_outbox_owner_status_updated,priority:2;index:idx_outbox_lease_expiry,priority:1"`
	Attempts          uint16     `gorm:"column:attempts;not null;default:0"`
	LeaseToken        *string    `gorm:"column:lease_token;size:96"`
	LeaseExpiresAt    *time.Time `gorm:"column:lease_expires_at;index:idx_outbox_lease_expiry,priority:2"`
	NextRetryAt       *time.Time `gorm:"column:next_retry_at;index:idx_outbox_worker_status_retry,priority:2"`
	LastErrorType     *string    `gorm:"column:last_error_type;size:64"`
	LastErrorMessage  *string    `gorm:"column:last_error_message;size:512"`
	SentAt            *time.Time `gorm:"column:sent_at"`
	CreatedAt         time.Time  `gorm:"column:created_at;not null"`
	UpdatedAt         time.Time  `gorm:"column:updated_at;not null;index:idx_outbox_owner_status_updated,priority:3"`
}

func (TransactionalOutbox) TableName() string { return "transactional_outbox" }
