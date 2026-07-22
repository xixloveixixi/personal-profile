"""Safe, minimal parsing for interview review source documents.

The parser deliberately returns only structured question/answer pairs. It does
not persist source material and does not try to infer missing personal facts.
"""

from __future__ import annotations

import re
import tempfile
import zipfile
from contextlib import contextmanager
from io import BytesIO
from xml.etree import ElementTree
from pathlib import Path
from typing import Any, Iterator, Optional

from pypdf import PdfReader

MAX_FILE_SIZE = 10 * 1024 * 1024
SUPPORTED_EXTENSIONS = {".txt", ".md", ".docx", ".pdf"}
TEXT_MIME_TYPES = {
    "",
    "application/octet-stream",
    "text/plain",
    "text/markdown",
    "text/x-markdown",
}
DOCX_MIME_TYPES = {
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "application/zip",
}
PDF_MIME_TYPES = {"", "application/pdf"}


class InterviewParserError(ValueError):
    """Raised when a material cannot be safely parsed into Q/A pairs."""


def _extension(filename: str) -> str:
    suffix = Path(filename).suffix.lower()
    if suffix not in SUPPORTED_EXTENSIONS:
        raise InterviewParserError("仅支持 .docx、.md、.txt、.pdf 文件")
    return suffix


def _validate_mime(extension: str, content_type: Optional[str]) -> None:
    mime = (content_type or "").split(";", 1)[0].strip().lower()
    if extension == ".docx":
        if mime not in {"", *DOCX_MIME_TYPES}:
            raise InterviewParserError("文件 MIME 类型与 .docx 扩展名不匹配")
    elif extension == ".pdf":
        if mime not in PDF_MIME_TYPES:
            raise InterviewParserError("文件 MIME 类型与 .pdf 扩展名不匹配")
    elif mime not in TEXT_MIME_TYPES:
        raise InterviewParserError("文本文件 MIME 类型不受支持")


def _validate_signature(extension: str, data: bytes) -> None:
    if extension == ".docx":
        if not data.startswith(b"PK\x03\x04") or not zipfile.is_zipfile(BytesIO(data)):
            raise InterviewParserError(".docx 文件签名无效")
        try:
            with zipfile.ZipFile(BytesIO(data)) as archive:
                if "[Content_Types].xml" not in archive.namelist() or "word/document.xml" not in archive.namelist():
                    raise InterviewParserError(".docx 文件结构无效")
        except zipfile.BadZipFile as exc:
            raise InterviewParserError(".docx 文件结构无效") from exc
        return

    if extension == ".pdf":
        if not data.startswith(b"%PDF-"):
            raise InterviewParserError(".pdf 文件签名无效")
        return

    if b"\x00" in data:
        raise InterviewParserError("文本文件签名无效")


def _read_docx(data: bytes) -> str:
    try:
        with zipfile.ZipFile(BytesIO(data)) as archive:
            document_xml = archive.read("word/document.xml")
        root = ElementTree.fromstring(document_xml)
    except (KeyError, ElementTree.ParseError, zipfile.BadZipFile) as exc:
        raise InterviewParserError(".docx 文件无法解析") from exc

    namespace = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    parts = []
    for paragraph in root.iter(f"{namespace}p"):
        text = "".join(node.text or "" for node in paragraph.iter(f"{namespace}t")).strip()
        if text:
            parts.append(text)
    return "\n".join(parts)


def _read_text(data: bytes) -> str:
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise InterviewParserError("文本文件必须使用 UTF-8 编码") from exc


def _read_pdf(data: bytes) -> str:
    try:
        reader = PdfReader(BytesIO(data))
        text = "\n".join(page.extract_text() or "" for page in reader.pages).strip()
    except Exception as exc:
        raise InterviewParserError(".pdf 文件无法解析") from exc
    if not text:
        raise InterviewParserError("PDF 未检测到可复制文字，暂不支持扫描 PDF/OCR")
    return text


def _clean_line(line: str) -> str:
    return re.sub(r"\s+", " ", line.strip()).strip()


