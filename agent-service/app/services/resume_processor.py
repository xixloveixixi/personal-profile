"""Validate and prepare the user's current resume for vectorization.

The processor is intentionally side-effect free: callers receive in-memory
text and chunks, while storage and vector replacement remain owned by the
application layer.
"""

from __future__ import annotations

import hashlib
import re
from io import BytesIO
from pathlib import Path
from typing import Any

from pypdf import PdfReader

MAX_RESUME_SIZE = 20 * 1024 * 1024
PDF_SIGNATURE = b"%PDF-"
DEFAULT_CHUNK_SIZE = 1000
DEFAULT_CHUNK_OVERLAP = 150


class ResumeProcessorError(ValueError):
    """Raised when a resume cannot be safely processed."""


def _validate_upload(data: bytes, filename: str) -> None:
    if Path(filename).suffix.lower() != ".pdf":
        raise ResumeProcessorError("简历只支持 PDF 文件")
    if len(data) > MAX_RESUME_SIZE:
        raise ResumeProcessorError("简历文件不能超过 20 MB")
    if not data.startswith(PDF_SIGNATURE):
        raise ResumeProcessorError("简历文件头不是有效的 PDF 签名")


def extract_resume_text(data: bytes, filename: str) -> str:
    """Validate a PDF and extract its copyable text without persisting it."""
    _validate_upload(data, filename)
    try:
        reader = PdfReader(BytesIO(data))
        text = "\n".join(page.extract_text() or "" for page in reader.pages)
    except Exception as exc:
        raise ResumeProcessorError("PDF 简历无法解析") from exc

    normalized = _normalize_text(text)
    if not normalized:
        raise ResumeProcessorError("PDF 简历未检测到可复制文字，暂不支持扫描 PDF/OCR")
    return normalized


def _normalize_text(text: str) -> str:
    lines = [
        re.sub(r"[ \t]+", " ", line).strip()
        for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    ]
    return "\n".join(line for line in lines if line)


def chunk_resume_text(
    text: str,
    chunk_size: int = DEFAULT_CHUNK_SIZE,
    overlap: int = DEFAULT_CHUNK_OVERLAP,
) -> list[str]:
    """Split text with paragraph-aware boundaries and stable overlap."""
    if chunk_size <= 0:
        raise ValueError("chunk_size must be positive")
    if overlap < 0 or overlap >= chunk_size:
        raise ValueError("overlap must be between 0 and chunk_size")

    normalized = _normalize_text(text)
    if not normalized:
        return []

    chunks: list[str] = []
    start = 0
    text_length = len(normalized)
    while start < text_length:
        hard_end = min(start + chunk_size, text_length)
        end = hard_end
        if hard_end < text_length:
            paragraph_boundary = normalized.rfind("\n", start + chunk_size // 2, hard_end)
            if paragraph_boundary > start:
                end = paragraph_boundary
        chunk = normalized[start:end].strip()
        if chunk:
            chunks.append(chunk)
        if end >= text_length:
            break
        next_start = max(0, end - overlap)
        if next_start <= start:
            next_start = end
        start = next_start
    return chunks


def process_resume_pdf(
    data: bytes,
    filename: str,
    *,
    chunk_size: int = DEFAULT_CHUNK_SIZE,
    overlap: int = DEFAULT_CHUNK_OVERLAP,
) -> dict[str, Any]:
    """Return validated resume metadata and chunks for the vector pipeline."""
    text = extract_resume_text(data, filename)
    chunks = chunk_resume_text(text, chunk_size=chunk_size, overlap=overlap)
    return {
        "filename": Path(filename).name,
        "sizeBytes": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
        "text": text,
        "chunks": [
            {"chunkIndex": index, "text": chunk}
            for index, chunk in enumerate(chunks)
        ],
    }
