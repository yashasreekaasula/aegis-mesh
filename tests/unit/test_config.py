import os

import pytest
from pydantic import ValidationError

from aegis_mesh.core.config import Settings


@pytest.fixture(autouse=True)
def clean_environment(monkeypatch):
    """Isolate tests from existing application settings."""
    for key in list(os.environ):
        if key.upper().startswith("AEGIS_"):
            monkeypatch.delenv(key)


def test_default_settings():
    settings = Settings(_env_file=None)

    assert settings.environment == "development"
    assert settings.log_level == "INFO"
    assert settings.max_workflow_steps == 10
    assert settings.max_retries == 3
    assert settings.tool_mode == "simulated"


def test_invalid_retry_count():
    with pytest.raises(ValidationError):
        Settings(_env_file=None, max_retries=100)


def test_invalid_workflow_steps():
    with pytest.raises(ValidationError):
        Settings(_env_file=None, max_workflow_steps=0)


def test_invalid_tool_mode():
    with pytest.raises(ValidationError):
        Settings(_env_file=None, tool_mode="production")


def test_invalid_log_level():
    with pytest.raises(ValidationError):
        Settings(_env_file=None, log_level="UNKNOWN")


def test_environment_override(monkeypatch, tmp_path):
    env_file = tmp_path / ".env"
    env_file.write_text(
        "AEGIS_LOG_LEVEL=INFO\n"
        "AEGIS_MAX_RETRIES=2\n",
        encoding="utf-8",
    )

    monkeypatch.setenv("AEGIS_LOG_LEVEL", "DEBUG")

    settings = Settings(_env_file=env_file)

    assert settings.log_level == "DEBUG"
    assert settings.max_retries == 2