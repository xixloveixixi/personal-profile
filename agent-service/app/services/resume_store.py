"""Owner-scoped resume file storage and SQLite vector-cache replacement."""

from __future__ import annotations

import json
import os
import sqlite3
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from uuid import uuid4

from app.config import get_settings
from app.services.embedding import TextEmbeddingProvider, build_embedding_provider
from app.services.resume_processor import ResumeProcessorError, process_resume_pdf

RESUME_SOURCE_TYPE = "resume_chunk"
_SCHEMA = """
CREATE TABLE IF NOT EXISTS memory_vectors (
    id             TEXT PRIMARY KEY,
    owner_id       INTEGER NOT NULL,
    source_type    TEXT NOT NULL CHECK (source_type = 'resume_chunk'),
    source_id      TEXT NOT NULL,
    chunk_index    INTEGER NOT NULL,
    content        TEXT NOT NULL,
    embedding_json TEXT NOT NULL,
    metadata_json  TEXT NOT NULL DEFAULT '{}',
    created_at     TEXT NOT NULL,
    updated_at     TEXT NOT NULL,
    UNIQUE (owner_id, source_type, source_id, chunk_index)
)
"""


class ResumeStoreError(RuntimeError):
    """Raised when a resume cannot be stored without leaving partial state."""


@dataclass(frozen=True)
class StoredResume:
    owner_id: int
    source_id: str
    storage_key: str
    filename: str
    size_bytes: int
    sha256: str
    chunk_count: int

    def as_dict(self) -> dict[str, Any]:
        return {
            "ownerId": self.owner_id,
            "sourceId": self.source_id,
            "storageKey": self.storage_key,
            "filename": self.filename,
            "sizeBytes": self.size_bytes,
            "sha256": self.sha256,
            "chunkCount": self.chunk_count,
        }


