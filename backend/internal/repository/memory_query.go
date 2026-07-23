package repository

import (
	"bytes"
	"encoding/json"
	"errors"
	"strconv"
	"strings"
	"time"

	"gorm.io/gorm"
	"gorm.io/gorm/clause"

	"github.com/jiangyixi/personal-profile/backend/internal/memory"
	"github.com/jiangyixi/personal-profile/backend/internal/model"
)

var (
	ErrMemoryIdempotencyConflict = errors.New("memory correction idempotency conflict")
	ErrMemoryCorrectionTarget    = errors.New("memory correction target not found")
	ErrMemoryCorrectionConflict  = errors.New("memory correction target state conflict")
)

type MemoryProfileFilters struct {
	TopicKey        string
	FindingStatus   string
	SubjectType     string
	Page            int
	PageSize        int
	IncludeTopics   bool
	IncludeFindings bool
}

type MemoryProfileResult struct {
	Topics            []model.MemoryTopicMasteryCurrent
	Findings          []model.MemoryFindingCurrent
	Page              int
	PageSize          int
	TotalTopics       int64
	TotalFindings     int64
	ProjectionVersion uint64
	ReplayedAt        time.Time
}

type MemoryEventFilters struct {
	ReviewID  *uint64
	EventType string
	Effective string
	Page      int
	PageSize  int
}

type MemoryEventView struct {
	EventID                uint64
	OwnerSequence          uint64
	ReviewID               uint64
	EventType              string
	EventStatus            string
	NormalizedInputHash    string
	MemorySchemaVersion    string
	CandidateCount         uint16
	AcceptedCandidateCount uint16
	RejectedCandidateCount uint16
	ValidationSummary      json.RawMessage
	CreatedAt              time.Time
}

type MemoryEventPage struct {
	Items    []MemoryEventView
	Page     int
	PageSize int
	Total    int64
}

type MemoryCorrectionFilters struct {
	ReviewID       *uint64
	CorrectionType string
	TargetType     string
	Page           int
	PageSize       int
}

type MemoryCorrectionView struct {
	CorrectionEventID      uint64
	OwnerSequence          uint64
	CorrectionType         string
	TargetType             string
	TargetKey              string
	MergeTargetFingerprint *string
	ReversalOfCorrectionID *uint64
	Reason                 string
	CreatedAt              time.Time
}

type MemoryCorrectionPage struct {
	Items    []MemoryCorrectionView
	Page     int
	PageSize int
	Total    int64
}

type MemoryOutboxFilters struct {
	EventID  *uint64
	Status   string
	Page     int
	PageSize int
}

type MemoryOutboxView struct {
	OutboxID         uint64
	EventID          *uint64
	OperationType    string
	Status           string
	Attempts         uint16
	NextRetryAt      *time.Time
	LeaseExpiresAt   *time.Time
	LastErrorType    *string
	LastErrorMessage *string
	CreatedAt        time.Time
	UpdatedAt        time.Time
}

type MemoryOutboxPage struct {
	Items    []MemoryOutboxView
	Page     int
	PageSize int
	Total    int64
}

// ListReadyMemoryOutboxOwners returns owner scopes that have work available
// for a worker, including leases that another worker stopped holding.
func (r *MemoryPersistenceRepo) ListReadyMemoryOutboxOwners(now time.Time) ([]uint64, error) {
	now = now.UTC()
	var owners []uint64
	err := r.db.Model(&model.TransactionalOutbox{}).
		Where("owner_id > 0 AND ((status IN ? AND (next_retry_at IS NULL OR next_retry_at <= ?)) OR (status = ? AND lease_expires_at < ?))", []string{"pending", "retry"}, now, "leased", now).
		Distinct("owner_id").Order("owner_id ASC").Pluck("owner_id", &owners).Error
	return owners, err
}

