package repository

import "testing"

func TestExtractKnowledgeTaskResources(t *testing.T) {
	got := ExtractKnowledgeTaskResources("W1 Go 并发\n资料：Go 官方教程、Go 内存模型\n普通描述不会提取\nrecommendedResources: Effective Go, Go Blog")
	want := []string{"Effective Go", "Go Blog", "Go 官方教程", "Go 内存模型"}
	if len(got) != len(want) {
		t.Fatalf("len = %d, want %d: %#v", len(got), len(want), got)
	}
	gotSet := map[string]bool{}
	for _, item := range got {
		gotSet[item] = true
	}
	for _, item := range want {
		if !gotSet[item] {
			t.Fatalf("missing %q in %#v", item, got)
		}
	}
}

func TestExtractKnowledgeTaskResourcesIgnoresPlainText(t *testing.T) {
	if got := ExtractKnowledgeTaskResources("阅读 Go 官方教程并完成练习"); len(got) != 0 {
		t.Fatalf("expected no resources, got %#v", got)
	}
}

func TestNormalizeKnowledgeSyncScope(t *testing.T) {
	scope, err := normalizeKnowledgeSyncScope([]string{"plans", "resources", "plans"})
	if err != nil {
		t.Fatalf("unexpected err: %v", err)
	}
	if !scope.Plans || scope.Weaknesses || !scope.Resources {
		t.Fatalf("scope flags = %#v", scope)
	}
	if len(scope.Values) != 2 || scope.Values[0] != "plans" || scope.Values[1] != "resources" {
		t.Fatalf("scope values = %#v", scope.Values)
	}
}

func TestNormalizeKnowledgeSyncScopeRejectsUnknown(t *testing.T) {
	if _, err := normalizeKnowledgeSyncScope([]string{"plans", "unknown"}); err == nil {
		t.Fatal("expected error for unknown scope")
	}
}

func TestResourceNodeSlugStable(t *testing.T) {
	a := resourceNodeSlug(61, "Go 官方教程")
	b := resourceNodeSlug(61, "Go 官方教程")
	c := resourceNodeSlug(62, "Go 官方教程")
	if a != b {
		t.Fatalf("slug not stable: %q != %q", a, b)
	}
	if a == c {
		t.Fatalf("slug should include task id: %q == %q", a, c)
	}
}
