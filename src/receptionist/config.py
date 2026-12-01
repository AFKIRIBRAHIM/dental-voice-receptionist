"""Application settings, read from environment variables and `.env`."""

from typing import Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Required settings have no default, so a missing one fails at startup."""

    # `.env` also holds Docker Compose variables, so unknown keys are ignored.
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_env: Literal["development", "test", "production"] = "development"
    # SecretStr: the URL contains a password and must not appear in logs.
    database_url: SecretStr