// GetMemoryEvent loads an immutable event inside the requested owner scope.
// The owner predicate is part of the query so a queue item can never cross
// tenant boundaries through an event ID alone.
func (r *MemoryPersistenceRepo) GetMemoryEvent(ownerID, eventID uint64) (model.MemoryEvent, error) {
	if ownerID == 0 || eventID == 0 {
		return model.MemoryEvent{}, ErrMemoryInvalidInput
	}
	var row model.MemoryEvent
	if err := r.db.Where("owner_id = ? AND id = ?", ownerID, eventID).First(&row).Error; err != nil {
		if errors.Is(err, gorm.ErrRecordNotFound) {
			return model.MemoryEvent{}, ErrNotFound
		}
		return model.MemoryEvent{}, err
	}
	return row, nil
}

// ListMemoryHistory returns the owner-scoped domain history used by derived
// index rebuilds. The memory engine remains the only replay implementation.
func (r *MemoryPersistenceRepo) ListMemoryHistory(ownerID uint64) ([]memory.MemoryEvent, []memory.CorrectionEvent, error) {
	if ownerID == 0 {
		return nil, nil, ErrMemoryInvalidInput
	}
	return loadMemoryHistory(r.db, ownerID)
}

// GetMemoryCorrection loads one immutable correction with an owner predicate.
func (r *MemoryPersistenceRepo) GetMemoryCorrection(ownerID, correctionID uint64) (memory.CorrectionEvent, error) {
	if ownerID == 0 || correctionID == 0 {
		return memory.CorrectionEvent{}, ErrMemoryInvalidInput
	}
	var row model.MemoryCorrectionEvent
	if err := r.db.Where("owner_id = ? AND id = ?", ownerID, correctionID).First(&row).Error; err != nil {
		if errors.Is(err, gorm.ErrRecordNotFound) {
			return memory.CorrectionEvent{}, ErrNotFound
		}
		return memory.CorrectionEvent{}, err
	}
	return memoryCorrectionDomain(row), nil
}

type MemoryCorrectionCommand struct {
	CorrectionType         string
	TargetType             string
	TargetKey              string
	MergeTargetFingerprint *string
	ReversalOfCorrectionID *uint64
	Reason                 string
}

type MemoryCorrectionResult struct {
	CorrectionEventID uint64
	OwnerSequence     uint64
	CorrectionType    string
	ProjectionVersion uint64
	Replayed          bool
}

func (r *MemoryPersistenceRepo) GetMemoryProfile(ownerID uint64, filters MemoryProfileFilters) (MemoryProfileResult, error) {
	if ownerID == 0 {
		return MemoryProfileResult{}, ErrMemoryInvalidInput
	}
	result := MemoryProfileResult{Page: filters.Page, PageSize: filters.PageSize, ReplayedAt: time.Now().UTC()}
	if filters.IncludeTopics {
		query := r.db.Model(&model.MemoryTopicMasteryCurrent{}).Where("owner_id = ?", ownerID)
		if filters.TopicKey != "" {
			query = query.Where("topic_key = ?", filters.TopicKey)
		}
		if err := query.Count(&result.TotalTopics).Error; err != nil {
			return MemoryProfileResult{}, err
		}
		if err := query.Order("last_seen_at DESC, id ASC").Offset((filters.Page - 1) * filters.PageSize).Limit(filters.PageSize).Find(&result.Topics).Error; err != nil {
			return MemoryProfileResult{}, err
		}
	}
	if filters.IncludeFindings {
		query := r.db.Model(&model.MemoryFindingCurrent{}).Where("owner_id = ?", ownerID)
		if filters.FindingStatus != "" {
			query = query.Where("status = ?", filters.FindingStatus)
		}
		if filters.SubjectType != "" {
			query = query.Where("subject_type = ?", filters.SubjectType)
		}
		if err := query.Count(&result.TotalFindings).Error; err != nil {
			return MemoryProfileResult{}, err
		}
		if err := query.Order("last_seen_at DESC, id ASC").Offset((filters.Page - 1) * filters.PageSize).Limit(filters.PageSize).Find(&result.Findings).Error; err != nil {
			return MemoryProfileResult{}, err
		}
	}
	version, err := ownerMemorySequence(r.db, ownerID)
	if err != nil {
		return MemoryProfileResult{}, err
	}
	result.ProjectionVersion = version
	return result, nil
}

