"""Task 1: Fetch books from an external REST API, store in SQLite, and display results."""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

from src.api_client import fetch_json_with_fallback
from src.database import BookRecord, DEFAULT_DB_PATH, DatabaseManager, PROJECT_ROOT
from src.formatting import format_table

DEFAULT_BOOKS_API_URL = "https://openlibrary.org/subjects/programming.json?limit=20"
DEFAULT_BOOKS_CACHE = PROJECT_ROOT / "data" / "books_api_cache.json"


def parse_books_payload(payload: dict[str, Any]) -> list[BookRecord]:
    """Transform Open Library subject JSON response into normalized BookRecord objects."""
    works = payload.get("works", [])
    records: list[BookRecord] = []
    for item in works:
        work_key = str(item.get("key") or "").strip()
        title = str(item.get("title") or "").strip()
        if not work_key or not title:
            continue

        raw_authors = item.get("authors") or []
        authors: list[tuple[str | None, str]] = []
        for author in raw_authors:
            name = str(author.get("name") or "").strip()
            if name:
                author_key = str(author.get("key")).strip() if author.get("key") else None
                authors.append((author_key, name))
        if not authors:
            authors.append((None, "Unknown Author"))

        raw_year = item.get("first_publish_year")
        pub_year: int | None = None
        if isinstance(raw_year, int) and 1000 <= raw_year <= 2100:
            pub_year = raw_year

        edition_count = int(item.get("edition_count") or 1)
        subjects = item.get("subject") or []
        primary_subject = str(subjects[0]).strip() if subjects else None

        records.append(
            BookRecord(
                work_key=work_key,
                title=title,
                authors=tuple(authors),
                publication_year=pub_year,
                edition_count=max(0, edition_count),
                primary_subject=primary_subject,
            )
        )
    return records


def run_books_pipeline(
    db_path: Path = DEFAULT_DB_PATH,
    api_url: str = DEFAULT_BOOKS_API_URL,
    cache_path: Path = DEFAULT_BOOKS_CACHE,
    force_offline: bool = False,
    limit: int | None = None,
    author_filter: str | None = None,
    year_after: int | None = None,
) -> dict[str, Any]:
    """Fetch books JSON, persist to SQLite, and display stored records."""
    db = DatabaseManager(db_path)
    db.initialize_schema()

    fetch_result = fetch_json_with_fallback(
        api_url,
        fallback_path=cache_path,
        force_offline=force_offline,
    )
    records = parse_books_payload(fetch_result.payload)
    stats = db.upsert_books(records)
    status = "fallback" if fetch_result.used_fallback else "success"
    db.log_ingestion(
        pipeline_name="task1_books_api",
        source=fetch_result.source,
        stats=stats,
        status=status,
        notes=fetch_result.error_detail,
    )

    rows = db.fetch_books(limit=limit, author=author_filter, year_after=year_after)
    table_rows = [
        (r["id"], r["title"], r["authors"], r["publication_year"], r["edition_count"])
        for r in rows
    ]

    print("\n=== Task 1: Books Retrieved from REST API & Stored in SQLite ===")
    print(f"Source: {fetch_result.source} ({'cached fallback' if fetch_result.used_fallback else 'live HTTP'})")
    print(
        f"Ingestion Summary -> Processed: {stats.processed}, "
        f"Inserted: {stats.inserted}, Updated: {stats.updated}"
    )
    print(format_table(["ID", "Title", "Author(s)", "Year", "Editions"], table_rows))

    return {
        "source": fetch_result.source,
        "used_fallback": fetch_result.used_fallback,
        "processed": stats.processed,
        "inserted": stats.inserted,
        "updated": stats.updated,
        "displayed_count": len(rows),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Fetch books from REST API and store in SQLite.")
    parser.add_argument("--db", type=Path, default=DEFAULT_DB_PATH, help="Path to SQLite database.")
    parser.add_argument("--url", default=DEFAULT_BOOKS_API_URL, help="Books REST API URL.")
    parser.add_argument("--offline", action="store_true", help="Use cached JSON instead of HTTP.")
    parser.add_argument("--limit", type=int, default=None, help="Limit displayed rows.")
    parser.add_argument("--author", default=None, help="Filter displayed books by author substring.")
    parser.add_argument("--year-after", type=int, default=None, help="Filter books published on/after year.")
    args = parser.parse_args()

    run_books_pipeline(
        db_path=args.db,
        api_url=args.url,
        force_offline=args.offline,
        limit=args.limit,
        author_filter=args.author,
        year_after=args.year_after,
    )


if __name__ == "__main__":
    main()
