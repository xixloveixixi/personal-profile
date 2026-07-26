"""Agent Service Configuration."""

from functools import lru_cache
from typing import List

from pydantic import Field
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    # DeepSeek API
    deepseek_api_key: str = ""
    deepseek_base_url: str = "https://api.deepseek.com/v1"
    deepseek_model: str = "deepseek-chat"

    # Database
    database_url: str = "mysql+pymysql://pp_app:pp_dev_pwd@localhost:3306/personal_profile"
    agent_db_dsn: str = "mysql+pymysql://pp_app:pp_dev_pwd@127.0.0.1:3306/personal_profile?charset=utf8mb4"

    # LangGraph Checkpoint
    checkpoint_db: str = "sqlite:///checkpoints/checkpoints.db"

    # Service
    service_host: str = "0.0.0.0"
    service_port: int = 8000
    internal_service_token: str = "dev-internal-token"

    # Go Backend (for tool calls)
    backend_url: str = "http://localhost:8080"

    # Stage 13 private Notion index. The fixture value keeps local analyze tests offline.
    notion_interview_knowledge_database_id: str = "fixture-private"
    notion_token: str = ""
    elasticsearch_enabled: bool = False
    elasticsearch_url: str = ""
    elasticsearch_api_key: str = ""
    elasticsearch_index_alias: str = "private_notion_chunks_current"
    elasticsearch_index_version: str = "v1"
    embedding_provider: str = "local_deterministic"
    resume_storage_root: str = "storage/resumes"
    resume_vector_db_path: str = "storage/memory_vectors.sqlite3"
    interview_rerank_timeout_seconds: float = 5.0
    interview_rerank_threshold: float = Field(0.65, ge=0, le=1)
    interview_deterministic_threshold: float = Field(0.25, ge=0, le=1)

    # CORS
    cors_allowed_origins: List[str] = Field(
        default_factory=lambda: [
            "http://localhost:3000",
            "http://127.0.0.1:3000",
            "http://localhost:3001",
            "http://127.0.0.1:3001",
        ]
    )

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"


@lru_cache
def get_settings() -> Settings:
    """Get cached settings instance."""
    return Settings()
