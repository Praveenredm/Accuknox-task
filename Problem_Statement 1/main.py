"""Unified CLI entry point for all Problem Statement 1 pipelines."""

from __future__ import annotations

import argparse
from pathlib import Path

from src.database import DEFAULT_DB_PATH, DatabaseManager
from src.formatting import format_table
from src.task1_books import run_books_pipeline
from src.task2_students import DEFAULT_OUTPUT_DIR, run_students_pipeline
from src.task3_users_csv import DEFAULT_USERS_CSV, run_users_csv_pipeline


def show_logs(db_path: Path, limit: int = 10) -> None:
    """Display recent pipeline execution audit logs from SQLite."""
    db = DatabaseManager(db_path)
    db.initialize_schema()
    rows = db.fetch_ingestion_logs(limit=limit)
    table_rows = [
        (
            r["id"],
            r["pipeline_name"],
            r["records_processed"],
            r["records_inserted"],
            r["records_updated"],
            r["records_skipped"],
            r["status"],
            r["executed_at"],
        )
        for r in rows
    ]
    print("\n=== Pipeline Ingestion Audit Logs ===")
    print(
        format_table(
            ["Log ID", "Pipeline", "Processed", "Inserted", "Updated", "Skipped", "Status", "Executed At"],
            table_rows,
        )
    )


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Run API retrieval, student score visualization, and CSV-to-SQLite import tasks."
    )
    parser.add_argument(
        "command",
        nargs="?",
        default="all",
        choices=["all", "books", "students", "users", "logs"],
        help="Pipeline to execute (default: all).",
    )
    parser.add_argument("--db", type=Path, default=DEFAULT_DB_PATH, help="SQLite database path.")
    parser.add_argument("--csv", type=Path, default=DEFAULT_USERS_CSV, help="Users CSV path for Task 3.")
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR, help="Directory for charts.")
    parser.add_argument("--offline", action="store_true", help="Force cached JSON snapshots instead of HTTP.")
    args = parser.parse_args()

    if args.command in ("all", "books"):
        run_books_pipeline(db_path=args.db, force_offline=args.offline)
    if args.command in ("all", "students"):
        run_students_pipeline(db_path=args.db, output_dir=args.output_dir, force_offline=args.offline)
    if args.command in ("all", "users"):
        run_users_csv_pipeline(csv_path=args.csv, db_path=args.db)
    if args.command in ("all", "logs"):
        show_logs(db_path=args.db)


if __name__ == "__main__":
    main()
