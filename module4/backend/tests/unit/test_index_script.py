import pytest

from app.services.product_indexer import IndexReport, VerifyReport
from scripts.index_products import parse_args, render_index_report, render_verify_report


def test_defaults_and_flags():
    args = parse_args([])
    assert not (args.dry_run or args.verify_only or args.rebuild or args.force) and args.batch_size is None
    assert parse_args(["--batch-size", "64", "--force"]).batch_size == 64


@pytest.mark.parametrize("argv", [["--dry-run", "--verify-only"], ["--rebuild", "--dry-run"],
                                  ["--batch-size", "0"], ["--batch-size", "513"], ["--batch-size", "x"]])
def test_invalid_combinations_are_rejected(argv):
    with pytest.raises(SystemExit):
        parse_args(argv)


def test_reports_render_failures_and_differences():
    text = render_index_report(IndexReport(total_products=3, embedded=1, failed=["A", "B"]))
    assert "FAILED" in text and "A, B" in text
    verify = render_verify_report(VerifyReport(db_count=3, index_count=2, missing=["X"], stale=["Y"]))
    assert "missing from index: 1" in verify and "stale" in verify