func (r *MemoryPersistenceRepo) ListMemoryEvents(ownerID uint64, filters MemoryEventFilters) (MemoryEventPage, error) {
	var rows []model.MemoryEvent
	query := r.db.Where("owner_id = ?", ownerID)
	if filters.ReviewID != nil {
		query = query.Where("review_id = ?", *filters.ReviewID)
	}
	if filters.EventType != "" {
		query = query.Where("event_type = ?", filters.EventType)
	}
	var total int64
	if err := query.Model(&model.MemoryEvent{}).Count(&total).Error; err != nil {
		return MemoryEventPage{}, err
	}
	if err := query.Order("owner_sequence DESC, id DESC").Offset((filters.Page - 1) * filters.PageSize).Limit(filters.PageSize).Find(&rows).Error; err != nil {
		return MemoryEventPage{}, err
	}
	replay, err := r.replay(ownerID)
	if err != nil {
		return MemoryEventPage{}, err
	}
	items := make([]MemoryEventView, 0, len(rows))
	for _, row := range rows {
		status := replay.EventStatus[row.ID]
		if status == "" {
			status = "effective"
		}
		if filters.Effective != "" && filters.Effective != "all" && filters.Effective != status {
			continue
		}
		items = append(items, MemoryEventView{EventID: row.ID, OwnerSequence: row.OwnerSequence, ReviewID: row.ReviewID, EventType: row.EventType, EventStatus: status, NormalizedInputHash: row.NormalizedInputHash, MemorySchemaVersion: row.MemorySchemaVersion, CandidateCount: row.CandidateCount, AcceptedCandidateCount: row.AcceptedCandidateCount, RejectedCandidateCount: row.RejectedCandidateCount, ValidationSummary: append([]byte(nil), row.ValidationSummary...), CreatedAt: row.CreatedAt.UTC()})
	}
	return MemoryEventPage{Items: items, Page: filters.Page, PageSize: filters.PageSize, Total: total}, nil
}

func (r *MemoryPersistenceRepo) ListMemoryCorrections(ownerID uint64, filters MemoryCorrectionFilters) (MemoryCorrectionPage, error) {
	query := r.db.Where("owner_id = ?", ownerID)
	if filters.ReviewID != nil {
		query = query.Where("target_event_id IN (?)", r.db.Model(&model.MemoryEvent{}).Select("id").Where("owner_id = ? AND review_id = ?", ownerID, *filters.ReviewID))
	}
	if filters.CorrectionType != "" {
		query = query.Where("correction_type = ?", filters.CorrectionType)
	}
	if filters.TargetType != "" {
		query = query.Where("target_type = ?", filters.TargetType)
	}
	var total int64
	if err := query.Model(&model.MemoryCorrectionEvent{}).Count(&total).Error; err != nil {
		return MemoryCorrectionPage{}, err
	}
	var rows []model.MemoryCorrectionEvent
	if err := query.Order("owner_sequence DESC, id DESC").Offset((filters.Page - 1) * filters.PageSize).Limit(filters.PageSize).Find(&rows).Error; err != nil {
		return MemoryCorrectionPage{}, err
	}
	items := make([]MemoryCorrectionView, 0, len(rows))
	for _, row := range rows {
		items = append(items, MemoryCorrectionView{CorrectionEventID: row.ID, OwnerSequence: row.OwnerSequence, CorrectionType: row.CorrectionType, TargetType: row.TargetType, TargetKey: row.TargetKey, MergeTargetFingerprint: row.MergeTargetFingerprint, ReversalOfCorrectionID: row.ReversalOfCorrectionID, Reason: row.Reason, CreatedAt: row.CreatedAt.UTC()})
	}
	return MemoryCorrectionPage{Items: items, Page: filters.Page, PageSize: filters.PageSize, Total: total}, nil
}

