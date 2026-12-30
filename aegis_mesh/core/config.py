from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


BASE_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    """Central configuration for AEGIS-MESH."""

    model_config = SettingsConfigDict(
        env_file=BASE_DIR / ".env",
        env_file_encoding="utf-8",
        env_prefix="AEGIS_",
        extra="forbid",
        frozen=True,
    )

    environment: Literal["development", "test"] = "development"

    log_level: Literal[
        "DEBUG",
        "INFO",
        "WARNING",
        "ERROR",
        "CRITICAL",
    ] = "INFO"

    max_workflow_steps: int = Field(
        default=10,
        ge=1,
        le=50,
    )

    max_retries: int = Field(
        default=3,
        ge=0,
        le=5,
    )

    tool_mode: Literal["simulated"] = "simulated"


def get_settings() -> Settings:
    """Load and validate application settings."""
    return Settings()