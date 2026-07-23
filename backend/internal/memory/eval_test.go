package memory

import (
	"errors"
	"fmt"
	"reflect"
	"sort"
	"strconv"
	"strings"
	"testing"
	"time"
)

const memoryEvalVersion = "memory-eval-v1"

type evalEventCase struct {
	id, sequence, reviewID  uint64
	eventType, hash         string
	candidates              []Candidate
	supersedes, invalidates []uint64
}

type evalScenario struct {
	name        string
	events      []evalEventCase
	corrections []CorrectionEvent
	want        evalProjection
	wantStatus  map[uint64]string
	retry       *evalRetryCase
}

type evalRetryCase struct {
	event                      evalEventCase
	changedObservation         string
	wantReplayed, wantConflict bool
}

// These are stable business fields only. Timestamps, database IDs, payload
// hashes, idempotency keys, and raw evidence quotes are intentionally omitted.
type evalProjection struct {
	topics   []evalTopic
	findings []evalFinding
}
type evalTopic struct {
	key, label, trend, status string
	score, confidence         float64
	timesSeen, evidenceCount  int
	lastEventID               uint64
}
type evalFinding struct {
	fingerprint, subjectType, topicKey   string
	title, observation, severity, status string
	aliases                              []string
	confidence                           float64
	timesSeen, evidenceCount             int
	lastEventID                          uint64
	mergedInto                           string
}

func TestMemoryEvalFixedSet(t *testing.T) {
	if memoryEvalVersion == "" {
		t.Fatal("evaluation set must be versioned")
	}
	for _, scenario := range memoryEvalScenarios() {
		scenario := scenario
		t.Run(scenario.name, func(t *testing.T) {
			events := make([]MemoryEvent, 0, len(scenario.events)+1)
			for _, fixture := range scenario.events {
				events = append(events, evalBuildEvent(t, fixture, nil).Event)
			}
			if scenario.retry != nil {
				first := evalBuildEvent(t, scenario.retry.event, nil).Event
				retry, err := BuildEvent(evalBuildInput(scenario.retry.event, []MemoryEvent{first}))
				if err != nil {
					t.Fatalf("retry build: %v", err)
				}
				changed := scenario.retry.event
				changed.candidates = append([]Candidate(nil), changed.candidates...)
				changed.candidates[0].Observation = scenario.retry.changedObservation
				_, conflictErr := BuildEvent(evalBuildInput(changed, []MemoryEvent{first}))
				if retry.Replayed != scenario.retry.wantReplayed {
					t.Errorf("replayed=%v want=%v", retry.Replayed, scenario.retry.wantReplayed)
				}
				if errors.Is(conflictErr, ErrIdempotencyConflict) != scenario.retry.wantConflict {
					t.Errorf("conflict=%v want=%v err=%v", errors.Is(conflictErr, ErrIdempotencyConflict), scenario.retry.wantConflict, conflictErr)
				}
				if retry.Event.EventID != first.EventID {
					t.Errorf("retry event id=%d want=%d", retry.Event.EventID, first.EventID)
				}
				events = append(events, first)
			}
			result := Replay(events, scenario.corrections)
			if diff := evalDiff(scenario.want, stableEvalProjection(result.Projection)); diff != "" {
				t.Errorf("stable projection differs (eval %s):\n%s", memoryEvalVersion, diff)
			}
			if diff := evalDiff(scenario.wantStatus, result.EventStatus); diff != "" {
				t.Errorf("event status differs:\n%s", diff)
			}
		})
	}
}

func evalBuildEvent(t *testing.T, fixture evalEventCase, existing []MemoryEvent) BuildEventResult {
	t.Helper()
	result, err := BuildEvent(evalBuildInput(fixture, existing))
	if err != nil {
		t.Fatalf("build event %d: %v", fixture.id, err)
	}
	return result
}