func (r *MemoryPersistenceRepo) ListMemoryOutbox(ownerID uint64, filters MemoryOutboxFilters) (MemoryOutboxPage, error) {
	query := r.db.Where("owner_id = ?", ownerID)
	if filters.EventID != nil {
		query = query.Where("event_id = ?", *filters.EventID)
	}
	if filters.Status != "" {
		query = query.Where("status = ?", filters.Status)
	}
	var total int64
	if err := query.Model(&model.TransactionalOutbox{}).Count(&total).Error; err != nil {
		return MemoryOutboxPage{}, err
	}
	var rows []model.TransactionalOutbox
	if err := query.Order("id DESC").Offset((filters.Page - 1) * filters.PageSize).Limit(filters.PageSize).Find(&rows).Error; err != nil {
		return MemoryOutboxPage{}, err
	}
	items := make([]MemoryOutboxView, 0, len(rows))
	for _, row := range rows {
		items = append(items, MemoryOutboxView{OutboxID: row.ID, EventID: row.EventID, OperationType: row.OperationType, Status: row.Status, Attempts: row.Attempts, NextRetryAt: row.NextRetryAt, LeaseExpiresAt: row.LeaseExpiresAt, LastErrorType: row.LastErrorType, LastErrorMessage: row.LastErrorMessage, CreatedAt: row.CreatedAt.UTC(), UpdatedAt: row.UpdatedAt.UTC()})
	}
	return MemoryOutboxPage{Items: items, Page: filters.Page, PageSize: filters.PageSize, Total: total}, nil
}

// LeaseNextMemoryOutbox claims one ready item. The lease makes retries safe
// when multiple workers poll the same MySQL queue.
func (r *MemoryPersistenceRepo) LeaseNextMemoryOutbox(ownerID uint64, now time.Time, leaseToken string, leaseDuration time.Duration) (*model.TransactionalOutbox, error) {
	if ownerID == 0 || !validMemoryIdempotencyKey(leaseToken) || leaseDuration <= 0 {
		return nil, ErrMemoryInvalidInput
	}
	var result *model.TransactionalOutbox
	err := r.db.Transaction(func(tx *gorm.DB) error {
		var row model.TransactionalOutbox
		query := tx.Where("owner_id = ? AND ((status IN ? AND (next_retry_at IS NULL OR next_retry_at <= ?)) OR (status = ? AND lease_expires_at < ?))", ownerID, []string{"pending", "retry"}, now.UTC(), "leased", now.UTC()).Order("id ASC").Limit(1)
		if err := query.Clauses(clause.Locking{Strength: "UPDATE", Options: "SKIP LOCKED"}).First(&row).Error; err != nil {
			if errors.Is(err, gorm.ErrRecordNotFound) {
				return ErrNotFound
			}
			return err
		}
		if row.Attempts >= 20 {
			if err := tx.Model(&row).Updates(map[string]any{"status": "dead_letter", "updated_at": now.UTC()}).Error; err != nil {
				return err
			}
			return ErrMemoryCorrectionConflict
		}
		expires := now.UTC().Add(leaseDuration)
		row.Attempts++
		if err := tx.Model(&row).Updates(map[string]any{"status": "leased", "attempts": row.Attempts, "lease_token": leaseToken, "lease_expires_at": expires, "updated_at": now.UTC()}).Error; err != nil {
			return err
		}
		row.Status = "leased"
		row.LeaseToken = &leaseToken
		row.LeaseExpiresAt = &expires
		result = &row
		return nil
	})
	return result, err
}

func (r *MemoryPersistenceRepo) CompleteMemoryOutbox(ownerID, outboxID uint64, leaseToken string, now time.Time) error {
	if ownerID == 0 || outboxID == 0 || !validMemoryIdempotencyKey(leaseToken) {
		return ErrMemoryInvalidInput
	}
	result := r.db.Model(&model.TransactionalOutbox{}).Where("id = ? AND owner_id = ? AND status = ? AND lease_token = ?", outboxID, ownerID, "leased", leaseToken).Updates(map[string]any{"status": "sent", "sent_at": now.UTC(), "lease_token": nil, "lease_expires_at": nil, "updated_at": now.UTC()})
	if result.Error != nil {
		return result.Error
	}
	if result.RowsAffected == 0 {
		return ErrNotFound
	}
	return nil
}

