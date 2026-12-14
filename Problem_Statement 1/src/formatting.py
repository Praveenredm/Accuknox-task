"""Shared ASCII table formatting utility for CLI output."""

from __future__ import annotations

from typing import Iterable, Sequence


def format_table(headers: Sequence[str], rows: Iterable[Sequence[object]], max_col_width: int = 42) -> str:
    """Render a clean bordered ASCII table with automatic column widths and truncation."""
    str_rows: list[list[str]] = []
    for row in rows:
        formatted_cells: list[str] = []
        for cell in row:
            text = "-" if cell is None or str(cell).strip() == "" else str(cell).strip()
            if len(text) > max_col_width:
                text = text[: max_col_width - 3] + "..."
            formatted_cells.append(text)
        str_rows.append(formatted_cells)

    widths = [len(h) for h in headers]
    for row in str_rows:
        for idx, cell in enumerate(row):
            widths[idx] = max(widths[idx], len(cell))

    def build_row(cells: Sequence[str]) -> str:
        padded = [cells[i].ljust(widths[i]) for i in range(len(headers))]
        return "| " + " | ".join(padded) + " |"

    separator = "+-" + "-+-".join("-" * w for w in widths) + "-+"
    lines = [separator, build_row(headers), separator]
    for row in str_rows:
        lines.append(build_row(row))
    lines.append(separator)
    return "\n".join(lines)