func evalBuildInput(fixture evalEventCase, existing []MemoryEvent) BuildEventInput {
	questions, citations := map[uint64]bool{}, map[string]bool{}
	for _, candidate := range fixture.candidates {
		for _, evidence := range candidate.Evidence {
			questions[evidence.QuestionID] = true
			citations[evidence.CitationKey] = true
		}
	}
	return BuildEventInput{
		Identity: EventIdentity{OwnerID: 7, ReviewID: fixture.reviewID, NormalizedInputHash: fixture.hash, MemorySchemaVersion: memoryEvalVersion},
		EventID:  fixture.id, OwnerSequence: fixture.sequence, EventType: fixture.eventType, CreatedAt: time.Unix(int64(fixture.sequence), 0).UTC(),
		Candidates: fixture.candidates, Validation: ValidationContext{ReviewID: fixture.reviewID, QuestionOwnership: questions, CitationAllowlist: citations},
		ExistingEvents: existing, SupersedesEventIDs: fixture.supersedes, InvalidatesEventIDs: fixture.invalidates,
	}
}

func stableEvalProjection(projection Projection) evalProjection {
	result := evalProjection{}
	for _, topic := range projection.Topics {
		result.topics = append(result.topics, evalTopic{topic.TopicKey, topic.TopicLabel, topic.Trend, topic.Status, topic.MasteryScore, topic.Confidence, topic.TimesSeen, topic.EvidenceCount, topic.LastEventID})
	}
	for _, finding := range projection.Findings {
		result.findings = append(result.findings, evalFinding{finding.CanonicalFingerprint, finding.SubjectType, finding.TopicKey, finding.Title, finding.Observation, finding.Severity, finding.Status, append([]string(nil), finding.Aliases...), finding.Confidence, finding.TimesSeen, finding.EvidenceCount, finding.LastEventID, finding.MergedIntoFingerprint})
	}
	sort.Slice(result.topics, func(i, j int) bool { return result.topics[i].key < result.topics[j].key })
	sort.Slice(result.findings, func(i, j int) bool { return result.findings[i].fingerprint < result.findings[j].fingerprint })
	return result
}

func evalDiff(want, got any) string {
	if reflect.DeepEqual(want, got) {
		return ""
	}
	return fmt.Sprintf("want: %+v\ngot:  %+v", want, got)
}

