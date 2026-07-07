package repository

import (
	"errors"

	"gorm.io/gorm"

	"github.com/jiangyixi/personal-profile/backend/internal/model"
)

// LearningPlanRepo learning_plan 表操作。
type LearningPlanRepo struct {
	db *gorm.DB
}

func NewLearningPlanRepo(db *gorm.DB) *LearningPlanRepo {
	return &LearningPlanRepo{db: db}
}

func (r *LearningPlanRepo) FindAllByOwnerID(ownerID uint64) ([]model.LearningPlan, error) {
	var plans []model.LearningPlan
	err := r.db.Where("owner_id = ?", ownerID).Order("created_at DESC").Find(&plans).Error
	return plans, err
}

func (r *LearningPlanRepo) FindByID(id uint64) (*model.LearningPlan, error) {
	var p model.LearningPlan
	err := r.db.First(&p, id).Error
	if errors.Is(err, gorm.ErrRecordNotFound) {
		return nil, ErrNotFound
	}
	return &p, err
}

func (r *LearningPlanRepo) Create(plan *model.LearningPlan) error {
	return r.db.Create(plan).Error
}

func (r *LearningPlanRepo) Update(plan *model.LearningPlan) error {
	return r.db.Save(plan).Error
}

func (r *LearningPlanRepo) Delete(id uint64) error {
	result := r.db.Delete(&model.LearningPlan{}, id)
	if result.RowsAffected == 0 {
		return ErrNotFound
	}
	return result.Error
}

// IncrementTotalTasks 增加计划的任务总数。
func (r *LearningPlanRepo) IncrementTotalTasks(planID uint64) error {
	return r.db.Model(&model.LearningPlan{}).Where("id = ?", planID).
		UpdateColumn("total_tasks", gorm.Expr("total_tasks + 1")).Error
}

// DecrementTotalTasks 减少计划的任务总数。
func (r *LearningPlanRepo) DecrementTotalTasks(planID uint64) error {
	return r.db.Model(&model.LearningPlan{}).Where("id = ?", planID).
		UpdateColumn("total_tasks", gorm.Expr("total_tasks - 1")).Error
}

// IncrementCompletedTasks 增加计划的已完成任务数。
func (r *LearningPlanRepo) IncrementCompletedTasks(planID uint64) error {
	return r.db.Model(&model.LearningPlan{}).Where("id = ?", planID).
		UpdateColumn("completed_tasks", gorm.Expr("completed_tasks + 1")).Error
}

// DecrementCompletedTasks 减少计划的已完成任务数。
func (r *LearningPlanRepo) DecrementCompletedTasks(planID uint64) error {
	return r.db.Model(&model.LearningPlan{}).Where("id = ?", planID).
		UpdateColumn("completed_tasks", gorm.Expr("completed_tasks - 1")).Error
}

// SyncGoalStatusFromPlans updates a goal status from its non-archived linked plans.
func (r *LearningPlanRepo) SyncGoalStatusFromPlans(goalID uint64) error {
	if goalID == 0 {
		return nil
	}

	return r.db.Transaction(func(tx *gorm.DB) error {
		return syncGoalStatusFromPlansTx(tx, goalID)
	})
}

func syncGoalStatusFromPlansTx(tx *gorm.DB, goalID uint64) error {
	if goalID == 0 {
		return nil
	}

	var goal model.LearningGoal
	err := tx.Where("id = ?", goalID).First(&goal).Error
	if errors.Is(err, gorm.ErrRecordNotFound) {
		return nil
	}
	if err != nil {
		return err
	}

	var total int64
	if err := tx.Model(&model.LearningPlan{}).
		Where("goal_id = ? AND status <> ?", goalID, "archived").
		Count(&total).Error; err != nil {
		return err
	}
	if total == 0 {
		return nil
	}

	var completed int64
	if err := tx.Model(&model.LearningPlan{}).
		Where("goal_id = ? AND status = ?", goalID, "completed").
		Count(&completed).Error; err != nil {
		return err
	}

	nextStatus := goal.Status
	switch {
	case completed == total:
		nextStatus = "completed"
	case goal.Status == "completed":
		nextStatus = "active"
	}
	if goal.Status == "paused" && nextStatus == "active" {
		return nil
	}
	if nextStatus == goal.Status {
		return nil
	}

	return tx.Model(&model.LearningGoal{}).
		Where("id = ?", goalID).
		Update("status", nextStatus).Error
}
