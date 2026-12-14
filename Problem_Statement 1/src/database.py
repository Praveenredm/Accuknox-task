"""SQLite database repository layer with schema initialization, transactions, and analytics."""

from __future__ import annotations

import sqlite3
from contextlib import closing, contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterator, Optional

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DB_PATH = PROJECT_ROOT / "data" / "project.db"
SCHEMA_PATH = PROJECT_ROOT / "sql" / "schema.sql"


@dataclass(frozen=True)
class BookRecord:
    """Normalized book entity extracted from an external REST API."""

    work_key: str
    title: str
    authors: tuple[tuple[Optional[str], str], ...]
    publication_year: Optional[int]
    edition_count: int = 1
    primary_subject: Optional[str] = None


@dataclass(frozen=True)
class StudentRecord:
    """Normalized student profile and numeric test scores."""

    student_id: int
    name: str
    age: Optional[int]
    active: bool
    favorite_color: Optional[str]
    scores: tuple[float, ...]


@dataclass(frozen=True)
class UserRecord:
    """Validated user record parsed from CSV input."""

    external_id: Optional[int]
    name: str
    username: Optional[str]
    email: str
    phone: Optional[str] = None
    website: Optional[str] = None
    city: Optional[str] = None
    company: Optional[str] = None


@dataclass
class IngestionStats:
    """Counters summarizing an ingestion transaction."""

    processed: int = 0
    inserted: int = 0
    updated: int = 0
    skipped: int = 0
    errors: list[str] = field(default_factory=list)


