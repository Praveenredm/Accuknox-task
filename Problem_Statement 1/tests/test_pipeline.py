"""Unit and integration tests for the API, visualization, and CSV-to-SQLite pipelines."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from src.api_client import fetch_json_with_fallback
from src.database import DEFAULT_DB_PATH, DatabaseManager
from src.task1_books import parse_books_payload, run_books_pipeline
from src.task2_students import parse_students_payload, run_students_pipeline
from src.task3_users_csv import parse_users_csv, run_users_csv_pipeline


class PipelineTestSuite(unittest.TestCase):
    """Verifies schema, idempotent upserts, validation, analytics, and chart generation."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_dir = Path(self._tmp.name)
        self.db_path = self.tmp_dir / "test.db"

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_books_pipeline_idempotent_upsert(self) -> None:
        first_run = run_books_pipeline(db_path=self.db_path, force_offline=True)
        self.assertEqual(first_run["inserted"], 20)
        self.assertEqual(first_run["updated"], 0)
        self.assertTrue(first_run["used_fallback"])

        second_run = run_books_pipeline(db_path=self.db_path, force_offline=True)
        self.assertEqual(second_run["inserted"], 0)
        self.assertEqual(second_run["updated"], 20)

        db = DatabaseManager(self.db_path)
        books = db.fetch_books(author="Knuth")
        self.assertEqual(len(books), 1)
        self.assertIn("Knuth", books[0]["authors"])

    def test_students_pipeline_averages_and_chart(self) -> None:
        output_dir = self.tmp_dir / "charts"
        summary = run_students_pipeline(
            db_path=self.db_path,
            output_dir=output_dir,
            force_offline=True,
        )
        self.assertEqual(summary["student_count"], 6)
        self.assertAlmostEqual(summary["cohort_average"], 3.933, places=2)
        chart_file = Path(summary["chart_path"])
        self.assertTrue(chart_file.exists())
        self.assertGreater(chart_file.stat().st_size, 1000)

        db = DatabaseManager(self.db_path)
        rows = db.fetch_student_averages()
        self.assertEqual(rows[0]["name"], "Jackson")
        self.assertAlmostEqual(rows[0]["average_score"], 5.0, places=2)

    def test_csv_users_validation_and_upsert(self) -> None:
        csv_file = self.tmp_dir / "users_sample.csv"
        csv_file.write_text(
            "id,name,username,email,city\n"
            "1,Alice Example,alice,Alice@Example.com,Berlin\n"
            "2,,missingname,missing@example.com,Paris\n"
            "3,Bad Email,bademail,not-an-email,London\n"
            "4,Duplicate Email,dup,alice@example.com,Berlin\n"
            "5,Bob Builder,bob,bob@example.org,Tokyo\n",
            encoding="utf-8",
        )
        records, errors = parse_users_csv(csv_file)
        self.assertEqual(len(records), 2)
        self.assertEqual(len(errors), 3)

        result = run_users_csv_pipeline(csv_path=csv_file, db_path=self.db_path)
        self.assertEqual(result["inserted"], 2)
        self.assertEqual(result["skipped"], 3)

        # Modify Alice's city and re-import to verify ON CONFLICT(email) DO UPDATE
        csv_file.write_text(
            "id,name,username,email,city\n"
            "1,Alice Example,alice,alice@example.com,Munich\n",
            encoding="utf-8",
        )
        result2 = run_users_csv_pipeline(csv_path=csv_file, db_path=self.db_path)
        self.assertEqual(result2["updated"], 1)
        db = DatabaseManager(self.db_path)
        users = db.fetch_users(city="Munich")
        self.assertEqual(len(users), 1)
        self.assertEqual(users[0]["email"], "alice@example.com")

    def test_offline_json_fallback_helper(self) -> None:
        cache = self.tmp_dir / "cache.json"
        cache.write_text(json.dumps({"works": []}), encoding="utf-8")
        res = fetch_json_with_fallback("https://invalid.example.test", fallback_path=cache, force_offline=True)
        self.assertTrue(res.used_fallback)
        self.assertEqual(res.payload, {"works": []})
        self.assertEqual(parse_books_payload(res.payload), [])
        self.assertEqual(parse_students_payload({"students": []}), [])


if __name__ == "__main__":
    unittest.main()
