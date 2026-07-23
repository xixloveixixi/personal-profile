// Package memory contains the persistence-free cross-review memory update engine.
package memory

import (
	"bytes"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"math"
	"sort"
	"strconv"
	"strings"
	"time"
	"unicode"
)

const (
	MaxCandidates         = 32
	MaxEvidencePerFact    = 8
	MaxAliases            = 8
	DefaultMasteryScore   = 50.0
	OperationAdd          = "ADD"
	OperationUpdate       = "UPDATE"
	OperationImprove      = "IMPROVE"
	OperationRegression   = "REGRESSION"
	OperationNoop         = "NOOP"
	SubjectTopic          = "topic_mastery"
	SubjectFinding        = "finding"
	SubjectStrength       = "strength"
	SubjectBehavior       = "behavior_signal"
	SubjectCommunication  = "communication_pattern"
	SubjectThinking       = "thinking_pattern"
	EventReviewApply      = "REVIEW_APPLY"
	EventReviewReplace    = "REVIEW_REPLACE"
	EventReviewDelete     = "REVIEW_DELETE"
	CorrectionMarkInvalid = "MARK_INVALID"
	CorrectionArchive     = "ARCHIVE"
	CorrectionMerge       = "MERGE"
	CorrectionRestore     = "RESTORE"
	StatusActive          = "active"
	StatusImproved        = "improved"
	StatusRegressed       = "regressed"
	StatusArchived        = "archived"
	StatusInvalid         = "invalid"
	StatusMerged          = "merged"
)

var (
	ErrInvalidEventIdentity = errors.New("invalid memory event identity")
	ErrIdempotencyConflict  = errors.New("memory event idempotency conflict")
	ErrInvalidEvent         = errors.New("invalid memory event")
)

type Evidence struct {
	QuestionID   uint64 `json:"questionId"`
	CitationKey  string `json:"citationKey"`
	EvidenceType string `json:"evidenceType"`
	Quote        string `json:"quote"`
}

type Candidate struct {
	CandidateID          string     `json:"candidateId"`
	Operation            string     `json:"operation"`
	SubjectType          string     `json:"subjectType"`
	TopicKey             string     `json:"topicKey"`
	TopicLabel           string     `json:"topicLabel"`
	CanonicalFingerprint string     `json:"canonicalFingerprint"`
	Title                string     `json:"title"`
	Observation          string     `json:"observation"`
	Aliases              []string   `json:"aliases"`
	MasteryDelta         float64    `json:"masteryDelta"`
	Confidence           float64    `json:"confidence"`
	Severity             string     `json:"severity"`
	Evidence             []Evidence `json:"evidence"`
	SourceReviewID       uint64     `json:"sourceReviewId"`
}

type ValidationContext struct {
	ReviewID                  uint64
	QuestionOwnership         map[uint64]bool
	CitationAllowlist         map[string]bool
	CitationQuestionOwnership map[string]map[uint64]bool
}

type Rejection struct {
	CandidateID   string
	Index         int
	Code, Message string
}
type ValidationResult struct {
	Accepted       []Candidate
	Rejected       []Rejection
	CandidateCount int
}

// DecodeCandidates is the strict JSON boundary for a future agent adapter.
func DecodeCandidates(data []byte) ([]Candidate, error) {
	decoder := json.NewDecoder(bytes.NewReader(data))
	decoder.DisallowUnknownFields()
	var candidates []Candidate
	if err := decoder.Decode(&candidates); err != nil {
		return nil, err
	}
	var extra any
	if err := decoder.Decode(&extra); err != io.EOF {
		if err == nil {
			return nil, errors.New("candidate JSON contains more than one value")
		}
		return nil, err
	}
	return candidates, nil
}