class DatabaseManager:
    """Manages SQLite connections, relational schema, upserts, and analytical queries."""

    def __init__(self, db_path: Path | str = DEFAULT_DB_PATH, schema_path: Path = SCHEMA_PATH) -> None:
        self.db_path = Path(db_path)
        self.schema_path = Path(schema_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        return conn

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        """Yield a connection wrapped in an atomic transaction."""
        conn = self._connect()
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def initialize_schema(self) -> None:
        """Execute DDL statements from sql/schema.sql to create tables, triggers, and views."""
        ddl = self.schema_path.read_text(encoding="utf-8")
        with closing(self._connect()) as conn:
            conn.executescript(ddl)
            conn.commit()

    def upsert_books(self, records: list[BookRecord]) -> IngestionStats:
        """Atomically insert or update books and their many-to-many author relationships."""
        stats = IngestionStats(processed=len(records))
        with self.transaction() as conn:
            for book in records:
                existing = conn.execute(
                    "SELECT id FROM books WHERE work_key = ?", (book.work_key,)
                ).fetchone()

                if existing is None:
                    cur = conn.execute(
                        """
                        INSERT INTO books (work_key, title, publication_year, edition_count, primary_subject)
                        VALUES (?, ?, ?, ?, ?)
                        """,
                        (
                            book.work_key,
                            book.title,
                            book.publication_year,
                            book.edition_count,
                            book.primary_subject,
                        ),
                    )
                    book_id = cur.lastrowid
                    stats.inserted += 1
                else:
                    book_id = existing["id"]
                    conn.execute(
                        """
                        UPDATE books
                        SET title = ?,
                            publication_year = ?,
                            edition_count = ?,
                            primary_subject = ?
                        WHERE id = ?
                        """,
                        (
                            book.title,
                            book.publication_year,
                            book.edition_count,
                            book.primary_subject,
                            book_id,
                        ),
                    )
                    conn.execute("DELETE FROM book_authors WHERE book_id = ?", (book_id,))
                    stats.updated += 1

                for order_idx, (author_key, author_name) in enumerate(book.authors, start=1):
                    author_id = self._get_or_create_author(conn, author_key, author_name)
                    conn.execute(
                        """
                        INSERT OR IGNORE INTO book_authors (book_id, author_id, author_order)
                        VALUES (?, ?, ?)
                        """,
                        (book_id, author_id, order_idx),
                    )
        return stats

    @staticmethod
    def _get_or_create_author(
        conn: sqlite3.Connection, author_key: Optional[str], name: str
    ) -> int:
        row = conn.execute("SELECT id FROM authors WHERE name = ?", (name,)).fetchone()
        if row is not None:
            return int(row["id"])
        cur = conn.execute(
            "INSERT INTO authors (author_key, name) VALUES (?, ?)",
            (author_key, name),
        )
        return int(cur.lastrowid)

    def upsert_students(self, records: list[StudentRecord]) -> IngestionStats:
        """Atomically insert or update student profiles and normalized test scores."""
        stats = IngestionStats(processed=len(records))
        with self.transaction() as conn:
            for student in records:
                existing = conn.execute(
                    "SELECT id FROM students WHERE id = ?", (student.student_id,)
                ).fetchone()

                conn.execute(
                    """
                    INSERT INTO students (id, name, age, active, favorite_color)
                    VALUES (?, ?, ?, ?, ?)
                    ON CONFLICT(id) DO UPDATE SET
                        name = excluded.name,
                        age = excluded.age,
                        active = excluded.active,
                        favorite_color = excluded.favorite_color
                    """,
                    (
                        student.student_id,
                        student.name,
                        student.age,
                        1 if student.active else 0,
                        student.favorite_color,
                    ),
                )
                if existing is None:
                    stats.inserted += 1
                else:
                    stats.updated += 1

                conn.execute(
                    "DELETE FROM student_scores WHERE student_id = ?", (student.student_id,)
                )
                conn.executemany(
                    """
                    INSERT INTO student_scores (student_id, assessment_index, score)
                    VALUES (?, ?, ?)
                    """,
                    [
                        (student.student_id, idx, score)
                        for idx, score in enumerate(student.scores, start=1)
                    ],
                )
        return stats

    def upsert_users(self, records: list[UserRecord]) -> IngestionStats:
        """Atomically upsert CSV-imported users deduplicated by normalized email."""
        stats = IngestionStats(processed=len(records))
        with self.transaction() as conn:
            for user in records:
                existing = conn.execute(
                    "SELECT id FROM users WHERE email = ?", (user.email,)
                ).fetchone()

                conn.execute(
                    """
                    INSERT INTO users (external_id, name, username, email, phone, website, city, company)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(email) DO UPDATE SET
                        external_id = COALESCE(excluded.external_id, users.external_id),
                        name = excluded.name,
                        username = excluded.username,
                        phone = excluded.phone,
                        website = excluded.website,
                        city = excluded.city,
                        company = excluded.company
                    """,
                    (
                        user.external_id,
                        user.name,
                        user.username,
                        user.email,
                        user.phone,
                        user.website,
                        user.city,
                        user.company,
                    ),
                )
                if existing is None:
                    stats.inserted += 1
                else:
                    stats.updated += 1
        return stats

    def log_ingestion(
        self,
        pipeline_name: str,
        source: str,
        stats: IngestionStats,
        status: str,
        notes: Optional[str] = None,
    ) -> None:
        """Persist an audit entry for a pipeline execution."""
        with self.transaction() as conn:
            conn.execute(
                """
                INSERT INTO ingestion_logs (
                    pipeline_name, source, records_processed, records_inserted,
                    records_updated, records_skipped, status, notes
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    pipeline_name,
                    source,
                    stats.processed,
                    stats.inserted,
                    stats.updated,
                    stats.skipped,
                    status,
                    notes,
                ),
            )

    def fetch_books(
        self,
        limit: Optional[int] = None,
        author: Optional[str] = None,
        year_after: Optional[int] = None,
    ) -> list[sqlite3.Row]:
        """Query books with aggregated author names from v_books_summary."""
        clauses: list[str] = []
        params: list[object] = []
        if author:
            clauses.append("LOWER(authors) LIKE ?")
            params.append(f"%{author.strip().lower()}%")
        if year_after is not None:
            clauses.append("publication_year >= ?")
            params.append(year_after)

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        limit_sql = "LIMIT ?" if limit is not None else ""
        if limit is not None:
            params.append(limit)

        query = f"""
            SELECT id, work_key, title, authors, publication_year, edition_count, primary_subject
            FROM v_books_summary
            {where_sql}
            ORDER BY edition_count DESC, title ASC
            {limit_sql}
        """
        with closing(self._connect()) as conn:
            return conn.execute(query, params).fetchall()

    def fetch_student_averages(self) -> list[sqlite3.Row]:
        """Return per-student averages, cohort average, and rank from v_student_averages."""
        with closing(self._connect()) as conn:
            return conn.execute(
                """
                SELECT student_id, name, age, active, test_count,
                       average_score, min_score, max_score, cohort_average, performance_rank
                FROM v_student_averages
                ORDER BY performance_rank ASC, name ASC
                """
            ).fetchall()

    def fetch_users(self, limit: Optional[int] = None, city: Optional[str] = None) -> list[sqlite3.Row]:
        """Query imported users from the users table."""
        clauses: list[str] = []
        params: list[object] = []
        if city:
            clauses.append("LOWER(city) = ?")
            params.append(city.strip().lower())

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        limit_sql = "LIMIT ?" if limit is not None else ""
        if limit is not None:
            params.append(limit)

        query = f"""
            SELECT id, external_id, name, username, email, phone, website, city, company
            FROM users
            {where_sql}
            ORDER BY COALESCE(external_id, id) ASC
            {limit_sql}
        """
        with closing(self._connect()) as conn:
            return conn.execute(query, params).fetchall()

    def fetch_ingestion_logs(self, limit: int = 10) -> list[sqlite3.Row]:
        """Retrieve recent pipeline audit entries."""
        with closing(self._connect()) as conn:
            return conn.execute(
                """
                SELECT id, pipeline_name, source, records_processed, records_inserted,
                       records_updated, records_skipped, status, notes, executed_at
                FROM ingestion_logs
                ORDER BY id DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
