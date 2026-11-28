import pytest
from pydantic import ValidationError

from app.core.config import Settings


def test_defaults():
    s = Settings(_env_file=None)
    assert s.app_env == "development"
    assert s.log_level == "INFO"
    assert s.is_production is False


def test_reads_environment_variables(monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("APP_NAME", "Shop")
    s = Settings(_env_file=None)
    assert s.app_env == "production"
    assert s.app_name == "Shop"
    assert s.is_production is True


def test_log_level_is_case_insensitive(monkeypatch):
    monkeypatch.setenv("LOG_LEVEL", "debug")
    assert Settings(_env_file=None).log_level == "DEBUG"


@pytest.mark.parametrize("var,value", [("APP_ENV", "staging"), ("LOG_LEVEL", "LOUD"), ("LOG_FORMAT", "xml")])
def test_invalid_values_are_rejected(monkeypatch, var, value):
    monkeypatch.setenv(var, value)
    with pytest.raises(ValidationError):
        Settings(_env_file=None)