// ValidateAndNormalizeCandidates rejects only the offending candidate. Equal
// facts within one review are merged, so one review contributes one sighting.
func ValidateAndNormalizeCandidates(candidates []Candidate, ctx ValidationContext) ValidationResult {
	result := ValidationResult{Accepted: []Candidate{}, Rejected: []Rejection{}, CandidateCount: len(candidates)}
	acceptedByKey := map[string]int{}
	for index, raw := range candidates {
		if index >= MaxCandidates {
			result.Rejected = append(result.Rejected, Rejection{CandidateID: strings.TrimSpace(raw.CandidateID), Index: index, Code: "too_many_candidates", Message: "candidate count exceeds 32"})
			continue
		}
		candidate, code, message := normalizeCandidate(raw, ctx)
		if code != "" {
			result.Rejected = append(result.Rejected, Rejection{CandidateID: strings.TrimSpace(raw.CandidateID), Index: index, Code: code, Message: message})
			continue
		}
		key := candidateKey(candidate)
		if previous, ok := acceptedByKey[key]; ok {
			result.Accepted[previous] = mergeCandidate(result.Accepted[previous], candidate)
			continue
		}
		acceptedByKey[key] = len(result.Accepted)
		result.Accepted = append(result.Accepted, candidate)
	}
	return result
}

func normalizeCandidate(raw Candidate, ctx ValidationContext) (Candidate, string, string) {
	c := raw
	c.CandidateID = strings.TrimSpace(c.CandidateID)
	c.Operation = strings.ToUpper(strings.TrimSpace(c.Operation))
	c.SubjectType = strings.ToLower(strings.TrimSpace(c.SubjectType))
	c.TopicKey = strings.ToLower(strings.TrimSpace(c.TopicKey))
	c.TopicLabel = strings.TrimSpace(c.TopicLabel)
	c.CanonicalFingerprint = normalizeKey(c.CanonicalFingerprint)
	c.Title = strings.TrimSpace(c.Title)
	c.Observation = strings.TrimSpace(c.Observation)
	c.Severity = strings.ToLower(strings.TrimSpace(c.Severity))
	c.Aliases = normalizeAliases(c.Aliases)
	if c.CandidateID == "" || runeLen(c.CandidateID) > 64 {
		return c, "candidate_id_invalid", "candidateId must contain 1-64 characters"
	}
	if !validOperation(c.Operation) {
		return c, "operation_invalid", "operation is not supported"
	}
	if !validSubject(c.SubjectType) {
		return c, "subject_type_invalid", "subjectType is not supported"
	}
	if c.TopicKey == "" || runeLen(c.TopicKey) > 128 {
		return c, "topic_key_invalid", "topicKey must contain 1-128 characters"
	}
	if runeLen(c.TopicLabel) == 0 || runeLen(c.TopicLabel) > 128 {
		return c, "topic_label_invalid", "topicLabel must contain 1-128 characters"
	}
	if c.SubjectType != SubjectTopic && (c.CanonicalFingerprint == "" || runeLen(c.CanonicalFingerprint) > 128) {
		return c, "fingerprint_invalid", "non-topic candidates require canonicalFingerprint"
	}
	if c.SubjectType != SubjectTopic && (runeLen(c.Title) == 0 || runeLen(c.Title) > 160) {
		return c, "title_invalid", "non-topic candidates require title"
	}
	if runeLen(c.Observation) == 0 || runeLen(c.Observation) > 1000 {
		return c, "observation_invalid", "observation must contain 1-1000 characters"
	}
	if len(raw.Aliases) > MaxAliases {
		return c, "aliases_invalid", "aliases cannot contain more than 8 items"
	}
	if !finiteWithPrecision(c.MasteryDelta, 2) || c.MasteryDelta < -5 || c.MasteryDelta > 10 {
		return c, "mastery_delta_invalid", "masteryDelta must be within -5..10 with at most 2 decimals"
	}
	if !finiteWithPrecision(c.Confidence, 3) || c.Confidence < 0 || c.Confidence > 1 {
		return c, "confidence_invalid", "confidence must be within 0..1 with at most 3 decimals"
	}
	if c.SubjectType == SubjectTopic && c.Severity != "none" {
		return c, "severity_invalid", "topic mastery severity must be none"
	}
	if c.SubjectType == SubjectFinding && !validSeverity(c.Severity) {
		return c, "severity_invalid", "finding severity must be low, medium, or high"
	}
	if c.SubjectType != SubjectTopic && c.SubjectType != SubjectFinding && c.Severity != "none" {
		return c, "severity_invalid", "strength and pattern severity must be none"
	}
	if c.SubjectType != SubjectTopic && c.MasteryDelta != 0 {
		return c, "mastery_delta_not_allowed", "only topic_mastery may change masteryDelta"
	}
	if c.SubjectType == SubjectTopic && c.Operation == OperationImprove && c.MasteryDelta <= 0 {
		return c, "operation_delta_mismatch", "IMPROVE requires positive masteryDelta"
	}
	if c.SubjectType == SubjectTopic && c.Operation == OperationRegression && c.MasteryDelta >= 0 {
		return c, "operation_delta_mismatch", "REGRESSION requires negative masteryDelta"
	}
	if c.Operation == OperationNoop && c.MasteryDelta != 0 {
		return c, "operation_delta_mismatch", "NOOP requires zero masteryDelta"
	}
	if c.SourceReviewID != ctx.ReviewID {
		return c, "source_review_mismatch", "sourceReviewId must belong to current review"
	}
	if len(c.Evidence) == 0 || len(c.Evidence) > MaxEvidencePerFact {
		return c, "evidence_count_invalid", "every candidate requires 1-8 evidence items"
	}
	seen := map[string]bool{}
	for i := range c.Evidence {
		e := &c.Evidence[i]
		e.CitationKey, e.EvidenceType, e.Quote = strings.TrimSpace(e.CitationKey), strings.ToLower(strings.TrimSpace(e.EvidenceType)), strings.TrimSpace(e.Quote)
		if e.QuestionID == 0 || !ctx.QuestionOwnership[e.QuestionID] {
			return c, "question_not_owned", fmt.Sprintf("questionId %d is not an active question", e.QuestionID)
		}
		if !ctx.CitationAllowlist[e.CitationKey] {
			return c, "citation_not_allowed", "citationKey is not in the server allowlist"
		}
		if owners, scoped := ctx.CitationQuestionOwnership[e.CitationKey]; scoped && !owners[e.QuestionID] {
			return c, "citation_not_allowed", "citationKey is not allowed for this question"
		}
		if !validEvidenceType(e.EvidenceType) {
			return c, "evidence_type_invalid", "evidenceType is not supported"
		}
		if runeLen(e.Quote) == 0 || runeLen(e.Quote) > 500 {
			return c, "quote_invalid", "quote must contain 1-500 characters"
		}
		key := fmt.Sprintf("%d|%s", e.QuestionID, e.CitationKey)
		if seen[key] {
			return c, "duplicate_evidence", "questionId and citationKey must be unique per candidate"
		}
		seen[key] = true
	}
	return c, "", ""
}

