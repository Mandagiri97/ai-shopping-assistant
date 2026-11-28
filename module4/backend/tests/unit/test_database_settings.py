import pytest
from pydantic import ValidationError

from app.core.config import Settings
from app.core.database import Database

URL = "postgresql+asyncpg://user:s3cret-pass@localhost:5432/db"


def test_database_url_is_optional_and_has_no_default():
    assert Settings(_env_file=None).database_url is None


def test_accepts_asyncpg_url():
    s = Settings(_env_file=None, database_url=URL)
    assert s.database_url.get_secret_value() == URL


@pytest.mark.parametrize(
    "bad", ["postgresql://u:p@h/db", "postgresql+psycopg2://u:p@h/db", "mysql://u:p@h/db", ""]
)
def test_rejects_other_drivers(bad):
    with pytest.raises(ValidationError):
        Settings(_env_file=None, database_url=bad)


def test_password_never_appears_in_repr_or_errors():
    s = Settings(_env_file=None, database_url=URL)
    assert "s3cret-pass" not in repr(s)
    assert "s3cret-pass" not in str(s)
    with pytest.raises(ValidationError) as exc:
        Settings(_env_file=None, database_url="postgresql://u:s3cret-pass@h/db")
    assert "s3cret-pass" not in str(exc.value)


@pytest.mark.parametrize("var,value", [("DB_POOL_SIZE", "0"), ("DB_POOL_TIMEOUT", "0"), ("DB_MAX_OVERFLOW", "-1")])
def test_pool_settings_are_bounded(monkeypatch, var, value):
    monkeypatch.setenv(var, value)
    with pytest.raises(ValidationError):
        Settings(_env_file=None)


async def test_database_is_created_without_connecting():
    # Port 1 is closed; building the engine must not try to connect.
    db = Database("postgresql+asyncpg://u:p@127.0.0.1:1/db", pool_size=3)
    assert db.engine.pool.size() == 3
    await db.dispose()


def test_from_settings_requires_a_url():
    with pytest.raises(ValueError, match="DATABASE_URL"):
        Database.from_settings(Settings(_env_file=None))