func (r *MemoryPersistenceRepo) FailMemoryOutbox(ownerID, outboxID uint64, leaseToken, errorType, errorMessage string, now time.Time) error {
	if ownerID == 0 || outboxID == 0 || !validMemoryIdempotencyKey(leaseToken) || strings.TrimSpace(errorType) == "" {
		return ErrMemoryInvalidInput
	}
	var row model.TransactionalOutbox
	if err := r.db.Where("id = ? AND owner_id = ? AND status = ? AND lease_token = ?", outboxID, ownerID, "leased", leaseToken).First(&row).Error; err != nil {
		if errors.Is(err, gorm.ErrRecordNotFound) {
			return ErrNotFound
		}
		return err
	}
	errorMessage = truncate(errorMessage, 512)
	if row.Attempts >= 20 {
		return r.db.Model(&row).Updates(map[string]any{"status": "dead_letter", "last_error_type": truncate(errorType, 64), "last_error_message": errorMessage, "lease_token": nil, "lease_expires_at": nil, "updated_at": now.UTC()}).Error
	}
	backoff := time.Duration(1<<minInt(int(row.Attempts), 10)) * time.Second
	next := now.UTC().Add(backoff)
	return r.db.Model(&row).Updates(map[string]any{"status": "retry", "next_retry_at": next, "last_error_type": truncate(errorType, 64), "last_error_message": errorMessage, "lease_token": nil, "lease_expires_at": nil, "updated_at": now.UTC()}).Error
}

func (r *MemoryPersistenceRepo) CreateMemoryCorrection(ownerID uint64, command MemoryCorrectionCommand, idempotencyKey string) (MemoryCorrectionResult, error) {
	if ownerID == 0 || !validMemoryIdempotencyKey(idempotencyKey) {
		return MemoryCorrectionResult{}, ErrMemoryInvalidInput
	}
	payload, err := json.Marshal(command)
	if err != nil {
		return MemoryCorrectionResult{}, err
	}
	var result MemoryCorrectionResult
	err = r.db.Transaction(func(tx *gorm.DB) error {
		var existing model.MemoryCorrectionEvent
		if err := tx.Where("owner_id = ? AND idempotency_key = ?", ownerID, idempotencyKey).First(&existing).Error; err == nil {
			if !bytes.Equal(existing.Payload, payload) {
				return ErrMemoryIdempotencyConflict
			}
			result = MemoryCorrectionResult{CorrectionEventID: existing.ID, OwnerSequence: existing.OwnerSequence, CorrectionType: existing.CorrectionType, ProjectionVersion: existing.OwnerSequence, Replayed: true}
			return nil
		} else if !errors.Is(err, gorm.ErrRecordNotFound) {
			return err
		}
		var owner model.SysUser
		if err := tx.Clauses(clause.Locking{Strength: "UPDATE"}).Where("id = ?", ownerID).First(&owner).Error; err != nil {
			if errors.Is(err, gorm.ErrRecordNotFound) {
				return ErrNotFound
			}
			return err
		}
		if err := validateMemoryCorrectionTarget(tx, ownerID, command); err != nil {
			return err
		}
		sequence, err := ownerMemorySequence(tx, ownerID)
		if err != nil {
			return err
		}
		domain := memory.CorrectionEvent{CorrectionEventID: 1, OwnerID: ownerID, OwnerSequence: sequence + 1, CorrectionType: command.CorrectionType, TargetType: command.TargetType, TargetKey: command.TargetKey, Reason: command.Reason}
		if command.MergeTargetFingerprint != nil {
			domain.MergeTargetFingerprint = *command.MergeTargetFingerprint
		}
		if command.ReversalOfCorrectionID != nil {
			domain.ReversalOfCorrectionID = *command.ReversalOfCorrectionID
		}
		targetEventID := uint64(0)
		if command.TargetType == "memory_event" {
			targetEventID, _ = strconv.ParseUint(command.TargetKey, 10, 64)
		}
		row, err := BuildCorrectionEventModel(ownerID, MemoryCorrectionInput{Event: domain, TargetEventID: targetEventID, Payload: payload, IdempotencyKey: idempotencyKey, CreatedAt: time.Now().UTC()})
		if err != nil {
			return err
		}
		row.ID = 0
		if err := tx.Create(&row).Error; err != nil {
			return err
		}
		events, corrections, err := loadMemoryHistory(tx, ownerID)
		if err != nil {
			return err
		}
		replay := memory.Replay(events, corrections)
		topics, findings, err := ProjectionModels(ownerID, replay, time.Now().UTC())
		if err != nil {
			return err
		}
		if err := tx.Where("owner_id = ?", ownerID).Delete(&model.MemoryTopicMasteryCurrent{}).Error; err != nil {
			return err
		}
		if err := tx.Where("owner_id = ?", ownerID).Delete(&model.MemoryFindingCurrent{}).Error; err != nil {
			return err
		}
		for i := range topics {
			if err := tx.Create(&topics[i]).Error; err != nil {
				return err
			}
		}
		for i := range findings {
			if err := tx.Create(&findings[i]).Error; err != nil {
				return err
			}
		}
		now := time.Now().UTC()
		operationType := correctionOutboxOperation(command.CorrectionType)
		if err := tx.Create(&model.TransactionalOutbox{OwnerID: ownerID, AggregateType: "memory_correction_event", AggregateID: row.ID, OperationType: operationType, Status: "pending", CreatedAt: now, UpdatedAt: now}).Error; err != nil {
			return err
		}
		result = MemoryCorrectionResult{CorrectionEventID: row.ID, OwnerSequence: row.OwnerSequence, CorrectionType: row.CorrectionType, ProjectionVersion: row.OwnerSequence, Replayed: true}
		return nil
	})
	return result, err
}