func mergeCandidate(left, right Candidate) Candidate {
	if operationRank(right.Operation) > operationRank(left.Operation) {
		left.Operation = right.Operation
	}
	if math.Abs(right.MasteryDelta) > math.Abs(left.MasteryDelta) {
		left.MasteryDelta = right.MasteryDelta
	}
	if right.Confidence > left.Confidence {
		left.Confidence = right.Confidence
	}
	if left.Title == "" {
		left.Title = right.Title
	}
	if left.Observation == "" {
		left.Observation = right.Observation
	}
	left.Aliases = normalizeAliases(append(left.Aliases, right.Aliases...))
	for _, evidence := range right.Evidence {
		duplicate := false
		for _, existing := range left.Evidence {
			if existing.QuestionID == evidence.QuestionID && existing.CitationKey == evidence.CitationKey {
				duplicate = true
				break
			}
		}
		if !duplicate && len(left.Evidence) < MaxEvidencePerFact {
			left.Evidence = append(left.Evidence, evidence)
		}
	}
	return left
}

func candidateKey(c Candidate) string {
	return c.SubjectType + "|" + c.TopicKey + "|" + c.CanonicalFingerprint
}

type EvidenceSummary struct {
	ReviewID, QuestionID uint64
	CitationKey, Quote   string
}
type FindingProjection struct {
	CanonicalFingerprint, SubjectType, TopicKey, Title, Observation string
	Aliases                                                         []string
	Severity, Status                                                string
	Confidence                                                      float64
	TimesSeen, EvidenceCount                                        int
	FirstSeenAt, LastSeenAt                                         time.Time
	LastEventID                                                     uint64
	MergedIntoFingerprint                                           string
	EvidenceSummary                                                 []EvidenceSummary
}
type TopicProjection struct {
	TopicKey, TopicLabel     string
	MasteryScore, Confidence float64
	Trend, Status            string
	TimesSeen, EvidenceCount int
	FirstSeenAt, LastSeenAt  time.Time
	LastEventID              uint64
}
type Projection struct {
	Topics   map[string]TopicProjection
	Findings map[string]FindingProjection
}

