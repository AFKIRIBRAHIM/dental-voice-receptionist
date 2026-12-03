"""Application settings, read from environment variables and `.env`."""

from pathlib import Path
from typing import Literal
from zoneinfo import ZoneInfo

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

# The clinic's local time. Times are stored with a time zone and shown in this one.
CLINIC_TZ = ZoneInfo("Europe/Brussels")
REPO_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    """Required settings have no default, so a missing one fails at startup."""

    # `.env` also holds Docker Compose variables, so unknown keys are ignored.
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_env: Literal["development", "test", "production"] = "development"
    # SecretStr: the URL contains a password and must not appear in logs.
    database_url: SecretStr
    knowledge_file: Path = REPO_ROOT / "knowledge" / "clinic.yaml"

    google_api_key: SecretStr | None = None
    llm_model: str = "gemini-3.5-flash-lite"
    llm_thinking_level: str = "minimal"
    llm_timeout_s: float = 10.0

    # Transcripts and conversation summaries are deleted after this many days.
    conversation_retention_days: int = 30