func memoryEvalScenarios() []evalScenario {
	return []evalScenario{
		{name: "ADD", events: []evalEventCase{evalEvent(101, 1, 101, "retry-boundary", OperationAdd, "重试边界不完整", "回答未说明重复请求的处理", "medium", 1011)}, want: findings(evalFinding{"retry-boundary", SubjectFinding, "idempotency", "重试边界不完整", "回答未说明重复请求的处理", "medium", StatusActive, nil, .8, 1, 1, 101, ""}), wantStatus: status(101, "effective")},
		{name: "UPDATE alias", events: []evalEventCase{
			evalEventWithCandidates(201, 1, 201, []Candidate{evalFindingCandidate(201, OperationAdd, "retry-boundary", "重试边界不完整", "回答未说明重复请求的处理", "medium", 2011, []string{"重复请求边界"})}),
			evalEvent(202, 2, 202, "重复请求边界", OperationUpdate, "重试边界已补充", "回答补充了幂等键处理", "low", 2021),
		}, want: findings(evalFinding{"retry-boundary", SubjectFinding, "idempotency", "重试边界已补充", "回答补充了幂等键处理", "low", StatusActive, []string{"重复请求边界"}, .8, 2, 2, 202, ""}), wantStatus: status(201, "effective", 202, "effective")},
		{name: "IMPROVE", events: []evalEventCase{
			evalEvent(301, 1, 301, "error-contract", OperationAdd, "错误契约不完整", "未覆盖错误响应字段", "medium", 3011), evalEvent(302, 2, 302, "error-contract", OperationImprove, "错误契约已补充", "回答覆盖错误码和客户端处理", "low", 3021),
		}, want: findings(evalFinding{"error-contract", SubjectFinding, "idempotency", "错误契约已补充", "回答覆盖错误码和客户端处理", "low", StatusImproved, nil, .8, 2, 2, 302, ""}), wantStatus: status(301, "effective", 302, "effective")},
		{name: "REGRESSION", events: []evalEventCase{
			evalEvent(401, 1, 401, "negative-case", OperationAdd, "缺少负向用例", "未验证失败分支", "medium", 4011), evalEvent(402, 2, 402, "negative-case", OperationRegression, "再次缺少负向用例", "仍未验证失败分支", "high", 4021),
		}, want: findings(evalFinding{"negative-case", SubjectFinding, "idempotency", "再次缺少负向用例", "仍未验证失败分支", "high", StatusRegressed, nil, .8, 2, 2, 402, ""}), wantStatus: status(401, "effective", 402, "effective")},
		{name: "NOOP", events: []evalEventCase{evalEvent(501, 1, 501, "insufficient-signal", OperationNoop, "证据不足", "本次证据不足以改变画像", "low", 5011)}, wantStatus: status(501, "effective")},
		{name: "same review dedupe", events: []evalEventCase{{id: 601, sequence: 1, reviewID: 601, eventType: EventReviewApply, hash: evalHash(601), candidates: []Candidate{
			evalFindingCandidate(601, OperationAdd, "duplicate-write", "重复写入风险", "未说明唯一约束", "medium", 6011, nil), evalFindingCandidate(601, OperationUpdate, "duplicate-write", "重复写入风险", "未说明唯一约束", "medium", 6012, nil),
		}}}, want: findings(evalFinding{"duplicate-write", SubjectFinding, "idempotency", "重复写入风险", "未说明唯一约束", "medium", StatusActive, nil, .8, 1, 2, 601, ""}), wantStatus: status(601, "effective")},
		{name: "similar different findings", events: []evalEventCase{{id: 701, sequence: 1, reviewID: 701, eventType: EventReviewApply, hash: evalHash(701), candidates: []Candidate{
			evalFindingCandidate(701, OperationAdd, "missing-timeout", "超时策略未说明", "没有说明超时处理", "medium", 7011, nil), evalFindingCandidate(701, OperationAdd, "missing-retry", "重试策略未说明", "没有说明失败重试", "medium", 7012, nil),
		}}}, want: findings(evalFinding{"missing-retry", SubjectFinding, "idempotency", "重试策略未说明", "没有说明失败重试", "medium", StatusActive, nil, .8, 1, 1, 701, ""}, evalFinding{"missing-timeout", SubjectFinding, "idempotency", "超时策略未说明", "没有说明超时处理", "medium", StatusActive, nil, .8, 1, 1, 701, ""}), wantStatus: status(701, "effective")},
		{name: "delete recompute", events: []evalEventCase{
			evalEvent(801, 1, 801, "deleted-fact", OperationAdd, "待删除事实", "来自将删除的复盘", "low", 8011), evalEvent(802, 2, 802, "kept-fact", OperationAdd, "保留事实", "来自另一场复盘", "low", 8021), {id: 803, sequence: 3, reviewID: 801, eventType: EventReviewDelete, hash: evalHash(803), invalidates: []uint64{801}},
		}, want: findings(evalFinding{"kept-fact", SubjectFinding, "idempotency", "保留事实", "来自另一场复盘", "low", StatusActive, nil, .8, 1, 1, 802, ""}), wantStatus: status(801, "invalidated", 802, "effective", 803, "effective")},
		{name: "replacement", events: []evalEventCase{
			evalEvent(901, 1, 901, "old-fact", OperationAdd, "旧分析事实", "旧版观察", "medium", 9011), {id: 902, sequence: 2, reviewID: 901, eventType: EventReviewReplace, hash: evalHash(902), supersedes: []uint64{901}, candidates: []Candidate{evalFindingCandidate(901, OperationAdd, "new-fact", "新分析事实", "替代分析观察", "low", 9012, nil)}},
		}, want: findings(evalFinding{"new-fact", SubjectFinding, "idempotency", "新分析事实", "替代分析观察", "low", StatusActive, nil, .8, 1, 1, 902, ""}), wantStatus: status(901, "superseded", 902, "effective")},
		{name: "retry idempotency", retry: &evalRetryCase{event: evalEvent(1001, 1, 1001, "retry-safe", OperationAdd, "重试安全写入", "重复请求不会重复写入", "low", 10011), changedObservation: "同一幂等键的不同 payload 应冲突", wantReplayed: true, wantConflict: true}, want: findings(evalFinding{"retry-safe", SubjectFinding, "idempotency", "重试安全写入", "重复请求不会重复写入", "low", StatusActive, nil, .8, 1, 1, 1001, ""}), wantStatus: status(1001, "effective")},
		{name: "manual MERGE", events: []evalEventCase{evalEvent(1101, 1, 1101, "duplicate-write", OperationAdd, "重复写入风险", "来源事实观察", "medium", 11011), evalEvent(1102, 2, 1102, "idempotent-write", OperationAdd, "幂等写入风险", "目标事实观察", "medium", 11021)}, corrections: []CorrectionEvent{{CorrectionEventID: 1103, OwnerID: 7, OwnerSequence: 3, CorrectionType: CorrectionMerge, TargetType: SubjectFinding, TargetKey: "duplicate-write", MergeTargetFingerprint: "idempotent-write", Reason: "两个脱敏事实表达的是同一问题"}}, want: findings(evalFinding{"duplicate-write", SubjectFinding, "idempotency", "重复写入风险", "来源事实观察", "medium", StatusMerged, nil, .8, 1, 1, 1101, "idempotent-write"}, evalFinding{"idempotent-write", SubjectFinding, "idempotency", "幂等写入风险", "目标事实观察", "medium", StatusActive, nil, .8, 2, 2, 1102, ""}), wantStatus: status(1101, "effective", 1102, "effective")},
	}
}

