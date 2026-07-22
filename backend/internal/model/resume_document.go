package model

import (
	"time"

	"gorm.io/gorm"
)

// ResumeDocument 对应 resume_document 表，保存当前 owner 的简历元数据。
type ResumeDocument struct {
	ID               uint64         `gorm:"column:id;primaryKey;autoIncrement"`
	OwnerID          uint64         `gorm:"column:owner_id;not null"`
	Version          int            `gorm:"column:version;not null;default:1"`
	OriginalFilename string         `gorm:"column:original_filename;size:255;not null"`
	StorageKey       string         `gorm:"column:storage_key;size:512;not null"`
	MimeType         string         `gorm:"column:mime_type;size:128;not null;default:application/pdf"`
	FileSizeBytes    uint64         `gorm:"column:file_size_bytes;not null"`
	SHA256           string         `gorm:"column:sha256;size:64;not null"`
	Status           string         `gorm:"column:status;size:32;not null;default:processing"`
	ChunkCount       int            `gorm:"column:chunk_count;not null;default:0"`
	FailureMessage   *string        `gorm:"column:failure_message;size:512"`
	CreatedAt        time.Time      `gorm:"column:created_at;not null"`
	UpdatedAt        time.Time      `gorm:"column:updated_at;not null"`
	DeletedAt        gorm.DeletedAt `gorm:"column:deleted_at;index:idx_resume_deleted_at"`
}

func (ResumeDocument) TableName() string { return "resume_document" }
