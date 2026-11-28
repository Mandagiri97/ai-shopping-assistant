"""Load the synthetic catalogue into PostgreSQL (idempotent), then verify the record counts.

Run from the backend/ folder:

    python -m scripts.seed_catalogue               # seed, then verify
    python -m scripts.seed_catalogue --dry-run     # show what would change; writes nothing
    python -m scripts.seed_catalogue --verify-only # only check the counts

Exit codes: 0 = OK, 1 = verification failed, 2 = could not run (configuration or database problem).
"""
from __future__ import annotations

import argparse
import asyncio
import sys
import traceback

from app.catalogue import build_catalogue_records
from app.core.config import get_settings
from app.core.database import Database
from app.core.logging import configure_logging
from app.repositories.product_repository import ProductRepository
from app.services.catalogue_seeder import (
    CatalogueSeeder,
    render_summary,
    to_product_create,
    verify_catalogue,
)
from app.services.product_service import ProductService


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="python -m scripts.seed_catalogue", description=__doc__.split("\n")[0])
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="report what would change, write nothing")
    mode.add_argument("--verify-only", action="store_true", help="only verify the database counts")
    parser.add_argument("--verbose", action="store_true", help="print the full error traceback on failure")
    return parser.parse_args(argv)


async def run(args: argparse.Namespace) -> int:
    settings = get_settings()
    configure_logging(settings.log_level, settings.log_format)
    if settings.database_url is None:
        print("DATABASE_URL is not set. Copy .env.example to .env and set it (see README).", file=sys.stderr)
        return 2

    records = build_catalogue_records()
    db = Database.from_settings(settings)
    try:
        async with db.session_factory() as session:
            repo = ProductRepository(session)
            if not args.verify_only:
                products = [to_product_create(r) for r in records]  # validates every record first
                report = await CatalogueSeeder(repo).seed(products, dry_run=args.dry_run)
                verb = "would be " if args.dry_run else ""
                print(
                    f"Catalogue of {report.total} products: {report.created} {verb}created, "
                    f"{report.updated} {verb}updated, {report.unchanged} unchanged."
                )
                if args.dry_run:
                    return 0  # nothing was written, nothing to verify
                await session.commit()

            summary = await ProductService(repo).catalogue_summary()
        print("Database record counts:")
        print(render_summary(summary))
        problems = verify_catalogue(summary, records)
        if problems:
            print("VERIFICATION FAILED:", file=sys.stderr)
            for problem in problems:
                print(f"  - {problem}", file=sys.stderr)
            return 1
        print("Verification OK: the database matches the catalogue definition.")
        return 0
    except Exception as exc:  # noqa: BLE001 - a CLI must turn any failure into a clear message
        # Type only: messages from drivers can contain hostnames or credentials.
        print(f"Could not complete the operation ({type(exc).__name__}).", file=sys.stderr)
        if args.verbose:
            traceback.print_exc()
        print("Is PostgreSQL running and migrated? Try: docker compose ps  and  alembic upgrade head", file=sys.stderr)
        return 2
    finally:
        await db.dispose()


def main(argv: list[str] | None = None) -> int:
    return asyncio.run(run(parse_args(argv)))


if __name__ == "__main__":
    sys.exit(main())
