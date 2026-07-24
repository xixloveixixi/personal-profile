"""Structured contracts for the private interview review analyze run."""

from __future__ import annotations

from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, model_validator


class InterviewAnalysisModel(BaseModel):
    """Reject undeclared fields so scoring and untrusted metadata cannot leak in."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)


class InterviewRetrievalTraceSource(InterviewAnalysisModel):
    """Redacted source-level retrieval counters safe for persisted traces."""

    hit_count: int = Field(default=0, alias="hitCount", ge=0)
    no_match_count: int = Field(default=0, alias="noMatchCount", ge=0)
    unavailable_count: int = Field(default=0, alias="unavailableCount", ge=0)
    selected_count: int = Field(default=0, alias="selectedCount", ge=0)


class InterviewRunTraceSummary(InterviewAnalysisModel):
    question_count: int = Field(default=0, alias="questionCount", ge=0)
    hit_count: int = Field(default=0, alias="hitCount", ge=0)
    no_match_count: int = Field(default=0, alias="noMatchCount", ge=0)
    unavailable_count: int = Field(default=0, alias="unavailableCount", ge=0)
    citation_count: int = Field(default=0, alias="citationCount", ge=0)
    phase: str = ""
    llm_calls: int = Field(default=0, alias="llmCalls", ge=0)
    tokens_used: Optional[int] = Field(default=None, alias="tokensUsed", ge=0)
    duration_ms: int = Field(default=0, alias="durationMs", ge=0)
    prompt_version: str = Field(default="", alias="promptVersion")
    query_version: str = Field(default="", alias="queryVersion")
    rerank_status: Literal["used", "not_needed", "fallback_deterministic"] = Field(
        default="not_needed",
        alias="rerankStatus",
    )
    notion: InterviewRetrievalTraceSource = Field(default_factory=InterviewRetrievalTraceSource)
    resume: InterviewRetrievalTraceSource = Field(default_factory=InterviewRetrievalTraceSource)


class InterviewAnalyzeQuestionInput(InterviewAnalysisModel):
    question_id: int = Field(alias="questionId")
    sort_order: int = Field(alias="sortOrder")
    question: str
    answer: str
    question_type: Literal[
        "project_experience",
        "internship_experience",
        "general_technical",
        "mixed",
    ] = Field(default="general_technical", alias="questionType")
    question_type_source: Literal["model", "user"] = Field(default="model", alias="questionTypeSource")


class InterviewResumeSummaryPayload(InterviewAnalysisModel):
    skills: List[str] = Field(default_factory=list)
    experiences: List[Dict[str, Any]] = Field(default_factory=list)
    projects: List[Dict[str, Any]] = Field(default_factory=list)


class InterviewAnalyzeRequest(InterviewAnalysisModel):
    run_id: Optional[str] = Field(default=None, alias="runId", max_length=96)
    owner_id: int = Field(alias="ownerId")
    review_id: int = Field(alias="reviewId")
    title: str
    company: str
    position: str
    interview_round: str = Field(alias="interviewRound")
    interview_date: Optional[str] = Field(default=None, alias="interviewDate")
    jd_summary: Optional[str] = Field(default=None, alias="jdSummary")
    resume_summary: Optional[InterviewResumeSummaryPayload] = Field(default=None, alias="resumeSummary")
    questions: List[InterviewAnalyzeQuestionInput]


class InterviewReportBullet(InterviewAnalysisModel):
    title: str
    description: str
    citation_keys: List[str] = Field(default_factory=list, alias="citationKeys")


class InterviewFinding(InterviewAnalysisModel):
    fingerprint: str = Field(min_length=1, max_length=128)
    title: str = Field(min_length=1, max_length=128)
    observation: str = Field(min_length=1)
    evidence_question_ids: List[int] = Field(default_factory=list, alias="evidenceQuestionIds")
    evidence_citation_keys: List[str] = Field(default_factory=list, alias="evidenceCitationKeys")
    status: Literal["candidate"] = "candidate"


class InterviewReportPayload(InterviewAnalysisModel):
    average_score: float = Field(default=0, alias="averageScore", ge=0, le=10)
    overall_summary: str = Field(alias="overallSummary")
    report_markdown: str = Field(default="", alias="reportMarkdown")
    expression_habits: List[str] = Field(default_factory=list, alias="expressionHabits")
    thinking_strengths: List[str] = Field(default_factory=list, alias="thinkingStrengths")
    thinking_weaknesses: List[str] = Field(default_factory=list, alias="thinkingWeaknesses")
    historical_progress: List[str] = Field(default_factory=list, alias="historicalProgress")
    persistent_problems: List[str] = Field(default_factory=list, alias="persistentProblems")
    new_findings: List[str] = Field(default_factory=list, alias="newFindings")
    findings: List[InterviewFinding] = Field(default_factory=list)
    strengths: List[InterviewReportBullet] = Field(default_factory=list)
    risks: List[InterviewReportBullet] = Field(default_factory=list)
    action_suggestion_ids: List[int] = Field(default_factory=list, alias="actionSuggestionIds")


PersonalEvidenceStatus = Literal["supported", "conflict", "missing"]
RetrievalStatus = Literal["hit", "no_match", "unavailable"]
EvidenceUsage = Literal["used", "discarded", "not_applicable"]


class InterviewQuestionAnalysisPayload(InterviewAnalysisModel):
    score: float = Field(default=0, ge=0, le=10)
    score_rationale: str = Field(default="", alias="scoreRationale")
    answer_evidence: List[str] = Field(default_factory=list, alias="answerEvidence")
    understanding: str = ""
    strengths: List[str] = Field(default_factory=list)
    weaknesses: List[str] = Field(default_factory=list)
    improvement_advice: List[str] = Field(default_factory=list, alias="improvementAdvice")
    missing_key_points: List[str] = Field(default_factory=list, alias="missingKeyPoints")
    summary: str
    findings: List[str] = Field(default_factory=list)
    improvement_framework: List[str] = Field(default_factory=list, alias="improvementFramework")
    key_points: List[str] = Field(default_factory=list, alias="keyPoints")
    evidence_citation_keys: List[str] = Field(default_factory=list, alias="evidenceCitationKeys")
    personal_evidence_status: PersonalEvidenceStatus = Field(alias="personalEvidenceStatus")
    question_type: Literal[
        "project_experience",
        "internship_experience",
        "general_technical",
        "mixed",
    ] = Field(default="general_technical", alias="questionType")
    question_type_source: Literal["model", "user"] = Field(default="model", alias="questionTypeSource")
    retrieval_status: RetrievalStatus = Field(default="no_match", alias="retrievalStatus")
    evidence_usage: EvidenceUsage = Field(default="not_applicable", alias="evidenceUsage")

    @model_validator(mode="after")
    def validate_required_scoring_fields(self) -> "InterviewQuestionAnalysisPayload":
        if not self.score_rationale.strip():
            raise ValueError("scoreRationale must not be empty")
        if not self.understanding.strip():
            raise ValueError("understanding must not be empty")
        if self.question_type == "general_technical":
            if self.evidence_usage != "discarded":
                raise ValueError("general_technical personal evidence must be discarded")
            if any(key.startswith(("resume:", "notion:")) for key in self.evidence_citation_keys):
                raise ValueError("general_technical personal citations are forbidden")
        return self


class InterviewAnalyzeQuestionResult(InterviewAnalysisModel):
    question_id: int = Field(alias="questionId")
    analysis: InterviewQuestionAnalysisPayload


CitationSourceType = Literal["answer", "resume", "notion", "ai_general"]


class InterviewAnalysisCitation(InterviewAnalysisModel):
    source_key: str = Field(alias="sourceKey")
    source_type: CitationSourceType = Field(alias="sourceType")
    source_title: str = Field(alias="sourceTitle")
    source_url: Optional[str] = Field(default=None, alias="sourceUrl")
    notion_page_id: Optional[str] = Field(default=None, alias="notionPageId")
    source_last_edited_at: Optional[str] = Field(default=None, alias="sourceLastEditedAt")
    content_hash: Optional[str] = Field(default=None, alias="contentHash")


class InterviewAnalysisSuggestion(InterviewAnalysisModel):
    suggestion_type: Literal["goal_update", "plan_update"] = Field(alias="suggestionType")
    finding_fingerprint: str = Field(default="", alias="findingFingerprint")
    title: str
    description: str
    reason: str = ""
    evidence_question_ids: List[int] = Field(default_factory=list, alias="evidenceQuestionIds")
    evidence_citation_keys: List[str] = Field(default_factory=list, alias="evidenceCitationKeys")
    payload: Dict[str, Any] = Field(default_factory=dict)


MemoryCandidateOperation = Literal["ADD", "UPDATE", "IMPROVE", "REGRESSION", "NOOP"]
MemoryCandidateSubjectType = Literal[
    "topic_mastery",
    "finding",
    "strength",
    "behavior_signal",
    "communication_pattern",
    "thinking_pattern",
]
MemoryCandidateEvidenceType = Literal["answer", "resume", "notion", "ai_general"]
MemoryCandidateSeverity = Literal["none", "low", "medium", "high"]


class InterviewMemoryEvidence(InterviewAnalysisModel):
    question_id: int = Field(alias="questionId", gt=0)
    citation_key: str = Field(alias="citationKey", min_length=1)
    evidence_type: MemoryCandidateEvidenceType = Field(alias="evidenceType")
    quote: str = Field(min_length=1, max_length=500)


class InterviewMemoryCandidate(InterviewAnalysisModel):
    candidate_id: str = Field(alias="candidateId", min_length=1, max_length=64)
    operation: MemoryCandidateOperation
    subject_type: MemoryCandidateSubjectType = Field(alias="subjectType")
    topic_key: str = Field(
        alias="topicKey",
        min_length=1,
        max_length=128,
        pattern=r"^[a-z0-9][a-z0-9._-]*$",
    )
    topic_label: str = Field(alias="topicLabel", min_length=1, max_length=128)
    canonical_fingerprint: str = Field(default="", alias="canonicalFingerprint", max_length=128)
    title: str = Field(default="", max_length=160)
    observation: str = Field(min_length=1, max_length=1000)
    aliases: List[str] = Field(default_factory=list, max_length=8)
    mastery_delta: float = Field(default=0, alias="masteryDelta", ge=-5, le=10)
    confidence: float = Field(ge=0, le=1)
    severity: MemoryCandidateSeverity = "none"
    evidence: List[InterviewMemoryEvidence] = Field(default_factory=list, max_length=8)
    source_review_id: int = Field(alias="sourceReviewId", gt=0)

    @model_validator(mode="after")
    def validate_contract_rules(self) -> "InterviewMemoryCandidate":
        if any(len(alias) < 1 or len(alias) > 128 for alias in self.aliases):
            raise ValueError("memory candidate aliases must be 1-128 characters")
        if self.mastery_delta is not None:
            decimal_places = len(format(self.mastery_delta, "f").partition(".")[2].rstrip("0"))
            if decimal_places > 2:
                raise ValueError("masteryDelta must have at most two decimal places")

        is_topic_mastery = self.subject_type == "topic_mastery"
        if is_topic_mastery:
            if self.severity != "none":
                raise ValueError("topic_mastery severity must be none")
        else:
            if not self.canonical_fingerprint:
                raise ValueError("non-topic memory candidates require canonicalFingerprint")
            if not self.title or self.operation == "NOOP":
                if not self.title:
                    raise ValueError("memory candidate title is required")
            if self.mastery_delta is not None:
                raise ValueError("only topic_mastery may specify masteryDelta")
            if self.subject_type == "finding":
                if self.severity not in {"low", "medium", "high"}:
                    raise ValueError("finding severity must be low, medium, or high")
            elif self.severity != "none":
                raise ValueError("non-finding memory candidate severity must be none")

        if self.operation == "IMPROVE" and self.subject_type == "topic_mastery" and self.mastery_delta <= 0:
            raise ValueError("IMPROVE topic_mastery requires a positive masteryDelta")
        if self.operation == "REGRESSION" and self.subject_type == "topic_mastery" and self.mastery_delta >= 0:
            raise ValueError("REGRESSION topic_mastery requires a negative masteryDelta")
        if self.operation == "NOOP" and self.mastery_delta != 0:
            raise ValueError("NOOP masteryDelta must be zero")
        if not self.evidence:
            raise ValueError("memory candidates require at least one evidence item")
        return self


class InterviewAnalyzeResponse(InterviewAnalysisModel):
    run_id: str = Field(alias="runId")
    knowledge_status: Literal["fresh", "cached", "unavailable"] = Field(alias="knowledgeStatus")
    knowledge_snapshot_at: Optional[str] = Field(default=None, alias="knowledgeSnapshotAt")
    analysis_version: str = Field(alias="analysisVersion")
    report: InterviewReportPayload
    questions: List[InterviewAnalyzeQuestionResult]
    citations: List[InterviewAnalysisCitation] = Field(default_factory=list)
    suggestions: List[InterviewAnalysisSuggestion] = Field(default_factory=list)
    memory_candidates: List[InterviewMemoryCandidate] = Field(
        default_factory=list,
        alias="memoryCandidates",
        max_length=32,
    )
    trace: InterviewRunTraceSummary = Field(default_factory=InterviewRunTraceSummary)

    @model_validator(mode="after")
    def validate_citation_references(self) -> "InterviewAnalyzeResponse":
        """Require every referenced source to be present in server-owned citations."""

        citation_keys = [citation.source_key for citation in self.citations]
        if len(citation_keys) != len(set(citation_keys)):
            raise ValueError("citations must not contain duplicate source keys")

        allowed = set(citation_keys)
        referenced: list[str] = []
        for question in self.questions:
            referenced.extend(question.analysis.evidence_citation_keys)
        for bullet in [*self.report.strengths, *self.report.risks]:
            referenced.extend(bullet.citation_keys)
        for finding in self.report.findings:
            referenced.extend(finding.evidence_citation_keys)
        for suggestion in self.suggestions:
            referenced.extend(suggestion.evidence_citation_keys)
        for candidate in self.memory_candidates:
            referenced.extend(evidence.citation_key for evidence in candidate.evidence)

        unknown = sorted(set(referenced) - allowed)
        if unknown:
            raise ValueError(f"citation references are outside the response allowlist: {unknown}")
        return self


class InterviewReferenceAnswerRequest(InterviewAnalysisModel):
    run_id: Optional[str] = Field(default=None, alias="runId", max_length=96)
    owner_id: int = Field(alias="ownerId", gt=0)
    review_id: int = Field(alias="reviewId", gt=0)
    question_id: int = Field(alias="questionId", gt=0)
    title: str = Field(min_length=1)
    company: str = ""
    position: str = ""
    interview_round: str = Field(default="", alias="interviewRound")
    interview_date: Optional[str] = Field(default=None, alias="interviewDate")
    jd_summary: Optional[str] = Field(default=None, alias="jdSummary")
    resume_summary: Optional[InterviewResumeSummaryPayload] = Field(default=None, alias="resumeSummary")
    question: str = Field(min_length=1)
    answer: str = Field(min_length=1)


class InterviewReferenceAnswerResponse(InterviewAnalysisModel):
    run_id: str = Field(alias="runId", min_length=1)
    question_id: int = Field(alias="questionId", gt=0)
    reference_answer: str = Field(alias="referenceAnswer", min_length=1)
    generated_at: str = Field(alias="generatedAt", min_length=1)
    citations: List[InterviewAnalysisCitation] = Field(default_factory=list)
    trace: InterviewRunTraceSummary = Field(default_factory=InterviewRunTraceSummary)