// MatchFinding uses deterministic identity signals and refuses uncertain merges.
func MatchFinding(candidate Candidate, findings map[string]FindingProjection) (string, bool) {
	canonical := normalizeKey(candidate.CanonicalFingerprint)
	if canonical != "" {
		if _, ok := findings[canonical]; ok {
			return canonical, true
		}
	}
	for key, finding := range findings {
		if canonical != "" && normalizeKey(finding.CanonicalFingerprint) == canonical {
			return key, true
		}
		for _, alias := range finding.Aliases {
			if normalizeKey(alias) == canonical {
				return key, true
			}
			for _, candidateAlias := range candidate.Aliases {
				if normalizeKey(alias) == normalizeKey(candidateAlias) {
					return key, true
				}
			}
		}
	}
	// A non-empty canonical fingerprint is the stable business identity. Do
	// not merge a different fingerprint merely because the current wording is
	// identical; semantic matching belongs to a later retrieval/matching layer
	// with an explicitly evaluated threshold. Phase 2 only trusts exact keys
	// and explicit aliases.
	return "", false
}

type EventIdentity struct {
	OwnerID, ReviewID                        uint64
	NormalizedInputHash, MemorySchemaVersion string
}

func (i EventIdentity) IdempotencyKey() string {
	return fmt.Sprintf("%d:%d:%s:%s", i.OwnerID, i.ReviewID, i.NormalizedInputHash, i.MemorySchemaVersion)
}

type MemoryEvent struct {
	EventID, OwnerID, OwnerSequence, ReviewID                                  uint64
	RunID, EventType, IdempotencyKey, NormalizedInputHash, MemorySchemaVersion string
	Candidates                                                                 []Candidate
	CandidateCount, AcceptedCandidateCount, RejectedCandidateCount             int
	Rejections                                                                 []Rejection
	Noop                                                                       bool
	NoopReason                                                                 string
	SupersedesEventIDs, InvalidatesEventIDs                                    []uint64
	CreatedAt                                                                  time.Time
	PayloadHash                                                                string
}
type BuildEventInput struct {
	Identity                                EventIdentity
	EventID, OwnerSequence                  uint64
	RunID, EventType                        string
	CreatedAt                               time.Time
	Candidates                              []Candidate
	Validation                              ValidationContext
	ExistingEvents                          []MemoryEvent
	SupersedesEventIDs, InvalidatesEventIDs []uint64
}
type BuildEventResult struct {
	Event      MemoryEvent
	Validation ValidationResult
	Replayed   bool
}

func BuildEvent(input BuildEventInput) (BuildEventResult, error) {
	if err := validateIdentity(input.Identity); err != nil {
		return BuildEventResult{}, err
	}
	if input.EventID == 0 || input.OwnerSequence == 0 {
		return BuildEventResult{}, ErrInvalidEvent
	}
	if input.EventType == "" {
		input.EventType = EventReviewApply
	}
	if input.EventType != EventReviewApply && input.EventType != EventReviewReplace && input.EventType != EventReviewDelete {
		return BuildEventResult{}, ErrInvalidEvent
	}
	validation := ValidateAndNormalizeCandidates(input.Candidates, input.Validation)
	payloadHash := hashValidation(validation)
	for _, existing := range input.ExistingEvents {
		if existing.OwnerID != input.Identity.OwnerID || existing.IdempotencyKey != input.Identity.IdempotencyKey() {
			continue
		}
		if existing.PayloadHash != payloadHash || existing.EventType != input.EventType {
			return BuildEventResult{Validation: validation}, ErrIdempotencyConflict
		}
		return BuildEventResult{Event: existing, Validation: validation, Replayed: true}, nil
	}
	event := MemoryEvent{EventID: input.EventID, OwnerID: input.Identity.OwnerID, OwnerSequence: input.OwnerSequence, ReviewID: input.Identity.ReviewID, RunID: strings.TrimSpace(input.RunID), EventType: input.EventType, IdempotencyKey: input.Identity.IdempotencyKey(), NormalizedInputHash: input.Identity.NormalizedInputHash, MemorySchemaVersion: input.Identity.MemorySchemaVersion, Candidates: validation.Accepted, CandidateCount: validation.CandidateCount, AcceptedCandidateCount: len(validation.Accepted), RejectedCandidateCount: len(validation.Rejected), Rejections: validation.Rejected, SupersedesEventIDs: uniqueUint64(input.SupersedesEventIDs), InvalidatesEventIDs: uniqueUint64(input.InvalidatesEventIDs), CreatedAt: input.CreatedAt, PayloadHash: payloadHash}
	if len(validation.Accepted) == 0 {
		event.Noop, event.NoopReason = true, "no candidate passed deterministic validation"
	}
	return BuildEventResult{Event: event, Validation: validation}, nil
}

