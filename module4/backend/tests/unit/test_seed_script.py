"""The seed CLI: argument parsing and its behaviour when the database is not configured."""
import pytest

from app.core.config import Settings
from scripts import seed_catalogue


def test_defaults_mean_seed_then_verify():
    args = seed_catalogue.parse_args([])
    assert (args.dry_run, args.verify_only, args.verbose) == (False, False, False)


def test_flags_are_parsed():
    assert seed_catalogue.parse_args(["--dry-run"]).dry_run is True
    assert seed_catalogue.parse_args(["--verify-only"]).verify_only is True
    assert seed_catalogue.parse_args(["--verbose"]).verbose is True


def test_dry_run_and_verify_only_cannot_be_combined(capsys):
    with pytest.raises(SystemExit) as exc:
        seed_catalogue.parse_args(["--dry-run", "--verify-only"])
    assert exc.value.code == 2
    assert "not allowed with" in capsys.readouterr().err


def test_without_database_url_it_exits_2_with_a_clear_message(monkeypatch, capsys):
    # _env_file=None: the developer's real .env (which has a DATABASE_URL) must not leak into the test
    monkeypatch.setattr(seed_catalogue, "get_settings", lambda: Settings(_env_file=None, database_url=None))
    assert seed_catalogue.main([]) == 2
    err = capsys.readouterr().err
    assert "DATABASE_URL is not set" in err