QUESTION_LABEL = re.compile(
    r"^\s*(?:#{1,6}\s*)?(?:question|questions|q|问题|问)(?:\s*\d+\s*[.、:：)]|\s*[:：]|\s+)?\s*(.*)$",
    re.IGNORECASE,
)
ANSWER_LABEL = re.compile(
    r"^\s*(?:#{1,6}\s*)?(?:answer|answers|a|回答|答)(?:\s*\d+\s*[.、:：)]|\s*[:：]|\s+)?\s*(.*)$",
    re.IGNORECASE,
)
NUMBERED_HEADING = re.compile(r"^\s*#{1,6}\s*(?:第\s*)?\d+\s*[.、:：)]\s*(.+)$")
PLAIN_NUMBERED_HEADING = re.compile(r"^\s*(?:第\s*)?\d+\s*[.、:：)]\s*(.+)$")


def _append_pair(pairs: list[dict[str, Any]], question: str, answer_lines: list[str]) -> None:
    question = _clean_line(question)
    answer = _clean_line(" ".join(answer_lines))
    if question and answer:
        pairs.append({"question": question, "answer": answer, "sortOrder": len(pairs) + 1})


def _parse_labelled(lines: list[str]) -> list[dict[str, Any]]:
    pairs: list[dict[str, Any]] = []
    question: Optional[str] = None
    answer_lines: list[str] = []
    state: Optional[str] = None

    for raw_line in lines:
        line = _clean_line(raw_line)
        if not line:
            continue
        question_match = QUESTION_LABEL.match(line)
        answer_match = ANSWER_LABEL.match(line)
        if question_match:
            if question is not None:
                _append_pair(pairs, question, answer_lines)
            question = question_match.group(1).strip()
            answer_lines = []
            state = "question"
            continue
        if answer_match and question is not None:
            answer_lines = [answer_match.group(1).strip()] if answer_match.group(1).strip() else []
            state = "answer"
            continue
        if question is not None and state == "answer":
            answer_lines.append(line)

    if question is not None:
        _append_pair(pairs, question, answer_lines)
    return pairs


def _parse_mixed(lines: list[str]) -> list[dict[str, Any]]:
    """Parse a numbered/markdown question followed by labelled Q/A blocks."""

    pairs: list[dict[str, Any]] = []
    question: Optional[str] = None
    answer_lines: list[str] = []
    state: Optional[str] = None
    for raw_line in lines:
        line = _clean_line(raw_line)
        if not line:
            continue
        heading_match = NUMBERED_HEADING.match(line) or PLAIN_NUMBERED_HEADING.match(line)
        question_match = QUESTION_LABEL.match(line)
        answer_match = ANSWER_LABEL.match(line)
        if heading_match or question_match:
            if question is not None:
                _append_pair(pairs, question, answer_lines)
            question = (heading_match or question_match).group(1).strip()
            answer_lines = []
            state = "question"
            continue
        if answer_match and question is not None:
            answer_lines = [answer_match.group(1).strip()] if answer_match.group(1).strip() else []
            state = "answer"
            continue
        if question is not None and state in {"question", "answer"}:
            answer_lines.append(line.lstrip("-*_ "))

    if question is not None:
        _append_pair(pairs, question, answer_lines)
    return pairs


def _parse_headings(lines: list[str]) -> list[dict[str, Any]]:
    pairs: list[dict[str, Any]] = []
    question: Optional[str] = None
    answer_lines: list[str] = []

    for raw_line in lines:
        line = _clean_line(raw_line)
        if not line:
            continue
        heading_match = NUMBERED_HEADING.match(line) or PLAIN_NUMBERED_HEADING.match(line)
        if heading_match:
            if question is not None:
                _append_pair(pairs, question, answer_lines)
            question = heading_match.group(1).strip()
            answer_lines = []
            continue
        if question is not None:
            answer_lines.append(line.lstrip("-*_ "))

    if question is not None:
        _append_pair(pairs, question, answer_lines)
    return pairs


