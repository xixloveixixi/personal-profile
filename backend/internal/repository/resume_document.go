package repository

import (
	"errors"
	"time"

	"gorm.io/gorm"
	"gorm.io/gorm/clause"

	"github.com/jiangyixi/personal-profile/backend/internal/model"
)

var (
	ErrResumeDocumentInvalidState = errors.New("resume document invalid state")
)

// ResumeDocumentRepo 管理当前 owner 的简历元数据和处理状态。
type ResumeDocumentRepo struct{ db *gorm.DB }

func NewResumeDocumentRepo(db *gorm.DB) *ResumeDocumentRepo {
	return &ResumeDocumentRepo{db: db}
}

func (r *ResumeDocumentRepo) FindByOwnerID(ownerID uint64) (*model.ResumeDocument, error) {
	var document model.ResumeDocument
	err := r.db.Where("owner_id = ?", ownerID).First(&document).Error
	if errors.Is(err, gorm.ErrRecordNotFound) {
		return nil, ErrNotFound
	}
	return &document, err
}

// BeginReplacement 锁住当前记录并创建新版本的 processing 记录。
// 当前表只保留一条 owner 记录；替换时物理删除旧元数据，避免唯一键与软删除冲突。
func (r *ResumeDocumentRepo) BeginReplacement(ownerID uint64, document *model.ResumeDocument) error {
	return r.db.Transaction(func(tx *gorm.DB) error {
		var current model.ResumeDocument
		err := tx.Clauses(clause.Locking{Strength: "UPDATE"}).Where("owner_id = ?", ownerID).First(&current).Error
		if err != nil && !errors.Is(err, gorm.ErrRecordNotFound) {
			return err
		}
		if err == nil {
			document.Version = current.Version + 1
			if err := tx.Unscoped().Where("id = ?", current.ID).Delete(&model.ResumeDocument{}).Error; err != nil {
				return err
			}
		}
		if document.Version <= 0 {
			document.Version = 1
		}
		document.OwnerID = ownerID
		return tx.Create(document).Error
	})
}

func (r *ResumeDocumentRepo) UpdateProcessingResult(
	ownerID, id uint64,
	status string,
	chunkCount int,
	failureMessage *string,
) error {
	if status != "ready" && status != "failed" {
		return ErrResumeDocumentInvalidState
	}
	return r.db.Transaction(func(tx *gorm.DB) error {
		var document model.ResumeDocument
		if err := tx.Clauses(clause.Locking{Strength: "UPDATE"}).Where("id = ? AND owner_id = ?", id, ownerID).First(&document).Error; err != nil {
			if errors.Is(err, gorm.ErrRecordNotFound) {
				return ErrNotFound
			}
			return err
		}
		if document.Status != "processing" {
			return ErrResumeDocumentInvalidState
		}
		document.Status = status
		document.ChunkCount = chunkCount
		document.FailureMessage = failureMessage
		document.UpdatedAt = time.Now().UTC()
		return tx.Save(&document).Error
	})
}