class ResumeStore:
    """Persist one current PDF and its owner-scoped vector cache.

    The MySQL ``resume_document`` row remains the business source of truth. This
    adapter owns only the private file path and rebuildable SQLite vectors so it
    can be used by the Agent process without returning resume text to callers.
    """

    def __init__(
        self,
        storage_root: str | Path,
        vector_db_path: str | Path,
        embedding_provider: TextEmbeddingProvider | None = None,
    ) -> None:
        self.storage_root = Path(storage_root)
        self.vector_db_path = Path(vector_db_path)
        self.embedding_provider = embedding_provider or build_embedding_provider(
            get_settings().embedding_provider
        )
        self._initialize_schema()

    @classmethod
    def from_settings(cls) -> "ResumeStore":
        settings = get_settings()
        return cls(settings.resume_storage_root, settings.resume_vector_db_path)

    def save(
        self,
        owner_id: int,
        data: bytes,
        filename: str,
        *,
        chunk_size: int = 1000,
        overlap: int = 150,
    ) -> StoredResume:
        self._validate_owner(owner_id)
        try:
            prepared = process_resume_pdf(
                data,
                filename,
                chunk_size=chunk_size,
                overlap=overlap,
            )
            chunks = prepared["chunks"]
            embeddings = self.embedding_provider.embed(
                tuple(chunk["text"] for chunk in chunks)
            )
            if len(embeddings) != len(chunks):
                raise ResumeStoreError("embedding 数量与简历分块数量不一致")
        except (ResumeStoreError, ResumeProcessorError):
            raise
        except Exception as exc:
            raise ResumeStoreError("简历向量准备失败") from exc

        source_id = prepared["sha256"]
        storage_key = f"resume/{owner_id}/current.pdf"
        owner_dir = self.storage_root / str(owner_id)
        current_path = owner_dir / "current.pdf"
        owner_dir.mkdir(parents=True, exist_ok=True)
        temp_path = self._write_temp_file(owner_dir, data)
        backup_path: Path | None = None
        connection = self._connect()
        transaction_started = False

        try:
            if current_path.exists():
                backup_path = owner_dir / f".current-{uuid4().hex}.bak"
                os.replace(current_path, backup_path)
            os.replace(temp_path, current_path)

            connection.execute("BEGIN IMMEDIATE")
            transaction_started = True
            connection.execute(
                "DELETE FROM memory_vectors WHERE owner_id = ? AND source_type = ?",
                (owner_id, RESUME_SOURCE_TYPE),
            )
            now = _utc_timestamp()
            rows = []
            for index, chunk in enumerate(chunks):
                metadata = {
                    "filename": prepared["filename"],
                    "sha256": prepared["sha256"],
                    "storageKey": storage_key,
                }
                rows.append(
                    (
                        f"{owner_id}:{source_id}:{index}",
                        owner_id,
                        RESUME_SOURCE_TYPE,
                        source_id,
                        index,
                        chunk["text"],
                        json.dumps(list(embeddings[index]), ensure_ascii=False),
                        json.dumps(metadata, ensure_ascii=False),
                        now,
                        now,
                    )
                )
            connection.executemany(
                """
                INSERT INTO memory_vectors
                (id, owner_id, source_type, source_id, chunk_index, content,
                 embedding_json, metadata_json, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                rows,
            )
            connection.commit()
            transaction_started = False
            if backup_path is not None:
                try:
                    backup_path.unlink(missing_ok=True)
                except OSError:
                    # A cleanup failure must not turn a committed replacement
                    # into a false rollback attempt. The current file and
                    # vectors are already consistent; a later janitor can
                    # remove the backup.
                    pass
            return StoredResume(
                owner_id=owner_id,
                source_id=source_id,
                storage_key=storage_key,
                filename=prepared["filename"],
                size_bytes=prepared["sizeBytes"],
                sha256=prepared["sha256"],
                chunk_count=len(chunks),
            )
        except Exception as exc:
            if transaction_started:
                connection.rollback()
            self._restore_file(current_path, backup_path, temp_path)
            if isinstance(exc, ResumeStoreError):
                raise
            raise ResumeStoreError("简历替换失败，已恢复旧文件和旧向量") from exc
        finally:
            connection.close()

    def list_current_vectors(self, owner_id: int) -> list[dict[str, Any]]:
        """Return only the newest source snapshot for one owner."""

        rows = self.list_vectors(owner_id)
        if not rows:
            return []

        latest_by_source: dict[str, tuple[str, str]] = {}
        for row in rows:
            source_id = str(row["source_id"])
            timestamp = str(row.get("updated_at") or row.get("created_at") or "")
            previous = latest_by_source.get(source_id)
            if previous is None or timestamp > previous:
                latest_by_source[source_id] = timestamp

        current_source_id = max(
            latest_by_source,
            key=lambda source_id: (latest_by_source[source_id], source_id),
        )
        return [row for row in rows if row["source_id"] == current_source_id]

    def list_vectors(
        self,
        owner_id: int,
        *,
        source_id: str | None = None,
    ) -> list[dict[str, Any]]:
        self._validate_owner(owner_id)
        connection = self._connect()
        try:
            query = (
                "SELECT id, owner_id, source_type, source_id, chunk_index, "
                "content, embedding_json, metadata_json, created_at, updated_at "
                "FROM memory_vectors WHERE owner_id = ? AND source_type = ?"
            )
            params: list[Any] = [owner_id, RESUME_SOURCE_TYPE]
            if source_id is not None:
                query += " AND source_id = ?"
                params.append(source_id)
            query += " ORDER BY source_id, chunk_index"
            rows = connection.execute(query, params).fetchall()
            return [dict(row) for row in rows]
        finally:
            connection.close()

    def _initialize_schema(self) -> None:
        self.vector_db_path.parent.mkdir(parents=True, exist_ok=True)
        connection = self._connect()
        try:
            connection.execute(_SCHEMA)
            connection.commit()
        finally:
            connection.close()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(str(self.vector_db_path), timeout=10)
        connection.row_factory = sqlite3.Row
        return connection

    @staticmethod
    def _validate_owner(owner_id: int) -> None:
        if isinstance(owner_id, bool) or not isinstance(owner_id, int) or owner_id <= 0:
            raise ResumeStoreError("owner_id 必须为正整数")

    @staticmethod
    def _write_temp_file(owner_dir: Path, data: bytes) -> Path:
        try:
            with tempfile.NamedTemporaryFile(
                dir=owner_dir,
                prefix=".resume-",
                suffix=".tmp",
                delete=False,
            ) as handle:
                handle.write(data)
                handle.flush()
                os.fsync(handle.fileno())
                temp_path = Path(handle.name)
            temp_path.chmod(0o600)
            return temp_path
        except Exception as exc:
            raise ResumeStoreError("简历文件暂存失败") from exc

    @staticmethod
    def _restore_file(
        current_path: Path,
        backup_path: Path | None,
        temp_path: Path,
    ) -> None:
        temp_path.unlink(missing_ok=True)
        if backup_path is None:
            current_path.unlink(missing_ok=True)
            return
        current_path.unlink(missing_ok=True)
        os.replace(backup_path, current_path)


def _utc_timestamp() -> str:
    from datetime import datetime, timezone

    return datetime.now(timezone.utc).isoformat()
