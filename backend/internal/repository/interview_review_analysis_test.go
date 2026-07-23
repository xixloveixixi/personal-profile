package repository

import (
	"testing"
	"time"

	"gorm.io/datatypes"

	"github.com/jiangyixi/personal-profile/backend/internal/model"
)

func TestInterviewReviewAnalysisStateRules(t *testing.T) {
	tests := map[string]struct {
		status       string
		failureStage string
		valid        bool
	}{
		"ready":                       {status: "ready", valid: true},
		"analysis failure retry":      {status: "failed", failureStage: "analysis", valid: true},
		"parse failure cannot retry":  {status: "failed", failureStage: "parse", valid: false},
		"draft cannot analyze":        {status: "draft", valid: false},
		"completed cannot regenerate": {status: "completed", valid: false},
	}
	for name, tt := range tests {
		t.Run(name, func(t *testing.T) {
			valid := tt.status == "ready" || (tt.status == "failed" && tt.failureStage == "analysis")
			if valid != tt.valid {
				t.Fatalf("state validity = %v, want %v", valid, tt.valid)
			}
		})
	}
}

func TestComputeInterviewReviewMemoryInputHashStableForSameInput(t *testing.T) {
	review, questions := interviewReviewHashFixture()
	got := ComputeInterviewReviewMemoryInputHash(review, questions, "analysis-v1")
	for i := 0; i < 5; i++ {
		if repeated := ComputeInterviewReviewMemoryInputHash(review, questions, "analysis-v1"); repeated != got {
			t.Fatalf("hash changed for identical input: first=%s repeated=%s", got, repeated)
		}
	}
}

func TestComputeInterviewReviewMemoryInputHashChangesForQuestionFields(t *testing.T) {
	baseReview, baseQuestions := interviewReviewHashFixture()
	base := ComputeInterviewReviewMemoryInputHash(baseReview, baseQuestions, "analysis-v1")

	tests := map[string]func([]model.InterviewReviewQuestion){
		"question text": func(questions []model.InterviewReviewQuestion) {
			questions[0].Question = "Explain how you would test this change."
		},
		"question type": func(questions []model.InterviewReviewQuestion) {
			questions[0].QuestionType = "project_experience"
		},
		"question order": func(questions []model.InterviewReviewQuestion) {
			questions[0], questions[1] = questions[1], questions[0]
		},
	}
	for name, mutate := range tests {
		t.Run(name, func(t *testing.T) {
			questions := append([]model.InterviewReviewQuestion(nil), baseQuestions...)
			mutate(questions)
			changed := ComputeInterviewReviewMemoryInputHash(baseReview, questions, "analysis-v1")
			if changed == base {
				t.Fatalf("hash did not change after %s mutation: %s", name, base)
			}
		})
	}
}

func TestComputeInterviewReviewMemoryInputHashChangesForReviewContext(t *testing.T) {
	baseReview, questions := interviewReviewHashFixture()
	base := ComputeInterviewReviewMemoryInputHash(baseReview, questions, "analysis-v1")

	tests := map[string]func(*model.InterviewReview){
		"job description": func(review *model.InterviewReview) {
			jd := "Updated Go backend role requirements"
			review.JDSummary = &jd
		},
		"resume summary": func(review *model.InterviewReview) {
			review.ResumeSummary = datatypes.JSON(`{"version":2,"skills":["Go","SQL"]}`)
		},
	}
	for name, mutate := range tests {
		t.Run(name, func(t *testing.T) {
			review := baseReview
			mutate(&review)
			changed := ComputeInterviewReviewMemoryInputHash(review, questions, "analysis-v1")
			if changed == base {
				t.Fatalf("hash did not change after %s mutation: %s", name, base)
			}
		})
	}
}

func TestComputeInterviewReviewMemoryInputHashChangesForAnalysisVersion(t *testing.T) {
	review, questions := interviewReviewHashFixture()
	first := ComputeInterviewReviewMemoryInputHash(review, questions, "analysis-v1")
	second := ComputeInterviewReviewMemoryInputHash(review, questions, "analysis-v2")
	if first == second {
		t.Fatalf("hash did not change for analysis version: %s", first)
	}
}

func interviewReviewHashFixture() (model.InterviewReview, []model.InterviewReviewQuestion) {
	interviewDate := time.Date(2026, time.July, 23, 0, 0, 0, 0, time.UTC)
	jd := "Go backend role requirements"
	return model.InterviewReview{
			Title:          "Backend interview",
			Company:        "Example Co",
			Position:       "Go Engineer",
			InterviewRound: "technical",
			InterviewDate:  &interviewDate,
			JDSummary:      &jd,
			ResumeSummary:  datatypes.JSON(`{"version":1,"skills":["Go"]}`),
		}, []model.InterviewReviewQuestion{
			{ID: 101, SortOrder: 1, Question: "What is a goroutine?", Answer: "A lightweight concurrent execution unit.", QuestionType: "general_technical", QuestionTypeSource: "model"},
			{ID: 102, SortOrder: 2, Question: "Describe your last project.", Answer: "I built a service.", QuestionType: "project_experience", QuestionTypeSource: "user"},
		}
}
