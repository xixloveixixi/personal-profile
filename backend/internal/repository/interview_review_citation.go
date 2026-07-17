package repository

import (
	"errors"

	"gorm.io/gorm"
	"gorm.io/gorm/clause"

	"github.com/jiangyixi/personal-profile/backend/internal/model"
)

// InterviewReviewCitationRepo interview_review_citation 表操作。
type InterviewReviewCitationRepo struct{ db *gorm.DB }

func NewInterviewReviewCitationRepo(db *gorm.DB) *InterviewReviewCitationRepo {
	return &InterviewReviewCitationRepo{db: db}
}

func (r *InterviewReviewCitationRepo) FindAllByReviewIDAndOwnerID(reviewID, ownerID uint64) ([]model.InterviewReviewCitation, error) {
	var citations []model.InterviewReviewCitation
	err := r.db.Where("review_id = ? AND owner_id = ?", reviewID, ownerID).
		Order("id ASC").Find(&citations).Error
	return citations, err
}

func (r *InterviewReviewCitationRepo) FindByIDAndReviewIDAndOwnerID(id, reviewID, ownerID uint64) (*model.InterviewReviewCitation, error) {
	var citation model.InterviewReviewCitation
	err := r.db.Where("id = ? AND review_id = ? AND owner_id = ?", id, reviewID, ownerID).First(&citation).Error
	if errors.Is(err, gorm.ErrRecordNotFound) {
		return nil, ErrNotFound
	}
	if err != nil {
		return nil, err
	}
	return &citation, nil
}

func (r *InterviewReviewCitationRepo) Create(citation *model.InterviewReviewCitation) error {
	return r.db.Create(citation).Error
}

func (r *InterviewReviewCitationRepo) CreateMany(citations []model.InterviewReviewCitation) error {
	if len(citations) == 0 {
		return nil
	}
	return r.db.Clauses(clause.OnConflict{
		Columns: []clause.Column{
			{Name: "review_id"},
			{Name: "scope_key"},
			{Name: "source_key"},
		},
		DoUpdates: clause.AssignmentColumns([]string{
			"owner_id", "question_id", "source_type", "source_title", "source_url",
			"notion_page_id", "source_last_edited_at", "content_hash", "retrieved_at",
			"updated_at", "deleted_at",
		}),
	}).Create(&citations).Error
}

func (r *InterviewReviewCitationRepo) Update(citation *model.InterviewReviewCitation) error {
	var existing model.InterviewReviewCitation
	err := r.db.Where(
		"id = ? AND review_id = ? AND owner_id = ?",
		citation.ID,
		citation.ReviewID,
		citation.OwnerID,
	).First(&existing).Error
	if errors.Is(err, gorm.ErrRecordNotFound) {
		return ErrNotFound
	}
	if err != nil {
		return err
	}
	return r.db.Save(citation).Error
}

func (r *InterviewReviewCitationRepo) DeleteByIDAndReviewIDAndOwnerID(id, reviewID, ownerID uint64) error {
	result := r.db.Where("id = ? AND review_id = ? AND owner_id = ?", id, reviewID, ownerID).
		Delete(&model.InterviewReviewCitation{})
	if result.Error != nil {
		return result.Error
	}
	if result.RowsAffected == 0 {
		return ErrNotFound
	}
	return nil
}

func (r *InterviewReviewCitationRepo) DeleteAllByReviewIDAndOwnerID(reviewID, ownerID uint64) error {
	return r.db.Where("review_id = ? AND owner_id = ?", reviewID, ownerID).
		Delete(&model.InterviewReviewCitation{}).Error
}
