package handler

import "testing"

func TestParseProfileUpdatePayloadForAccept_LegacyPreference(t *testing.T) {
	payload := map[string]any{
		"targetNode": map[string]any{
			"type": "profile",
			"name": "个人画像",
		},
		"edge": map[string]any{
			"type":        "has_preference",
			"description": "项目驱动实战、面试导向",
		},
	}

	patch, appliedPayload, message := parseProfileUpdatePayloadForAccept(payload)
	if message != "" {
		t.Fatalf("unexpected message: %s", message)
	}
	if got := patch["learningPreference"]; got != "项目驱动实战、面试导向" {
		t.Fatalf("learningPreference = %q", got)
	}
	if got := appliedPayload["target"]; got != "learning_profile" {
		t.Fatalf("appliedPayload.target = %v", got)
	}
	if got := appliedPayload["updateType"]; got != "profile_update" {
		t.Fatalf("appliedPayload.updateType = %v", got)
	}
}

func TestParseProfileUpdatePayloadForAccept_LegacyAttributes(t *testing.T) {
	payload := map[string]any{
		"targetNode": map[string]any{
			"type": "profile",
			"name": "个人画像",
		},
		"edge": map[string]any{
			"type":        "has_attribute",
			"description": "背景摘要：湖南科技大学；技能摘要：React / TypeScript / Go",
		},
	}

	patch, _, message := parseProfileUpdatePayloadForAccept(payload)
	if message != "" {
		t.Fatalf("unexpected message: %s", message)
	}
	if got := patch["backgroundSummary"]; got != "湖南科技大学" {
		t.Fatalf("backgroundSummary = %q", got)
	}
	if got := patch["skillSummary"]; got != "React / TypeScript / Go" {
		t.Fatalf("skillSummary = %q", got)
	}
}

func TestParseStrictProfileUpdatePayloadRejectsLegacyPayload(t *testing.T) {
	payload := map[string]any{
		"targetNode": map[string]any{
			"type": "profile",
		},
		"edge": map[string]any{
			"type":        "has_preference",
			"description": "项目驱动实战",
		},
	}

	if _, message := parseStrictProfileUpdatePayload(payload); message == "" {
		t.Fatal("expected strict parser to reject legacy payload")
	}
}

func TestParseGoalUpdatePayload(t *testing.T) {
	payload := map[string]any{
		"target":     "learning_goal",
		"updateType": "goal_update",
		"goal": map[string]any{
			"title":       "秋招后端岗冲刺",
			"description": "Go 主学，Java 辅学，结合实习代码阅读补齐工程能力",
			"goalType":    "interview",
			"priority":    float64(1),
			"deadline":    "2026-09-01",
			"status":      "active",
		},
	}

	parsed, message := parseGoalUpdatePayload(payload)
	if message != "" {
		t.Fatalf("unexpected message: %s", message)
	}
	if got := parsed.Goal.Title; got != "秋招后端岗冲刺" {
		t.Fatalf("goal.title = %q", got)
	}
}

func TestParseGoalUpdatePayloadRejectsUnknownField(t *testing.T) {
	payload := map[string]any{
		"target":     "learning_goal",
		"updateType": "goal_update",
		"goal": map[string]any{
			"title":              "秋招后端岗冲刺",
			"learningPreference": "每天 2h",
		},
	}

	if _, message := parseGoalUpdatePayload(payload); message == "" {
		t.Fatal("expected goal parser to reject unknown fields")
	}
}

func TestParseGoalUpdatePayloadRejectsProgressPercent(t *testing.T) {
	payload := map[string]any{
		"target":     "learning_goal",
		"updateType": "goal_update",
		"goal": map[string]any{
			"title":           "秋招后端岗冲刺",
			"progressPercent": float64(100),
		},
	}

	if _, message := parseGoalUpdatePayload(payload); message == "" {
		t.Fatal("expected goal parser to reject progressPercent")
	}
}

func TestParsePlanUpdatePayload(t *testing.T) {
	payload := map[string]any{
		"target":     "learning_plan",
		"updateType": "plan_update",
		"plan": map[string]any{
			"title":       "2026 年 7 月秋招学习计划",
			"description": "周中每天 2h，实习间隙读 Java 代码",
			"source":      "ai_generated",
			"status":      "draft",
			"startDate":   "2026-07-01",
			"endDate":     "2026-07-31",
		},
		"tasks": []any{
			map[string]any{
				"title":            "W1 Go 并发",
				"taskType":         "learning",
				"estimatedMinutes": float64(600),
				"sortOrder":        float64(1),
			},
		},
	}

	parsed, message := parsePlanUpdatePayload(payload)
	if message != "" {
		t.Fatalf("unexpected message: %s", message)
	}
	if got := parsed.Plan.Title; got != "2026 年 7 月秋招学习计划" {
		t.Fatalf("plan.title = %q", got)
	}
	if got := len(parsed.Tasks); got != 1 {
		t.Fatalf("tasks length = %d", got)
	}
}

func TestParsePlanUpdatePayloadRejectsLearningPreference(t *testing.T) {
	payload := map[string]any{
		"target":     "learning_plan",
		"updateType": "plan_update",
		"plan": map[string]any{
			"title":              "2026 年 7 月秋招学习计划",
			"learningPreference": "周中每天 2h",
		},
		"tasks": []any{},
	}

	if _, message := parsePlanUpdatePayload(payload); message == "" {
		t.Fatal("expected plan parser to reject learningPreference")
	}
}