type CorrectionEvent struct {
	CorrectionEventID, OwnerID, OwnerSequence                             uint64
	CorrectionType, TargetType, TargetKey, MergeTargetFingerprint, Reason string
	ReversalOfCorrectionID                                                uint64
}
type ReplayResult struct {
	Projection       Projection
	EventStatus      map[uint64]string
	ReplayedEventIDs []uint64
}

// Replay rebuilds projections from owner_sequence ordered events.
func Replay(events []MemoryEvent, corrections []CorrectionEvent) ReplayResult {
	orderedEvents := append([]MemoryEvent(nil), events...)
	sort.SliceStable(orderedEvents, func(i, j int) bool {
		return sequenceLess(orderedEvents[i].OwnerSequence, orderedEvents[j].OwnerSequence, orderedEvents[i].EventID, orderedEvents[j].EventID)
	})
	orderedCorrections := append([]CorrectionEvent(nil), corrections...)
	sort.SliceStable(orderedCorrections, func(i, j int) bool {
		return sequenceLess(orderedCorrections[i].OwnerSequence, orderedCorrections[j].OwnerSequence, orderedCorrections[i].CorrectionEventID, orderedCorrections[j].CorrectionEventID)
	})
	status := map[uint64]string{}
	for _, event := range orderedEvents {
		status[event.EventID] = "effective"
	}
	for _, event := range orderedEvents {
		for _, id := range event.SupersedesEventIDs {
			status[id] = "superseded"
		}
		for _, id := range event.InvalidatesEventIDs {
			status[id] = "invalidated"
		}
	}
	activeCorrections := activeCorrectionIDs(orderedCorrections)
	for _, correction := range orderedCorrections {
		if !activeCorrections[correction.CorrectionEventID] || correction.CorrectionType != CorrectionMarkInvalid || correction.TargetType != "memory_event" {
			continue
		}
		if id, err := strconv.ParseUint(correction.TargetKey, 10, 64); err == nil {
			status[id] = "invalidated"
		}
	}
	projection := Projection{Topics: map[string]TopicProjection{}, Findings: map[string]FindingProjection{}}
	for _, event := range orderedEvents {
		if status[event.EventID] != "effective" || event.EventType == EventReviewDelete || event.Noop {
			continue
		}
		applyEvent(&projection, event)
	}
	for _, correction := range orderedCorrections {
		if activeCorrections[correction.CorrectionEventID] {
			applyCorrection(&projection, correction)
		}
	}
	ids := []uint64{}
	for _, event := range orderedEvents {
		if status[event.EventID] == "effective" {
			ids = append(ids, event.EventID)
		}
	}
	return ReplayResult{Projection: projection, EventStatus: status, ReplayedEventIDs: ids}
}

func applyEvent(projection *Projection, event MemoryEvent) {
	seenTopics, seenFindings := map[string]bool{}, map[string]bool{}
	grouped := map[string]Candidate{}
	for _, candidate := range event.Candidates {
		key := candidateKey(candidate)
		if old, ok := grouped[key]; ok {
			grouped[key] = mergeCandidate(old, candidate)
		} else {
			grouped[key] = candidate
		}
	}
	keys := make([]string, 0, len(grouped))
	for key := range grouped {
		keys = append(keys, key)
	}
	sort.Strings(keys)
	for _, key := range keys {
		candidate := grouped[key]
		if candidate.Operation == OperationNoop {
			continue
		}
		if candidate.SubjectType == SubjectTopic {
			applyTopic(projection, event, candidate, !seenTopics[candidate.TopicKey])
			seenTopics[candidate.TopicKey] = true
			continue
		}
		matched, exists := MatchFinding(candidate, projection.Findings)
		if !exists {
			matched = candidate.CanonicalFingerprint
		}
		applyFinding(projection, event, candidate, matched, !seenFindings[matched])
		seenFindings[matched] = true
	}
}

