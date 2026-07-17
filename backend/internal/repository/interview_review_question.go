package repository

import (
	"errors"

	"gorm.io/gorm"

	"github.com/jiangyixi/personal-profile/backend/internal/model"
)

// InterviewReviewQuestionRepo interview_review_question 表操作。
type InterviewReviewQuestionRepo struct{ db *gorm.DB }

func NewInterviewReviewQuestionRepo(db *gorm.DB) *InterviewReviewQuestionRepo {
	return &InterviewReviewQuestionRepo{db: db}
}

func (r *InterviewReviewQuestionRepo) FindAllByReviewIDAndOwnerID(reviewID, ownerID uint64) ([]model.InterviewReviewQuestion, error) {
	var questions []model.InterviewReviewQuestion
	err := r.db.Where("review_id = ? AND owner_id = ?", reviewID, ownerID).
		Order("sort_order ASC, id ASC").Find(&questions).Error
	return questions, err
}

func (r *InterviewReviewQuestionRepo) FindByIDAndReviewIDAndOwnerID(id, reviewID, ownerID uint64) (*model.InterviewReviewQuestion, error) {
	var question model.InterviewReviewQuestion
	err := r.db.Where("id = ? AND review_id = ? AND owner_id = ?", id, reviewID, ownerID).First(&question).Error
	if errors.Is(err, gorm.ErrRecordNotFound) {
		return nil, ErrNotFound
	}
	if err != nil {
		return nil, err
	}
	return &question, nil
}

func (r *InterviewReviewQuestionRepo) Create(question *model.InterviewReviewQuestion) error {
	return r.db.Create(question).Error
}

func (r *InterviewReviewQuestionRepo) CreateMany(questions []model.InterviewReviewQuestion) error {
	if len(questions) == 0 {
		return nil
	}
	return r.db.Create(&questions).Error
}

func (r *InterviewReviewQuestionRepo) Update(question *model.InterviewReviewQuestion) error {
	var existing model.InterviewReviewQuestion
	err := r.db.Where(
		"id = ? AND review_id = ? AND owner_id = ?",
		question.ID,
		question.ReviewID,
		question.OwnerID,
	).First(&existing).Error
	if errors.Is(err, gorm.ErrRecordNotFound) {
		return ErrNotFound
	}
	if err != nil {
		return err
	}
	return r.db.Save(question).Error
}

func (r *InterviewReviewQuestionRepo) DeleteByIDAndReviewIDAndOwnerID(id, reviewID, ownerID uint64) error {
	result := r.db.Where("id = ? AND review_id = ? AND owner_id = ?", id, reviewID, ownerID).
		Delete(&model.InterviewReviewQuestion{})
	if result.Error != nil {
		return result.Error
	}
	if result.RowsAffected == 0 {
		return ErrNotFound
	}
	return nil
}

// ReplaceForReview 用校正后的问答整体替换当前复盘的问答草稿。
func (r *InterviewReviewQuestionRepo) ReplaceForReview(ownerID, reviewID uint64, questions []model.InterviewReviewQuestion) error {
	return r.db.Transaction(func(tx *gorm.DB) error {
		var review model.InterviewReview
		if err := tx.Where("id = ? AND owner_id = ?", reviewID, ownerID).First(&review).Error; err != nil {
			if errors.Is(err, gorm.ErrRecordNotFound) {
				return ErrNotFound
			}
			return err
		}
		if err := tx.Where("review_id = ? AND owner_id = ?", reviewID, ownerID).
			Delete(&model.InterviewReviewQuestion{}).Error; err != nil {
			return err
		}
		for i := range questions {
			questions[i].ID = 0
			questions[i].OwnerID = ownerID
			questions[i].ReviewID = reviewID
			if err := tx.Create(&questions[i]).Error; err != nil {
				return err
			}
		}
		return nil
	})
}
