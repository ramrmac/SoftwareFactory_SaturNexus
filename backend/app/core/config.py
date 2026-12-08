"""Environment-backed application settings."""

from functools import lru_cache
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from urllib.parse import urlsplit

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[3]


def _app_version() -> str:
    try:
        return version("saturn-nexus-backend")
    except PackageNotFoundError:
        return "0.1.0"


class Settings(BaseSettings):
    """Settings read from SATURN_* environment variables and an optional .env."""

    model_config = SettingsConfigDict(
        env_prefix="SATURN_",
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "Saturn Nexus API"
    app_version: str = _app_version()
    environment: str = "development"
    api_v1_prefix: str = "/api/v1"
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173,http://localhost:5174,http://127.0.0.1:5174"
    database_path: str = "data/database/saturn_nexus.sqlite3"
    local_ai_ollama_base_url: str = "http://127.0.0.1:11434"
    local_ai_model: str = "qwen3.5:4b"
    local_ai_ollama_timeout_seconds: float = Field(default=5.0, gt=0, le=60)
    local_ai_pi_command: str = "pi"
    local_ai_pi_timeout_seconds: float = Field(default=120.0, gt=0, le=600)
    local_ai_temp_directory: Path | None = None
    local_ai_max_output_bytes: int = Field(default=8_192, ge=1_024, le=65_536)

    @field_validator("cors_origins")
    @classmethod
    def validate_loopback_cors_origins(cls, value: str) -> str:
        for candidate in value.split(","):
            origin = candidate.strip()
            if not origin:
                continue
            try:
                parsed = urlsplit(origin)
                hostname = parsed.hostname
                port = parsed.port
            except ValueError as exc:
                raise ValueError("CORS origins must be valid loopback origins") from exc
            if (
                parsed.scheme not in {"http", "https"}
                or hostname not in {"localhost", "127.0.0.1", "::1"}
                or parsed.username is not None
                or parsed.password is not None
                or parsed.path
                or parsed.query
                or parsed.fragment
                or (port is not None and not 1 <= port <= 65_535)
            ):
                raise ValueError(
                    "CORS origins must use HTTP(S) and a loopback host only"
                )
        return value

    @property
    def cors_origin_list(self) -> list[str]:
        """Parse configured comma-separated browser origins."""
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    """Return cached settings for the current process."""
    return Settings()