func applyTopic(projection *Projection, event MemoryEvent, candidate Candidate, firstInReview bool) {
	topic := projection.Topics[candidate.TopicKey]
	if topic.TopicKey == "" {
		topic = TopicProjection{TopicKey: candidate.TopicKey, TopicLabel: candidate.TopicLabel, MasteryScore: DefaultMasteryScore, Status: StatusActive, FirstSeenAt: event.CreatedAt}
	}
	if candidate.TopicLabel != "" {
		topic.TopicLabel = candidate.TopicLabel
	}
	topic.MasteryScore = clamp(topic.MasteryScore+candidate.MasteryDelta, 0, 100)
	topic.Confidence = candidate.Confidence
	if firstInReview {
		topic.TimesSeen++
	}
	topic.EvidenceCount += len(candidate.Evidence)
	topic.LastSeenAt, topic.LastEventID, topic.Status = event.CreatedAt, event.EventID, StatusActive
	if topic.TimesSeen == 1 {
		topic.Trend = "unknown"
	} else if candidate.MasteryDelta > 0 {
		topic.Trend = "improving"
	} else if candidate.MasteryDelta < 0 {
		topic.Trend = "declining"
	} else {
		topic.Trend = "stable"
	}
	projection.Topics[candidate.TopicKey] = topic
}

func applyFinding(projection *Projection, event MemoryEvent, candidate Candidate, matched string, firstInReview bool) {
	finding, exists := projection.Findings[matched]
	if !exists {
		finding = FindingProjection{CanonicalFingerprint: matched, SubjectType: candidate.SubjectType, TopicKey: candidate.TopicKey, Status: StatusActive, FirstSeenAt: event.CreatedAt}
	}
	if candidate.Title != "" {
		finding.Title = candidate.Title
	}
	if candidate.Observation != "" {
		finding.Observation = candidate.Observation
	}
	if candidate.Severity != "" {
		finding.Severity = candidate.Severity
	}
	finding.Aliases = normalizeAliases(append(finding.Aliases, candidate.Aliases...))
	if candidate.Confidence > finding.Confidence || !exists {
		finding.Confidence = candidate.Confidence
	}
	if firstInReview {
		finding.TimesSeen++
	}
	finding.EvidenceCount += len(candidate.Evidence)
	finding.LastSeenAt, finding.LastEventID = event.CreatedAt, event.EventID
	for _, evidence := range candidate.Evidence {
		if len(finding.EvidenceSummary) == MaxEvidencePerFact {
			break
		}
		finding.EvidenceSummary = append(finding.EvidenceSummary, EvidenceSummary{ReviewID: event.ReviewID, QuestionID: evidence.QuestionID, CitationKey: evidence.CitationKey, Quote: evidence.Quote})
	}
	switch candidate.Operation {
	case OperationImprove:
		finding.Status = StatusImproved
	case OperationRegression:
		finding.Status = StatusRegressed
	default:
		finding.Status = StatusActive
	}
	projection.Findings[matched] = finding
}

func applyCorrection(projection *Projection, correction CorrectionEvent) {
	switch correction.CorrectionType {
	case CorrectionMarkInvalid:
		if correction.TargetType == "finding" {
			if finding, ok := projection.Findings[correction.TargetKey]; ok {
				finding.Status = StatusInvalid
				projection.Findings[correction.TargetKey] = finding
			}
		}
		if correction.TargetType == "topic_mastery" {
			if topic, ok := projection.Topics[correction.TargetKey]; ok {
				topic.Status = StatusInvalid
				projection.Topics[correction.TargetKey] = topic
			}
		}
	case CorrectionArchive:
		if correction.TargetType == "finding" {
			if finding, ok := projection.Findings[correction.TargetKey]; ok {
				finding.Status = StatusArchived
				projection.Findings[correction.TargetKey] = finding
			}
		}
		if correction.TargetType == "topic_mastery" {
			if topic, ok := projection.Topics[correction.TargetKey]; ok {
				topic.Status = StatusArchived
				projection.Topics[correction.TargetKey] = topic
			}
		}
	case CorrectionMerge:
		if correction.TargetType != "finding" || correction.MergeTargetFingerprint == "" || correction.TargetKey == correction.MergeTargetFingerprint {
			return
		}
		source, sourceOK := projection.Findings[correction.TargetKey]
		target, targetOK := projection.Findings[correction.MergeTargetFingerprint]
		if !sourceOK || !targetOK {
			return
		}
		target.TimesSeen += source.TimesSeen
		target.EvidenceCount += source.EvidenceCount
		target.Aliases = normalizeAliases(append(target.Aliases, source.Aliases...))
		target.EvidenceSummary = append(target.EvidenceSummary, source.EvidenceSummary...)
		if len(target.EvidenceSummary) > MaxEvidencePerFact {
			target.EvidenceSummary = target.EvidenceSummary[:MaxEvidencePerFact]
		}
		projection.Findings[target.CanonicalFingerprint] = target
		source.Status, source.MergedIntoFingerprint = StatusMerged, target.CanonicalFingerprint
		projection.Findings[correction.TargetKey] = source
	}
}

