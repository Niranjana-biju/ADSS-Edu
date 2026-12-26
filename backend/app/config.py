from functools import lru_cache
from pathlib import Path
from typing import List
from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_name: str = "Administrative Decision Support System"
    app_env: str = "development"
    app_timezone: str = "Asia/Kolkata"
    debug: bool = False
    secret_key: str = "dev-only-secret-change-in-production-32-chars-min"
    access_token_expire_minutes: int = 480

    backend_host: str = "0.0.0.0"
    backend_port: int = 8000
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    database_url: str = "postgresql+psycopg://postgres:postgres@localhost:5432/adss_edu"

    upload_dir: str = "./uploads"
    max_upload_mb: int = 25
    allowed_extensions: str = ".pdf,.docx"

    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "qwen2.5:1.5b"
    ollama_fallback_model: str = "qwen2.5:0.5b"
    ollama_embed_model: str = "nomic-embed-text"
    ollama_timeout_seconds: float = 360.0
    ollama_max_chunk_chars: int = 4200
    ollama_num_ctx: int = 2560
    ollama_keep_alive: str = "2m"
    ollama_min_free_ram_gb: float = 0.6

    rag_top_k: int = 6
    rag_min_similarity: float = 0.45
    embedding_dim: int = 768

    auto_seed_demo: bool = True
    demo_faculty_email: str = "faculty@university.edu"
    demo_faculty_password: str = "Faculty@123"
    demo_faculty2_email: str = "anita.rao@university.edu"
    demo_faculty2_password: str = "Faculty@123"
    demo_hod_email: str = "hod@university.edu"
    demo_hod_password: str = "Hod@12345"

    @field_validator("ollama_base_url")
    @classmethod
    def strip_trailing_slash(cls, v: str) -> str:
        return v.rstrip("/")

    @property
    def cors_origin_list(self) -> List[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def allowed_extension_set(self) -> set[str]:
        return {e.strip().lower() for e in self.allowed_extensions.split(",") if e.strip()}

    @property
    def upload_path(self) -> Path:
        path = Path(self.upload_dir).resolve()
        path.mkdir(parents=True, exist_ok=True)
        return path

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024


@lru_cache
def get_settings() -> Settings:
    return Settings()
