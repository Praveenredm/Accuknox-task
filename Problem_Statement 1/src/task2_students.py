"""Task 2: Fetch student test scores from an API, compute averages, and create bar charts."""

from __future__ import annotations

import argparse
import statistics
from pathlib import Path
from typing import Any

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

from src.api_client import fetch_json_with_fallback
from src.database import DEFAULT_DB_PATH, DatabaseManager, PROJECT_ROOT, StudentRecord
from src.formatting import format_table

DEFAULT_STUDENTS_API_URL = "https://raw.githubusercontent.com/stivenson/students-api/master/students.json"
DEFAULT_STUDENTS_CACHE = PROJECT_ROOT / "data" / "students_api_cache.json"
DEFAULT_PERFORMANCE_CSV = PROJECT_ROOT / "data" / "students_performance.csv"
DEFAULT_OUTPUT_DIR = PROJECT_ROOT / "output"


def parse_students_payload(payload: dict[str, Any]) -> list[StudentRecord]:
    """Parse student JSON payload into normalized StudentRecord objects."""
    raw_students = payload.get("students", [])
    records: list[StudentRecord] = []
    for item in raw_students:
        student_id = int(item["id"])
        name = str(item.get("name") or "").strip()
        if not name:
            continue
        grades = tuple(float(g) for g in (item.get("grades") or []))
        age_raw = item.get("yearsOld")
        age = int(age_raw) if isinstance(age_raw, int) else None
        records.append(
            StudentRecord(
                student_id=student_id,
                name=name,
                age=age,
                active=bool(item.get("active", True)),
                favorite_color=str(item.get("color")) if item.get("color") else None,
                scores=grades,
            )
        )
    return records