def _parse_q_a_lines(lines: list[str]) -> list[dict[str, Any]]:
    pairs: list[dict[str, Any]] = []
    question: Optional[str] = None
    answer_lines: list[str] = []
    state: Optional[str] = None

    for raw_line in lines:
        line = _clean_line(raw_line)
        if not line:
            continue
        if re.match(r"^[Qq][：:]", line):
            if question is not None:
                _append_pair(pairs, question, answer_lines)
            question = re.sub(r"^[Qq][：:]\s*", "", line)
            answer_lines = []
            state = "question"
        elif re.match(r"^[Aa][：:]", line) and question is not None:
            answer_lines = [re.sub(r"^[Aa][：:]\s*", "", line)]
            state = "answer"
        elif question is not None and state == "answer":
            answer_lines.append(line)

    if question is not None:
        _append_pair(pairs, question, answer_lines)
    return pairs


def _parse_questions(text: str) -> list[dict[str, Any]]:
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    mixed = _parse_mixed(lines)
    if mixed:
        return mixed
    labelled = _parse_labelled(lines)
    if labelled:
        return labelled
    headings = _parse_headings(lines)
    if headings:
        return headings
    q_a_lines = _parse_q_a_lines(lines)
    if q_a_lines:
        return q_a_lines
    raise InterviewParserError("未识别到至少一组完整的问题和回答")


def parse_interview_material_deterministic(
    data: bytes,
    filename: str,
    content_type: Optional[str] = None,
) -> dict[str, Any]:
    """Validate and parse one uploaded interview material in memory."""

    text = extract_material_text(data, filename, content_type)
    questions = _parse_questions(text)
    return {"questions": questions, "jdSummary": None, "resumeSummary": None}


def parse_interview_material(
    data: bytes,
    filename: str,
    content_type: Optional[str] = None,
    *,
    llm_parser: Any | None = None,
) -> dict[str, Any]:
    """Parse material with an LLM-first strategy and deterministic fallback."""

    text = extract_material_text(data, filename, content_type)
    from app.services.interview_llm import try_llm_parse

    questions = try_llm_parse(text, llm_parser)
    if questions:
        return {"questions": questions, "jdSummary": None, "resumeSummary": None}
    return parse_interview_material_deterministic(data, filename, content_type)


def extract_material_text(
    data: bytes,
    filename: str,
    content_type: Optional[str] = None,
) -> str:
    """Validate an upload and return text without persisting the source."""

    if len(data) > MAX_FILE_SIZE:
        raise InterviewParserError("单个文件不能超过 10 MB")
    extension = _extension(filename)
    _validate_mime(extension, content_type)
    _validate_signature(extension, data)
    if extension == ".docx":
        return _read_docx(data)
    if extension == ".pdf":
        return _read_pdf(data)
    return _read_text(data)


def summarize_resume_material(
    data: bytes,
    filename: str,
    content_type: Optional[str] = None,
) -> dict[str, Any]:
    """Build a small user-editable summary and discard the source text."""

    text = extract_material_text(data, filename, content_type)
    skills: list[str] = []
    match = re.search(r"(?:skills|technical skills|技能|技术栈)\s*[:：]\s*([^\n]+)", text, re.IGNORECASE)
    if match:
        skills = [item.strip() for item in re.split(r"[,，、|/]+", match.group(1)) if item.strip()][:30]
    return {"skills": skills, "experiences": [], "projects": []}


@contextmanager
def temporary_material(data: bytes, filename: str) -> Iterator[Path]:
    """Create a temporary source file and remove it on every exit path."""

    suffix = Path(filename).suffix.lower() or ".upload"
    path: Optional[Path] = None
    try:
        with tempfile.NamedTemporaryFile(prefix="interview-review-", suffix=suffix, delete=False) as handle:
            handle.write(data)
            path = Path(handle.name)
        yield path
    finally:
        if path is not None:
            path.unlink(missing_ok=True)


def parse_uploaded_material(
    data: bytes,
    filename: str,
    content_type: Optional[str] = None,
) -> dict[str, Any]:
    """Parse an upload through the temporary-file lifecycle used by adapters."""

    with temporary_material(data, filename) as path:
        return parse_interview_material(path.read_bytes(), filename, content_type)