func validateMemoryCorrectionTarget(tx *gorm.DB, ownerID uint64, command MemoryCorrectionCommand) error {
	if !validCorrectionType(command.CorrectionType) || !validCorrectionTarget(command.TargetType) || strings.TrimSpace(command.TargetKey) == "" || len([]rune(command.TargetKey)) > 128 || len([]rune(strings.TrimSpace(command.Reason))) == 0 || len([]rune(command.Reason)) > 500 {
		return ErrMemoryInvalidInput
	}
	switch command.TargetType {
	case memory.SubjectFinding:
		var count int64
		if err := tx.Model(&model.MemoryFindingCurrent{}).Where("owner_id = ? AND canonical_fingerprint = ?", ownerID, command.TargetKey).Count(&count).Error; err != nil || count == 0 {
			if err != nil {
				return err
			}
			return ErrMemoryCorrectionTarget
		}
	case memory.SubjectTopic:
		var count int64
		if err := tx.Model(&model.MemoryTopicMasteryCurrent{}).Where("owner_id = ? AND topic_key = ?", ownerID, command.TargetKey).Count(&count).Error; err != nil || count == 0 {
			if err != nil {
				return err
			}
			return ErrMemoryCorrectionTarget
		}
	case "memory_event":
		id, err := strconv.ParseUint(command.TargetKey, 10, 64)
		if err != nil || id == 0 {
			return ErrMemoryCorrectionTarget
		}
		var count int64
		if err := tx.Model(&model.MemoryEvent{}).Where("owner_id = ? AND id = ?", ownerID, id).Count(&count).Error; err != nil || count == 0 {
			if err != nil {
				return err
			}
			return ErrMemoryCorrectionTarget
		}
	}
	if command.CorrectionType == memory.CorrectionMerge {
		if command.TargetType != memory.SubjectFinding || command.MergeTargetFingerprint == nil || strings.TrimSpace(*command.MergeTargetFingerprint) == "" || *command.MergeTargetFingerprint == command.TargetKey {
			return ErrMemoryCorrectionConflict
		}
		var count int64
		if err := tx.Model(&model.MemoryFindingCurrent{}).Where("owner_id = ? AND canonical_fingerprint = ?", ownerID, *command.MergeTargetFingerprint).Count(&count).Error; err != nil || count == 0 {
			if err != nil {
				return err
			}
			return ErrMemoryCorrectionConflict
		}
	}
	if command.CorrectionType == memory.CorrectionRestore {
		if command.ReversalOfCorrectionID == nil || *command.ReversalOfCorrectionID == 0 {
			return ErrMemoryCorrectionConflict
		}
		var target model.MemoryCorrectionEvent
		if err := tx.Where("owner_id = ? AND id = ?", ownerID, *command.ReversalOfCorrectionID).First(&target).Error; err != nil {
			if errors.Is(err, gorm.ErrRecordNotFound) {
				return ErrMemoryCorrectionConflict
			}
			return err
		}
		var count int64
		if err := tx.Model(&model.MemoryCorrectionEvent{}).Where("owner_id = ? AND correction_type = ? AND reversal_of_correction_id = ?", ownerID, memory.CorrectionRestore, *command.ReversalOfCorrectionID).Count(&count).Error; err != nil {
			return err
		} else if count > 0 {
			return ErrMemoryCorrectionConflict
		}
	}
	return nil
}