def create_student_averages_chart(
    rows: list[Any],
    cohort_avg: float,
    output_path: Path,
) -> Path:
    """Render and save a bar chart of average test scores per student."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    names = [r["name"] for r in rows]
    averages = [float(r["average_score"]) for r in rows]
    colors = ["#2563EB" if r["active"] else "#94A3B8" for r in rows]

    fig, ax = plt.subplots(figsize=(9, 5.2), dpi=150)
    bars = ax.bar(names, averages, color=colors, width=0.58, edgecolor="#1E293B", linewidth=0.8)

    ax.axhline(
        cohort_avg,
        color="#DC2626",
        linestyle="--",
        linewidth=1.6,
        label=f"Cohort Average ({cohort_avg:.2f})",
    )

    for bar, avg in zip(bars, averages):
        ax.text(
            bar.get_x() + bar.get_width() / 2,
            bar.get_height() + 0.10,
            f"{avg:.2f}",
            ha="center",
            va="bottom",
            fontsize=9.5,
            fontweight="bold",
            color="#0F172A",
            bbox=dict(facecolor="white", edgecolor="none", alpha=0.88, pad=1.2),
            zorder=5,
        )

    ax.set_title("Student Average Test Scores (External Students JSON API)", fontsize=13, fontweight="bold", pad=14)
    ax.set_xlabel("Student Name", fontsize=10.5, labelpad=8)
    ax.set_ylabel("Average Score (0 - 5.0 Scale)", fontsize=10.5, labelpad=8)
    ax.set_ylim(0, max(averages + [cohort_avg, 5.0]) + 1.2)
    ax.grid(axis="y", linestyle=":", alpha=0.55)
    ax.set_axisbelow(True)

    # Custom legend entries for Active vs Inactive students + Cohort Average line
    from matplotlib.patches import Patch
    handles, labels = ax.get_legend_handles_labels()
    handles.extend([
        Patch(facecolor="#2563EB", edgecolor="#1E293B", label="Active Student"),
        Patch(facecolor="#94A3B8", edgecolor="#1E293B", label="Inactive Student"),
    ])
    ax.legend(handles=handles, loc="upper right", ncol=3, frameon=True, fontsize=9)

    fig.tight_layout()
    fig.savefig(output_path)
    plt.close(fig)
    return output_path


def analyze_performance_dataset(csv_path: Path, output_path: Path) -> dict[str, Any] | None:
    """Compute subject-level score averages from the 1,000-student performance CSV and chart them."""
    if not csv_path.exists():
        return None

    df = pd.read_csv(csv_path)
    score_cols = ["math score", "reading score", "writing score"]
    overall_means = {col: round(float(df[col].mean()), 2) for col in score_cols}
    grouped = df.groupby("test preparation course")[score_cols].mean().round(2)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    subjects = ["Math", "Reading", "Writing"]
    completed_vals = [float(grouped.loc["completed", col]) for col in score_cols]
    none_vals = [float(grouped.loc["none", col]) for col in score_cols]

    x = range(len(subjects))
    width = 0.34

    fig, ax = plt.subplots(figsize=(8.8, 5.2), dpi=150)
    b1 = ax.bar([i - width / 2 for i in x], completed_vals, width, label="Test Prep: Completed", color="#059669")
    b2 = ax.bar([i + width / 2 for i in x], none_vals, width, label="Test Prep: None", color="#D97706")

    for bars in (b1, b2):
        for bar in bars:
            h = bar.get_height()
            ax.text(
                bar.get_x() + bar.get_width() / 2,
                h + 1.0,
                f"{h:.1f}",
                ha="center",
                va="bottom",
                fontsize=9,
                fontweight="bold",
            )

    ax.set_title("Average Exam Scores by Test Preparation (n = 1,000 Students)", fontsize=13, fontweight="bold", pad=14)
    ax.set_xticks(list(x))
    ax.set_xticklabels(subjects, fontsize=10.5)
    ax.set_ylabel("Average Score (0 - 100 Scale)", fontsize=10.5)
    ax.set_ylim(0, 100)
    ax.grid(axis="y", linestyle=":", alpha=0.55)
    ax.set_axisbelow(True)
    ax.legend(loc="upper right", frameon=True)

    fig.tight_layout()
    fig.savefig(output_path)
    plt.close(fig)

    return {
        "row_count": len(df),
        "overall_means": overall_means,
        "chart_path": str(output_path),
    }


def run_students_pipeline(
    db_path: Path = DEFAULT_DB_PATH,
    api_url: str = DEFAULT_STUDENTS_API_URL,
    cache_path: Path = DEFAULT_STUDENTS_CACHE,
    performance_csv: Path = DEFAULT_PERFORMANCE_CSV,
    output_dir: Path = DEFAULT_OUTPUT_DIR,
    force_offline: bool = False,
) -> dict[str, Any]:
    """Fetch student scores from API, calculate averages, persist to SQLite, and render bar charts."""
    db = DatabaseManager(db_path)
    db.initialize_schema()

    fetch_result = fetch_json_with_fallback(
        api_url,
        fallback_path=cache_path,
        force_offline=force_offline,
    )
    records = parse_students_payload(fetch_result.payload)
    stats = db.upsert_students(records)
    status = "fallback" if fetch_result.used_fallback else "success"
    db.log_ingestion(
        pipeline_name="task2_students_api",
        source=fetch_result.source,
        stats=stats,
        status=status,
        notes=fetch_result.error_detail,
    )

    rows = db.fetch_student_averages()
    all_raw_scores = [score for rec in records for score in rec.scores]
    cohort_avg = float(rows[0]["cohort_average"]) if rows else 0.0
    score_median = statistics.median(all_raw_scores) if all_raw_scores else 0.0
    score_stdev = statistics.pstdev(all_raw_scores) if all_raw_scores else 0.0

    chart_path = create_student_averages_chart(
        rows=rows,
        cohort_avg=cohort_avg,
        output_path=output_dir / "student_scores_chart.png",
    )
    perf_summary = analyze_performance_dataset(
        csv_path=performance_csv,
        output_path=output_dir / "students_performance_chart.png",
    )

    table_rows = [
        (
            r["performance_rank"],
            r["student_id"],
            r["name"],
            "Active" if r["active"] else "Inactive",
            r["test_count"],
            f"{r['average_score']:.2f}",
            f"{r['min_score']:.1f}",
            f"{r['max_score']:.1f}",
        )
        for r in rows
    ]

    print("\n=== Task 2: Student Test Scores Analysis & Bar Chart ===")
    print(f"API Source: {fetch_result.source} ({'cached fallback' if fetch_result.used_fallback else 'live HTTP'})")
    print(
        f"Cohort Average: {cohort_avg:.3f} | Median Raw Score: {score_median:.2f} | "
        f"Std Dev: {score_stdev:.3f}"
    )
    print(
        format_table(
            ["Rank", "ID", "Name", "Status", "Tests", "Avg", "Min", "Max"],
            table_rows,
        )
    )
    print(f"Saved primary bar chart -> {chart_path}")
    if perf_summary is not None:
        means = perf_summary["overall_means"]
        print(
            f"Supplementary CSV ({perf_summary['row_count']} students) Means -> "
            f"Math: {means['math score']}, Reading: {means['reading score']}, Writing: {means['writing score']}"
        )
        print(f"Saved supplementary bar chart -> {perf_summary['chart_path']}")

    return {
        "source": fetch_result.source,
        "used_fallback": fetch_result.used_fallback,
        "student_count": len(rows),
        "cohort_average": cohort_avg,
        "chart_path": str(chart_path),
        "performance_summary": perf_summary,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Analyze student test scores from API and plot bar chart.")
    parser.add_argument("--db", type=Path, default=DEFAULT_DB_PATH, help="Path to SQLite database.")
    parser.add_argument("--url", default=DEFAULT_STUDENTS_API_URL, help="Students JSON API URL.")
    parser.add_argument("--offline", action="store_true", help="Use cached JSON instead of HTTP.")
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR, help="Chart output directory.")
    args = parser.parse_args()

    run_students_pipeline(
        db_path=args.db,
        api_url=args.url,
        output_dir=args.output_dir,
        force_offline=args.offline,
    )


if __name__ == "__main__":
    main()
