"""Internal interview review material parsing endpoint."""

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, File, Form, Header, HTTPException, UploadFile

from app.config import get_settings
from app.models.interview_analysis import (
    InterviewAnalyzeRequest,
    InterviewAnalyzeResponse,
    InterviewReferenceAnswerRequest,
    InterviewReferenceAnswerResponse,
)
from app.models.schemas import InterviewParseResponse, InterviewQuestion
from app.services.interview_analyzer import analyze_interview_review, generate_reference_answer
from app.services.interview_parser import InterviewParserError, parse_interview_material
from app.services.resume_processor import MAX_RESUME_SIZE, ResumeProcessorError
from app.services.resume_store import ResumeStore, ResumeStoreError

router = APIRouter()
_resume_store: ResumeStore | None = None


def _get_resume_store() -> ResumeStore:
    global _resume_store
    if _resume_store is None:
        _resume_store = ResumeStore.from_settings()
    return _resume_store


def _summarize_jd(value: Optional[str]) -> Optional[str]:
    if not value or not value.strip():
        return None
    lines = [line.strip() for line in value.splitlines() if line.strip()]
    return "\n".join(lines[:12])[:2000]


@router.post("/internal/interview-reviews/parse", response_model=InterviewParseResponse)
async def parse_interview_review_materials(
    qaDocument: UploadFile = File(...),
    jdText: Optional[str] = Form(None),
    x_internal_service_token: str = Header(default="", alias="X-Internal-Service-Token"),
):
    settings = get_settings()
    if x_internal_service_token != settings.internal_service_token:
        raise HTTPException(status_code=401, detail="Invalid internal service token")

    try:
        qa_data = await qaDocument.read()
        parsed = parse_interview_material(qa_data, qaDocument.filename or "qa.txt", qaDocument.content_type)
        return InterviewParseResponse(
            questions=[InterviewQuestion(**question) for question in parsed["questions"]],
            jdSummary=_summarize_jd(jdText),
            resumeSummary=None,
        )
    except InterviewParserError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        await qaDocument.close()


@router.post("/internal/interview-reviews/analyze", response_model=InterviewAnalyzeResponse)
async def analyze_interview_review_materials(
    request: InterviewAnalyzeRequest,
    x_internal_service_token: str = Header(default="", alias="X-Internal-Service-Token"),
):
    settings = get_settings()
    if x_internal_service_token != settings.internal_service_token:
        raise HTTPException(status_code=401, detail="Invalid internal service token")
    if request.owner_id <= 0 or request.review_id <= 0:
        raise HTTPException(status_code=400, detail="ownerId and reviewId must be positive")
    if not request.questions:
        raise HTTPException(status_code=400, detail="questions must not be empty")

    try:
        return analyze_interview_review(request)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post(
    "/internal/interview-reviews/reference-answer",
    response_model=InterviewReferenceAnswerResponse,
)
async def generate_interview_reference_answer(
    request: InterviewReferenceAnswerRequest,
    x_internal_service_token: str = Header(default="", alias="X-Internal-Service-Token"),
):
    settings = get_settings()
    if x_internal_service_token != settings.internal_service_token:
        raise HTTPException(status_code=401, detail="Invalid internal service token")

    try:
        return generate_reference_answer(request)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/internal/learning/resume/process")
async def process_resume(
    ownerId: int = Form(...),
    resume: UploadFile = File(...),
    x_internal_service_token: str = Header(default="", alias="X-Internal-Service-Token"),
):
    """Persist one owner resume and rebuild its private SQLite vectors."""
    settings = get_settings()
    if x_internal_service_token != settings.internal_service_token:
        raise HTTPException(status_code=401, detail="Invalid internal service token")
    if ownerId <= 0:
        raise HTTPException(status_code=400, detail="ownerId must be positive")

    try:
        data = await resume.read(MAX_RESUME_SIZE + 1)
        if len(data) > MAX_RESUME_SIZE:
            raise HTTPException(status_code=400, detail="简历文件不能超过 20 MB")
        stored = _get_resume_store().save(ownerId, data, resume.filename or "resume.pdf")
        return stored.as_dict()
    except HTTPException:
        raise
    except ResumeProcessorError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except ResumeStoreError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    finally:
        await resume.close()
