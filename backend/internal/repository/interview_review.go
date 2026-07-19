package repository

import (
	"errors"
	"strings"

	"gorm.io/gorm"

	"github.com/jiangyixi/personal-profile/backend/internal/model"
)

// InterviewReviewRepo interview_review 表操作。
type InterviewReviewRepo struct{ db *gorm.DB }

type InterviewReviewListFilters struct {
	Page     int
	PageSize int
	Status   string
	Keyword  string
}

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

func (r *InterviewReviewRepo) FindPageByOwnerID(ownerID uint64, filters InterviewReviewListFilters) ([]model.InterviewReview, int64, error) {
	page := filters.Page
	if page < 1 {
		page = 1
	}
	pageSize := filters.PageSize
	if pageSize < 1 {
		pageSize = 20
	}
	if pageSize > 50 {
		pageSize = 50
	}

	query := r.db.Where("owner_id = ?", ownerID)
	if filters.Status != "" {
		query = query.Where("status = ?", filters.Status)
	}
	if keyword := strings.TrimSpace(filters.Keyword); keyword != "" {
		like := "%" + keyword + "%"
		query = query.Where("(title LIKE ? OR company LIKE ? OR position LIKE ?)", like, like, like)
	}

	var total int64
	if err := query.Model(&model.InterviewReview{}).Count(&total).Error; err != nil {
		return nil, 0, err
	}

	var reviews []model.InterviewReview
	err := query.Order("interview_date DESC, id DESC").
		Offset((page - 1) * pageSize).
		Limit(pageSize).
		Find(&reviews).Error
	return reviews, total, err
}

func (r *InterviewReviewRepo) CountQuestionsByReviewIDs(ownerID uint64, reviewIDs []uint64) (map[uint64]int64, error) {
	counts := make(map[uint64]int64)
	if len(reviewIDs) == 0 {
		return counts, nil
	}
	type countRow struct {
		ReviewID uint64
		Count    int64
	}
	var rows []countRow
	err := r.db.Table("interview_review_question").
		Select("review_id, COUNT(*) AS count").
		Where("owner_id = ? AND review_id IN ? AND deleted_at IS NULL", ownerID, reviewIDs).
		Group("review_id").
		Scan(&rows).Error
	for _, row := range rows {
		counts[row.ReviewID] = row.Count
	}
	return counts, err
}

func (r *InterviewReviewRepo) CountPendingSuggestionsByReviewIDs(ownerID uint64, reviewIDs []uint64) (map[uint64]int64, error) {
	counts := make(map[uint64]int64)
	if len(reviewIDs) == 0 {
		return counts, nil
	}
	type countRow struct {
		ReviewID uint64
		Count    int64
	}
	var rows []countRow
	err := r.db.Table("knowledge_suggestion").
		Select("source_interview_review_id AS review_id, COUNT(*) AS count").
		Where("owner_id = ? AND source_interview_review_id IN ? AND status = ? AND deleted_at IS NULL", ownerID, reviewIDs, "pending").
		Group("source_interview_review_id").
		Scan(&rows).Error
	for _, row := range rows {
		counts[row.ReviewID] = row.Count
	}
	return counts, err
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

// SaveDraft atomically updates review metadata and replaces its owner-scoped questions.
func (r *InterviewReviewRepo) SaveDraft(ownerID uint64, review *model.InterviewReview, questions []model.InterviewReviewQuestion) error {
	return r.db.Transaction(func(tx *gorm.DB) error {
		var existing model.InterviewReview
		if err := tx.Where("id = ? AND owner_id = ?", review.ID, ownerID).First(&existing).Error; err != nil {
			if errors.Is(err, gorm.ErrRecordNotFound) {
				return ErrNotFound
			}
			return err
		}
		review.OwnerID = ownerID
		if err := tx.Save(review).Error; err != nil {
			return err
		}
		if err := tx.Where("review_id = ? AND owner_id = ?", review.ID, ownerID).
			Delete(&model.InterviewReviewQuestion{}).Error; err != nil {
			return err
		}
		for i := range questions {
			questions[i].ID = 0
			questions[i].OwnerID = ownerID
			questions[i].ReviewID = review.ID
			questions[i].SortOrder = i + 1
			if err := tx.Create(&questions[i]).Error; err != nil {
				return err
			}
		}
		return nil
	})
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
