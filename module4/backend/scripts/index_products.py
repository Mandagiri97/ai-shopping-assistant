"""Index the PostgreSQL product catalogue into ChromaDB (safe to run repeatedly).

Run from the backend/ folder:

    python -m scripts.index_products                 # index new/changed products, drop stale entries
    python -m scripts.index_products --dry-run       # report what would change; embeds and writes nothing
    python -m scripts.index_products --verify-only   # compare PostgreSQL with the index; changes nothing
    python -m scripts.index_products --force         # re-embed every product
    python -m scripts.index_products --rebuild       # empty the ChromaDB collection, then index everything
    python -m scripts.index_products --batch-size 64

PostgreSQL is only read. Exit codes: 0 = OK, 1 = indexing incomplete or verification failed,
2 = could not run (configuration, database, model or ChromaDB problem).
"""
from __future__ import annotations

import argparse
import asyncio
import sys
import traceback

from app.core.config import get_settings
from app.core.database import Database
from app.core.exceptions import AppError
from app.core.logging import configure_logging
from app.repositories.product_repository import ProductRepository
from app.services.product_indexer import IndexReport, ProductIndexer, VerifyReport
from app.services.product_service import ProductService
from app.vectorstore.chroma_store import ChromaProductStore
from app.vectorstore.embedder import SentenceTransformerEmbedder


def _batch_size(value: str) -> int:
    number = int(value)
    if not 1 <= number <= 512:
        raise argparse.ArgumentTypeError("must be between 1 and 512")
    return number


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="python -m scripts.index_products", description=__doc__.split("\n")[0])
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="report what would change; write nothing")
    mode.add_argument("--verify-only", action="store_true", help="only compare PostgreSQL with the index")
    mode.add_argument("--rebuild", action="store_true", help="empty the vector collection first, then index all")
    parser.add_argument("--force", action="store_true", help="re-embed every product, even unchanged ones")
    parser.add_argument("--batch-size", type=_batch_size, default=None, help="products per embedding batch")
    parser.add_argument("--verbose", action="store_true", help="print the full error traceback on failure")
    return parser.parse_args(argv)


def render_index_report(report: IndexReport) -> str:
    verb = "would be " if report.dry_run else ""
    lines = [
        f"Products in PostgreSQL : {report.total_products}",
        f"  {verb}embedded        : {report.embedded}",
        f"  unchanged            : {report.unchanged}",
        f"  stale {verb}removed   : {report.deleted_stale}",
    ]
    if report.failed:
        lines.append(f"  FAILED               : {len(report.failed)} ({', '.join(report.failed[:5])}...)")
    return "\n".join(lines)


def render_verify_report(report: VerifyReport) -> str:
    lines = [f"PostgreSQL products: {report.db_count}   indexed: {report.index_count}"]
    for label, ids in (("missing from index", report.missing), ("outdated in index", report.outdated),
                       ("stale (not in PostgreSQL)", report.stale)):
        if ids:
            lines.append(f"  {label}: {len(ids)} ({', '.join(ids[:5])}{'...' if len(ids) > 5 else ''})")
    return "\n".join(lines)


async def run(args: argparse.Namespace) -> int:
    settings = get_settings()
    configure_logging(settings.log_level, settings.log_format)
    if settings.database_url is None:
        print("DATABASE_URL is not set. Copy .env.example to .env and set it (see README).", file=sys.stderr)
        return 2

    batch_size = args.batch_size or settings.embedding_batch_size
    db = Database.from_settings(settings)
    try:
        embedder = SentenceTransformerEmbedder.from_settings(settings, batch_size=batch_size)
        store = ChromaProductStore.from_settings(settings, embedding_model=embedder.model_name)
        if args.rebuild:
            await asyncio.to_thread(store.reset)
            print("Vector collection emptied (PostgreSQL untouched).")

        async with db.session_factory() as session:
            indexer = ProductIndexer(
                ProductService(ProductRepository(session)), embedder, store, batch_size=batch_size
            )
            if args.verify_only:
                verify = await indexer.verify()
                print(render_verify_report(verify))
                print("Verification OK." if verify.ok else "VERIFICATION FAILED: run python -m scripts.index_products")
                return 0 if verify.ok else 1

            if not args.dry_run:
                print(f"Embedding model: {embedder.model_name} (the first run downloads it; this can take a while)")
            report = await indexer.index(dry_run=args.dry_run, force=args.force)
            print(render_index_report(report))
            if args.dry_run:
                return 0
            if not report.ok:
                print("INDEXING INCOMPLETE: some products failed. Fix the cause and run again.", file=sys.stderr)
                return 1
            verify = await indexer.verify()
            print(render_verify_report(verify))
            if not verify.ok:
                print("VERIFICATION FAILED after indexing.", file=sys.stderr)
                return 1
            print("Indexing OK: the vector index matches PostgreSQL.")
            return 0
    except AppError as exc:  # our own errors carry safe, readable messages
        print(f"Could not complete the operation: {exc.message}", file=sys.stderr)
        if args.verbose:
            traceback.print_exc()
        return 2
    except Exception as exc:  # noqa: BLE001 - a CLI must turn any failure into a clear message
        print(f"Could not complete the operation ({type(exc).__name__}).", file=sys.stderr)
        if args.verbose:
            traceback.print_exc()
        print("Is PostgreSQL running and seeded? Try: docker compose ps  and  python -m scripts.seed_catalogue", file=sys.stderr)
        return 2
    finally:
        await db.dispose()


def main(argv: list[str] | None = None) -> int:
    return asyncio.run(run(parse_args(argv)))


if __name__ == "__main__":
    sys.exit(main())
