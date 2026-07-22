package repository

import "testing"

func TestValidateInterviewReviewActionPayloadPlanUpdate(t *testing.T) {
	payload := map[string]any{
		"target":     "learning_plan",
		"updateType": "plan_update",
		"plan": map[string]any{
			"title":       "工程方案验证训练",
			"description": "补充验证与失败边界",
			"source":      "ai_generated",
			"status":      "draft",
		},
		"tasks": []any{map[string]any{"title": "补充失败边界", "estimatedMinutes": float64(60)}},
	}
	if err := validateInterviewReviewActionPayload("plan_update", payload); err != nil {
		t.Fatalf("unexpected validation error: %v", err)
	}
}

func TestValidateInterviewReviewActionPayloadRejectsUnknownField(t *testing.T) {
	payload := map[string]any{
		"target":     "learning_plan",
		"updateType": "plan_update",
		"plan": map[string]any{
			"title":              "工程方案验证训练",
			"learningPreference": "每天 2h",
		},
		"tasks": []any{},
	}
	if err := validateInterviewReviewActionPayload("plan_update", payload); err == nil {
		t.Fatal("expected unknown field to be rejected")
	}
}

func TestValidateInterviewReviewActionPayloadRejectsIncompletePlan(t *testing.T) {
	payload := map[string]any{
		"target":     "learning_plan",
		"updateType": "plan_update",
		"plan":       map[string]any{"title": "只有标题"},
		"tasks":      []any{},
	}
	if err := validateInterviewReviewActionPayload("plan_update", payload); err == nil {
		t.Fatal("expected incomplete plan payload to be rejected")
	}
}

func TestInterviewReviewActionDedupeKeyStable(t *testing.T) {
	payload := map[string]any{"target": "learning_plan", "updateType": "plan_update", "plan": map[string]any{"title": "训练", "description": "补充训练", "source": "ai_generated", "status": "draft"}, "tasks": []any{}}
	first := interviewReviewActionDedupeKey(1, 41, "finding", "plan_update", payload)
	second := interviewReviewActionDedupeKey(1, 41, "finding", "plan_update", payload)
	if first == "" || first != second {
		t.Fatalf("dedupe key is not stable: %q != %q", first, second)
	}
	if first == interviewReviewActionDedupeKey(1, 41, "other-finding", "plan_update", payload) {
		t.Fatal("finding fingerprint must contribute to dedupe key")
	}
	if first == interviewReviewActionDedupeKey(1, 42, "finding", "plan_update", payload) {
		t.Fatal("review id must contribute to dedupe key")
	}
}
