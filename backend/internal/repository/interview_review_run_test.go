package repository

import "testing"

func TestTruncateRunStringUsesRuneLimit(t *testing.T) {
	if got := truncateRunString("面试复盘运行追踪", 4); got != "面试复盘" {
		t.Fatalf("truncateRunString = %q", got)
	}
}

func TestNullableRunString(t *testing.T) {
	if nullableRunString("") != nil {
		t.Fatal("empty run string should become nil")
	}
	value := nullableRunString("analysis_error")
	if value == nil || *value != "analysis_error" {
		t.Fatalf("nullableRunString = %#v", value)
	}
}
