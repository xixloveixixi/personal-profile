package handler

import (
	"mime/multipart"
	"strings"
	"testing"
	"time"

	"github.com/jiangyixi/personal-profile/backend/internal/model"
)

func TestValidateResumeHeader(t *testing.T) {
	tests := []struct {
		name    string
		header  *multipart.FileHeader
		wantErr string
	}{
		{name: "extension", header: &multipart.FileHeader{Filename: "resume.txt", Size: 10}, wantErr: "PDF"},
		{name: "size", header: &multipart.FileHeader{Filename: "resume.pdf", Size: maxResumeSize + 1}, wantErr: "20 MB"},
		{name: "valid", header: &multipart.FileHeader{Filename: "resume.PDF", Size: maxResumeSize}},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			err := validateResumeHeader(tt.header)
			if tt.wantErr == "" {
				if err != nil {
					t.Fatalf("unexpected error: %v", err)
				}
				return
			}
			if err == nil || !strings.Contains(err.Error(), tt.wantErr) {
				t.Fatalf("error = %v, want %q", err, tt.wantErr)
			}
		})
	}
}

func TestSanitizeResumeFilename(t *testing.T) {
	if got := sanitizeResumeFilename("../candidate\\resume.pdf"); got != ".._candidate_resume.pdf" {
		t.Fatalf("sanitized filename = %q", got)
	}
	if got := sanitizeResumeFilename(""); got != "resume.pdf" {
		t.Fatalf("empty filename = %q", got)
	}
}

func TestTruncateResumeError(t *testing.T) {
	if got := truncateResumeError(strings.Repeat("a", 10), 5); got != "aaaaa" {
		t.Fatalf("truncated error = %q", got)
	}
}

func TestToResumeDTOIncludesFailureMessage(t *testing.T) {
	message := "embedding service unavailable"
	document := &model.ResumeDocument{
		ID: 7, Version: 2, OriginalFilename: "resume.pdf", FileSizeBytes: 123,
		Status: "failed", ChunkCount: 0, FailureMessage: &message,
		UpdatedAt: time.Date(2026, 7, 21, 1, 2, 3, 0, time.FixedZone("CST", 8*60*60)),
	}

	dto := toResumeDTO(document)
	if dto.FailureMessage == nil || *dto.FailureMessage != message {
		t.Fatalf("failureMessage = %v, want %q", dto.FailureMessage, message)
	}
	if dto.UpdatedAt != "2026-07-20T17:02:03Z" {
		t.Fatalf("updatedAt = %q, want UTC RFC3339", dto.UpdatedAt)
	}
}

func TestToResumeDTOPreservesNilFailureMessage(t *testing.T) {
	dto := toResumeDTO(&model.ResumeDocument{UpdatedAt: time.Now()})
	if dto.FailureMessage != nil {
		t.Fatalf("failureMessage = %v, want nil", dto.FailureMessage)
	}
}