func activeCorrectionIDs(corrections []CorrectionEvent) map[uint64]bool {
	active := map[uint64]bool{}
	for _, correction := range corrections {
		active[correction.CorrectionEventID] = true
	}
	for _, correction := range corrections {
		if correction.CorrectionType == CorrectionRestore && correction.ReversalOfCorrectionID != 0 {
			active[correction.ReversalOfCorrectionID] = false
		}
	}
	return active
}
func validateIdentity(identity EventIdentity) error {
	if identity.OwnerID == 0 || identity.ReviewID == 0 || identity.MemorySchemaVersion == "" || len(identity.NormalizedInputHash) != 64 {
		return ErrInvalidEventIdentity
	}
	decoded, err := hex.DecodeString(identity.NormalizedInputHash)
	if err != nil || len(decoded) != sha256.Size || identity.NormalizedInputHash != strings.ToLower(identity.NormalizedInputHash) {
		return ErrInvalidEventIdentity
	}
	return nil
}
func hashValidation(validation ValidationResult) string {
	encoded, _ := json.Marshal(validation)
	sum := sha256.Sum256(encoded)
	return hex.EncodeToString(sum[:])
}
func validOperation(value string) bool {
	return value == OperationAdd || value == OperationUpdate || value == OperationImprove || value == OperationRegression || value == OperationNoop
}
func validSubject(value string) bool {
	return value == SubjectTopic || value == SubjectFinding || value == SubjectStrength || value == SubjectBehavior || value == SubjectCommunication || value == SubjectThinking
}
func validSeverity(value string) bool { return value == "low" || value == "medium" || value == "high" }
func validEvidenceType(value string) bool {
	return value == "answer" || value == "resume" || value == "notion" || value == "ai_general"
}
func operationRank(value string) int {
	switch value {
	case OperationRegression:
		return 5
	case OperationImprove:
		return 4
	case OperationUpdate:
		return 3
	case OperationAdd:
		return 2
	default:
		return 1
	}
}
func normalizeKey(value string) string { return strings.ToLower(strings.TrimSpace(value)) }
func normalizeAliases(values []string) []string {
	seen := map[string]bool{}
	result := []string{}
	for _, value := range values {
		value = strings.TrimSpace(value)
		key := normalizeKey(value)
		if value == "" || seen[key] || runeLen(value) > 128 {
			continue
		}
		seen[key] = true
		result = append(result, value)
		if len(result) == MaxAliases {
			break
		}
	}
	return result
}
func normalizeText(value string) string {
	words := strings.FieldsFunc(strings.ToLower(strings.TrimSpace(value)), func(r rune) bool { return !unicode.IsLetter(r) && !unicode.IsNumber(r) })
	return strings.Join(words, " ")
}
func finiteWithPrecision(value float64, precision int) bool {
	if math.IsNaN(value) || math.IsInf(value, 0) {
		return false
	}
	factor := math.Pow10(precision)
	return math.Abs(value*factor-math.Round(value*factor)) < 1e-9
}
func runeLen(value string) int { return len([]rune(value)) }
func clamp(value, min, max float64) float64 {
	if value < min {
		return min
	}
	if value > max {
		return max
	}
	return value
}
func uniqueUint64(values []uint64) []uint64 {
	seen := map[uint64]bool{}
	result := []uint64{}
	for _, value := range values {
		if value != 0 && !seen[value] {
			seen[value] = true
			result = append(result, value)
		}
	}
	sort.Slice(result, func(i, j int) bool { return result[i] < result[j] })
	return result
}
func sequenceLess(a, b, idA, idB uint64) bool {
	if a != b {
		return a < b
	}
	return idA < idB
}