func (r *MemoryPersistenceRepo) replay(ownerID uint64) (memory.ReplayResult, error) {
	events, corrections, err := loadMemoryHistory(r.db, ownerID)
	if err != nil {
		return memory.ReplayResult{}, err
	}
	return memory.Replay(events, corrections), nil
}

func loadMemoryHistory(db *gorm.DB, ownerID uint64) ([]memory.MemoryEvent, []memory.CorrectionEvent, error) {
	var eventRows []model.MemoryEvent
	if err := db.Where("owner_id = ?", ownerID).Order("owner_sequence ASC, id ASC").Find(&eventRows).Error; err != nil {
		return nil, nil, err
	}
	events := make([]memory.MemoryEvent, 0, len(eventRows))
	for _, row := range eventRows {
		event, err := memoryEventDomain(row)
		if err != nil {
			return nil, nil, err
		}
		events = append(events, event)
	}
	var correctionRows []model.MemoryCorrectionEvent
	if err := db.Where("owner_id = ?", ownerID).Order("owner_sequence ASC, id ASC").Find(&correctionRows).Error; err != nil {
		return nil, nil, err
	}
	corrections := make([]memory.CorrectionEvent, 0, len(correctionRows))
	for _, row := range correctionRows {
		corrections = append(corrections, memoryCorrectionDomain(row))
	}
	return events, corrections, nil
}

func memoryCorrectionDomain(row model.MemoryCorrectionEvent) memory.CorrectionEvent {
	correction := memory.CorrectionEvent{CorrectionEventID: row.ID, OwnerID: row.OwnerID, OwnerSequence: row.OwnerSequence, CorrectionType: row.CorrectionType, TargetType: row.TargetType, TargetKey: row.TargetKey, Reason: row.Reason}
	if row.MergeTargetFingerprint != nil {
		correction.MergeTargetFingerprint = *row.MergeTargetFingerprint
	}
	if row.ReversalOfCorrectionID != nil {
		correction.ReversalOfCorrectionID = *row.ReversalOfCorrectionID
	}
	return correction
}

func ownerMemorySequence(db *gorm.DB, ownerID uint64) (uint64, error) {
	var eventMax, correctionMax uint64
	if err := db.Model(&model.MemoryEvent{}).Where("owner_id = ?", ownerID).Select("COALESCE(MAX(owner_sequence), 0)").Scan(&eventMax).Error; err != nil {
		return 0, err
	}
	if err := db.Model(&model.MemoryCorrectionEvent{}).Where("owner_id = ?", ownerID).Select("COALESCE(MAX(owner_sequence), 0)").Scan(&correctionMax).Error; err != nil {
		return 0, err
	}
	if correctionMax > eventMax {
		return correctionMax, nil
	}
	return eventMax, nil
}

func validMemoryIdempotencyKey(value string) bool {
	if len(value) == 0 || len(value) > 128 {
		return false
	}
	for i := 0; i < len(value); i++ {
		if value[i] < 0x21 || value[i] > 0x7e {
			return false
		}
	}
	return true
}

func correctionOutboxOperation(correctionType string) string {
	if correctionType == memory.CorrectionMarkInvalid || correctionType == memory.CorrectionArchive || correctionType == memory.CorrectionMerge {
		return "INDEX_INVALIDATE"
	}
	return "OWNER_REBUILD"
}

func minInt(left, right int) int {
	if left < right {
		return left
	}
	return right
}

func (r *MemoryPersistenceRepo) MemoryEventStatuses(ownerID uint64) (map[uint64]string, error) {
	replay, err := r.replay(ownerID)
	if err != nil {
		return nil, err
	}
	return replay.EventStatus, nil
}
