"""Task 3: Validate and import user records from CSV into a SQLite database."""

from __future__ import annotations

import argparse
import csv
import re
from pathlib import Path
from typing import Any

from src.database import DEFAULT_DB_PATH, DatabaseManager, IngestionStats, PROJECT_ROOT, UserRecord
from src.formatting import format_table

DEFAULT_USERS_CSV = PROJECT_ROOT / "data" / "users.csv"
EMAIL_PATTERN = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")


def parse_users_csv(csv_path: Path) -> tuple[list[UserRecord], list[str]]:
    """
    Read user rows from a CSV file, validating name and email fields.

    Returns a tuple of (valid_records, validation_errors).
    """
    if not csv_path.exists():
        raise FileNotFoundError(f"CSV file not found: {csv_path}")

    valid_records: list[UserRecord] = []
    errors: list[str] = []
    seen_emails: set[str] = set()

    with csv_path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if not reader.fieldnames:
            raise ValueError(f"CSV file {csv_path} is empty or missing a header row.")

        normalized_fields = {f.strip().lower(): f for f in reader.fieldnames if f}
        if "name" not in normalized_fields or "email" not in normalized_fields:
            raise ValueError("CSV must contain at least 'name' and 'email' columns.")

        for line_num, row in enumerate(reader, start=2):
            clean = {k.strip().lower(): (v.strip() if v is not None else "") for k, v in row.items() if k}
            name = clean.get("name", "")
            email = clean.get("email", "").lower()

            if not name:
                errors.append(f"Line {line_num}: missing user name.")
                continue
            if not EMAIL_PATTERN.match(email):
                errors.append(f"Line {line_num}: invalid email '{email}'.")
                continue
            if email in seen_emails:
                errors.append(f"Line {line_num}: duplicate email '{email}' in CSV.")
                continue
            seen_emails.add(email)

            ext_id_raw = clean.get("id", "")
            external_id = int(ext_id_raw) if ext_id_raw.isdigit() else None

            valid_records.append(
                UserRecord(
                    external_id=external_id,
                    name=name,
                    username=clean.get("username") or None,
                    email=email,
                    phone=clean.get("phone") or None,
                    website=clean.get("website") or None,
                    city=clean.get("city") or None,
                    company=clean.get("company") or None,
                )
            )

    return valid_records, errors


def run_users_csv_pipeline(
    csv_path: Path = DEFAULT_USERS_CSV,
    db_path: Path = DEFAULT_DB_PATH,
    limit: int | None = None,
    city_filter: str | None = None,
) -> dict[str, Any]:
    """Import users from CSV into SQLite with validation and display stored rows."""
    db = DatabaseManager(db_path)
    db.initialize_schema()

    valid_records, validation_errors = parse_users_csv(csv_path)
    stats: IngestionStats = db.upsert_users(valid_records)
    stats.skipped = len(validation_errors)
    stats.processed = len(valid_records) + len(validation_errors)
    stats.errors.extend(validation_errors)

    notes = "; ".join(validation_errors) if validation_errors else None
    db.log_ingestion(
        pipeline_name="task3_users_csv",
        source=str(csv_path),
        stats=stats,
        status="success",
        notes=notes,
    )

    rows = db.fetch_users(limit=limit, city=city_filter)
    table_rows = [
        (r["id"], r["name"], r["username"], r["email"], r["city"], r["company"])
        for r in rows
    ]

    print("\n=== Task 3: Users Imported from CSV into SQLite ===")
    print(f"CSV Source: {csv_path}")
    print(
        f"Import Summary -> Processed: {stats.processed}, Inserted: {stats.inserted}, "
        f"Updated: {stats.updated}, Skipped: {stats.skipped}"
    )
    if validation_errors:
        print("Validation Warnings:", " | ".join(validation_errors))
    print(format_table(["DB ID", "Name", "Username", "Email", "City", "Company"], table_rows))

    return {
        "source": str(csv_path),
        "processed": stats.processed,
        "inserted": stats.inserted,
        "updated": stats.updated,
        "skipped": stats.skipped,
        "displayed_count": len(rows),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Import users from CSV into SQLite.")
    parser.add_argument("--csv", type=Path, default=DEFAULT_USERS_CSV, help="Path to users CSV file.")
    parser.add_argument("--db", type=Path, default=DEFAULT_DB_PATH, help="Path to SQLite database.")
    parser.add_argument("--limit", type=int, default=None, help="Limit displayed rows.")
    parser.add_argument("--city", default=None, help="Filter displayed users by city.")
    args = parser.parse_args()

    run_users_csv_pipeline(
        csv_path=args.csv,
        db_path=args.db,
        limit=args.limit,
        city_filter=args.city,
    )


if __name__ == "__main__":
    main()
