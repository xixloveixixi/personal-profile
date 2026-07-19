"""Internal interview review material parsing endpoint."""

from typing import Optional

from fastapi import APIRouter, File, Form, Header, HTTPException, UploadFile

from app.config import get_settings
from app.models.interview_analysis import (
    InterviewAnalyzeRequest,
    InterviewAnalyzeResponse,
    InterviewReferenceAnswerRequest,
    InterviewReferenceAnswerResponse,
)
from app.models.schemas import InterviewParseResponse, InterviewQuestion, InterviewResumeSummary
from app.services.interview_analyzer import analyze_interview_review, generate_reference_answer
from app.services.interview_parser import InterviewParserError, parse_interview_material, summarize_resume_material

router = APIRouter()


def _summarize_jd(value: Optional[str]) -> Optional[str]:
    if not value or not value.strip():
        return None
    lines = [line.strip() for line in value.splitlines() if line.strip()]
    return "\n".join(lines[:12])[:2000]


@router.post("/internal/interview-reviews/parse", response_model=InterviewParseResponse)
async def parse_interview_review_materials(
    qaDocument: UploadFile = File(...),
    resumeDocument: Optional[UploadFile] = File(None),
    jdText: Optional[str] = Form(None),
    x_internal_service_token: str = Header(default="", alias="X-Internal-Service-Token"),
):
    settings = get_settings()
    if x_internal_service_token != settings.internal_service_token:
        raise HTTPException(status_code=401, detail="Invalid internal service token")

    try:
        qa_data = await qaDocument.read()
        parsed = parse_interview_material(qa_data, qaDocument.filename or "qa.txt", qaDocument.content_type)
        resume_summary = None
        if resumeDocument is not None:
            resume_data = await resumeDocument.read()
            resume_summary = InterviewResumeSummary(**summarize_resume_material(
                resume_data,
                resumeDocument.filename or "resume.txt",
                resumeDocument.content_type,
            ))
        return InterviewParseResponse(
            questions=[InterviewQuestion(**question) for question in parsed["questions"]],
            jdSummary=_summarize_jd(jdText),
            resumeSummary=resume_summary,
        )
    except InterviewParserError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        await qaDocument.close()
        if resumeDocument is not None:
            await resumeDocument.close()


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
