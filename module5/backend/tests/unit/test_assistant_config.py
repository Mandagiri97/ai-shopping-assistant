import pytest
from pydantic import ValidationError

from app.core.config import Settings


def test_anthropic_defaults_have_no_key_and_no_model():
    s = Settings(_env_file=None)
    assert s.anthropic_api_key is None and s.anthropic_model is None  # never a silent default model
    assert s.anthropic_max_tokens == 1024 and s.anthropic_timeout_seconds == 30.0
    assert s.anthropic_max_retries == 2 and s.assistant_default_top_k == 5


def test_reads_environment(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test-abc")
    monkeypatch.setenv("ANTHROPIC_MODEL", "some-model")
    monkeypatch.setenv("ANTHROPIC_MAX_TOKENS", "512")
    monkeypatch.setenv("ANTHROPIC_TIMEOUT_SECONDS", "9.5")
    s = Settings(_env_file=None)
    assert s.anthropic_api_key.get_secret_value() == "sk-ant-test-abc"
    assert (s.anthropic_model, s.anthropic_max_tokens, s.anthropic_timeout_seconds) == ("some-model", 512, 9.5)


def test_api_key_is_never_shown_in_repr_or_dump():
    s = Settings(_env_file=None, anthropic_api_key="sk-ant-test-abc")
    assert "sk-ant-test-abc" not in repr(s) and "sk-ant-test-abc" not in str(s.model_dump())


@pytest.mark.parametrize("blank", ["", "   "])
def test_blank_key_and_model_mean_not_configured(monkeypatch, blank):
    monkeypatch.setenv("ANTHROPIC_API_KEY", blank)
    monkeypatch.setenv("ANTHROPIC_MODEL", blank)
    s = Settings(_env_file=None)
    assert s.anthropic_api_key is None and s.anthropic_model is None


@pytest.mark.parametrize("var,value", [
    ("ANTHROPIC_MAX_TOKENS", "0"), ("ANTHROPIC_MAX_TOKENS", "999999"), ("ANTHROPIC_TIMEOUT_SECONDS", "0"),
    ("ANTHROPIC_MAX_RETRIES", "-1"), ("ASSISTANT_DEFAULT_TOP_K", "0"),
])
def test_invalid_values_are_rejected(monkeypatch, var, value):
    monkeypatch.setenv(var, value)
    with pytest.raises(ValidationError):
        Settings(_env_file=None)