func evalEvent(id, sequence, reviewID uint64, fingerprint, operation, title, observation, severity string, questionID uint64) evalEventCase {
	return evalEventWithCandidates(id, sequence, reviewID, []Candidate{evalFindingCandidate(reviewID, operation, fingerprint, title, observation, severity, questionID, nil)})
}
func evalEventWithCandidates(id, sequence, reviewID uint64, candidates []Candidate) evalEventCase {
	return evalEventCase{id: id, sequence: sequence, reviewID: reviewID, eventType: EventReviewApply, hash: evalHash(id), candidates: candidates}
}
func evalFindingCandidate(reviewID uint64, operation, fingerprint, title, observation, severity string, questionID uint64, aliases []string) Candidate {
	return Candidate{CandidateID: fmt.Sprintf("candidate-%d-%s", questionID, operation), Operation: operation, SubjectType: SubjectFinding, TopicKey: "idempotency", TopicLabel: "幂等性", CanonicalFingerprint: fingerprint, Title: title, Observation: observation, Aliases: aliases, Confidence: .8, Severity: severity, Evidence: []Evidence{{QuestionID: questionID, CitationKey: fmt.Sprintf("answer:question:%d", questionID), EvidenceType: "answer", Quote: observation}}, SourceReviewID: reviewID}
}
func evalHash(id uint64) string                     { return strings.Repeat(strconv.FormatUint(id%16, 16), 64) }
func findings(values ...evalFinding) evalProjection { return evalProjection{findings: values} }
func status(values ...any) map[uint64]string {
	result := map[uint64]string{}
	for i := 0; i < len(values); i += 2 {
		var key uint64
		switch value := values[i].(type) {
		case uint64:
			key = value
		case int:
			key = uint64(value)
		default:
			panic(fmt.Sprintf("unsupported status key type %T", values[i]))
		}
		result[key] = values[i+1].(string)
	}
	return result
}
