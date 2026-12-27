import pytest

from app.config import Settings


def test_settings_read_from_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_MODEL", "test-model")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    settings = Settings(_env_file=None)
    assert settings.llm_model == "test-model"
    assert settings.anthropic_api_key.get_secret_value() == "sk-test"
    # The key must not leak through repr, which is what ends up in logs.
    assert "sk-test" not in repr(settings)
