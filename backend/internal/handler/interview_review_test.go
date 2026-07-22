package handler

import "testing"

func TestNormalizeInterviewReviewDeleteIDs(t *testing.T) {
	got, err := normalizeInterviewReviewDeleteIDs([]uint64{41, 42, 41})
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if len(got) != 2 || got[0] != 41 || got[1] != 42 {
		t.Fatalf("normalized ids = %#v, want [41 42]", got)
	}
}

func TestNormalizeInterviewReviewDeleteIDsRejectsInvalidInput(t *testing.T) {
	tests := []struct {
		name string
		ids  []uint64
	}{
		{name: "empty", ids: nil},
		{name: "zero", ids: []uint64{0}},
		{name: "too many", ids: make([]uint64, maxInterviewReviewBatchDeleteSize+1)},
	}

	for _, test := range tests {
		t.Run(test.name, func(t *testing.T) {
			if _, err := normalizeInterviewReviewDeleteIDs(test.ids); err == nil {
				t.Fatal("expected validation error")
			}
		})
	}
}

func TestValidResumeCitation(t *testing.T) {
	tests := []struct {
		name  string
		key   string
		title string
		want  bool
	}{
		{name: "current chunk", key: "resume:current:0", title: "简历片段 1", want: true},
		{name: "hashed chunk", key: "resume:93a6be4a456466e3be6b077cc80b3986b3bef08d2346bc5d67e030950e7a0779:2", title: "简历片段 3", want: true},
		{name: "legacy summary", key: "resume:summary", title: "本次简历", want: true},
		{name: "forged summary title", key: "resume:summary", title: "简历片段 1", want: false},
		{name: "forged chunk title", key: "resume:current:0", title: "本次简历", want: false},
		{name: "invalid chunk index", key: "resume:current:not-a-number", title: "简历片段 1", want: false},
		{name: "missing source id", key: "resume::0", title: "简历片段 1", want: false},
		{name: "wrong prefix", key: "notion:current:0", title: "简历片段 1", want: false},
	}

	for _, test := range tests {
		t.Run(test.name, func(t *testing.T) {
			if got := validResumeCitation(test.key, test.title); got != test.want {
				t.Fatalf("validResumeCitation(%q, %q) = %v, want %v", test.key, test.title, got, test.want)
			}
		})
	}
}
