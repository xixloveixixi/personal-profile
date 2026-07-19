"""Structured contracts for the private interview review analyze run."""

from __future__ import annotations

from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field


class InterviewAnalysisModel(BaseModel):
    """Reject undeclared fields so scoring and untrusted metadata cannot leak in."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)


class InterviewAnalyzeQuestionInput(InterviewAnalysisModel):
    question_id: int = Field(alias="questionId")
    sort_order: int = Field(alias="sortOrder")
    question: str
    answer: str


class InterviewResumeSummaryPayload(InterviewAnalysisModel):
    skills: List[str] = Field(default_factory=list)
    experiences: List[Dict[str, Any]] = Field(default_factory=list)
    projects: List[Dict[str, Any]] = Field(default_factory=list)


class InterviewAnalyzeRequest(InterviewAnalysisModel):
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


class InterviewReportPayload(InterviewAnalysisModel):
    overall_summary: str = Field(alias="overallSummary")
    strengths: List[InterviewReportBullet] = Field(default_factory=list)
    risks: List[InterviewReportBullet] = Field(default_factory=list)
    action_suggestion_ids: List[int] = Field(default_factory=list, alias="actionSuggestionIds")


PersonalEvidenceStatus = Literal["supported", "conflict", "missing"]


class InterviewQuestionAnalysisPayload(InterviewAnalysisModel):
    summary: str
    findings: List[str] = Field(default_factory=list)
    improvement_framework: List[str] = Field(default_factory=list, alias="improvementFramework")
    key_points: List[str] = Field(default_factory=list, alias="keyPoints")
    evidence_citation_keys: List[str] = Field(default_factory=list, alias="evidenceCitationKeys")
    personal_evidence_status: PersonalEvidenceStatus = Field(alias="personalEvidenceStatus")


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
    suggestion_type: Literal["weakness", "plan_update"] = Field(alias="suggestionType")
    title: str
    description: str
    payload: Dict[str, Any] = Field(default_factory=dict)


class InterviewAnalyzeResponse(InterviewAnalysisModel):
    run_id: str = Field(alias="runId")
    knowledge_status: Literal["fresh", "cached", "unavailable"] = Field(alias="knowledgeStatus")
    knowledge_snapshot_at: Optional[str] = Field(default=None, alias="knowledgeSnapshotAt")
    analysis_version: str = Field(alias="analysisVersion")
    report: InterviewReportPayload
    questions: List[InterviewAnalyzeQuestionResult]
    citations: List[InterviewAnalysisCitation] = Field(default_factory=list)
    suggestions: List[InterviewAnalysisSuggestion] = Field(default_factory=list)


class InterviewReferenceAnswerRequest(InterviewAnalysisModel):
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
