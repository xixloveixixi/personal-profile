package repository

import (
	"errors"

	"gorm.io/gorm"

	"github.com/jiangyixi/personal-profile/backend/internal/model"
)

// InterviewReviewRepo interview_review 表操作。
type InterviewReviewRepo struct{ db *gorm.DB }

func NewInterviewReviewRepo(db *gorm.DB) *InterviewReviewRepo {
	return &InterviewReviewRepo{db: db}
}

func (r *InterviewReviewRepo) FindAllByOwnerID(ownerID uint64, status string) ([]model.InterviewReview, error) {
	query := r.db.Where("owner_id = ?", ownerID)
	if status != "" {
		query = query.Where("status = ?", status)
	}
	var reviews []model.InterviewReview
	if err := query.Order("interview_date DESC, id DESC").Find(&reviews).Error; err != nil {
		return nil, err
	}
	return reviews, nil
}

func (r *InterviewReviewRepo) FindByIDAndOwnerID(id, ownerID uint64) (*model.InterviewReview, error) {
	var review model.InterviewReview
	err := r.db.Where("id = ? AND owner_id = ?", id, ownerID).First(&review).Error
	if errors.Is(err, gorm.ErrRecordNotFound) {
		return nil, ErrNotFound
	}
	if err != nil {
		return nil, err
	}
	return &review, nil
}

func (r *InterviewReviewRepo) Create(review *model.InterviewReview) error {
	return r.db.Create(review).Error
}

func (r *InterviewReviewRepo) Update(review *model.InterviewReview) error {
	var existing model.InterviewReview
	err := r.db.Where("id = ? AND owner_id = ?", review.ID, review.OwnerID).First(&existing).Error
	if errors.Is(err, gorm.ErrRecordNotFound) {
		return ErrNotFound
	}
	if err != nil {
		return err
	}
	return r.db.Save(review).Error
}

func (r *InterviewReviewRepo) DeleteByIDAndOwnerID(id, ownerID uint64) error {
	result := r.db.Where("id = ? AND owner_id = ?", id, ownerID).Delete(&model.InterviewReview{})
	if result.Error != nil {
		return result.Error
	}
	if result.RowsAffected == 0 {
		return ErrNotFound
	}
	return nil
}
