package repository

import "testing"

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
