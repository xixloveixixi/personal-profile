"""Pydantic models for API requests and responses."""

from typing import Optional, List, Any, Literal
from pydantic import BaseModel, Field, ConfigDict
from datetime import date


class ChatRequest(BaseModel):
    """Chat request body."""
    conversation_id: Optional[int] = None
    message: str


class GeneratePlanRequest(BaseModel):
    """Generate plan request body."""
    model_config = ConfigDict(populate_by_name=True)

    goal_id: int = Field(alias="goalId")
    preferences: Optional[str] = None


class GeneratedTask(BaseModel):
    """Generated task in plan response."""
    title: str
    description: str
    taskType: str
    estimatedMinutes: int
    sortOrder: int


class GeneratedPlan(BaseModel):
    """Generated plan response."""
    title: str
    description: str
    startDate: str
    endDate: str


class GeneratePlanResponse(BaseModel):
    """Generate plan response."""
    plan: GeneratedPlan
    tasks: List[GeneratedTask]


class Message(BaseModel):
    """Chat message."""
    id: int
    role: str
    content: str
    toolCalls: Optional[List[Any]] = None
    createdAt: str


class ChatHistoryResponse(BaseModel):
    """Chat history response."""
    messages: List[Message]
    hasMore: bool
    nextBeforeId: Optional[int] = None


InterviewQuestionType = Literal[
    "project_experience",
    "internship_experience",
    "general_technical",
    "mixed",
]
InterviewQuestionTypeSource = Literal["model", "user"]


class InterviewQuestion(BaseModel):
    question: str
    answer: str
    sortOrder: int
    questionType: InterviewQuestionType = "general_technical"
    questionTypeSource: InterviewQuestionTypeSource = "model"


class InterviewLLMQuestion(BaseModel):
    """Strict question/answer item returned by the first LLM parsing pass."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    question: str = Field(min_length=1)
    answer: str = Field(min_length=1)
    sort_order: int = Field(alias="sortOrder", ge=1)
    question_type: InterviewQuestionType = Field(default="general_technical", alias="questionType")


class InterviewLLMParsePayload(BaseModel):
    """Strict envelope for the TechSpar-style free-text parser response."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    questions: List[InterviewLLMQuestion] = Field(min_length=1)


class InterviewResumeSummary(BaseModel):
    skills: List[str] = []
    experiences: List[dict] = []
    projects: List[dict] = []


class InterviewParseResponse(BaseModel):
    questions: List[InterviewQuestion]
    jdSummary: Optional[str] = None
    resumeSummary: Optional[InterviewResumeSummary] = None
