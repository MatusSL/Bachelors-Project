import pytest
from pydantic import ValidationError

from backend.config import Settings


def test_settings_read_environment_and_apply_defaults(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:p@db:5432/app")
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("LLM_FAST_MODEL", "custom-model")

    settings = Settings(_env_file=None)  # type: ignore[call-arg]

    assert settings.database_url == "postgresql://u:p@db:5432/app"
    assert settings.llm_fast_model == "custom-model"
    assert settings.llm_base_url == "http://localhost:1234/v1"


def test_settings_require_database_url(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")

    with pytest.raises(ValidationError):
        Settings(_env_file=None)  # type: ignore[call-arg]
