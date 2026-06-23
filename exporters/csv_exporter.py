"""
exporters/csv_exporter.py
─────────────────────────────────────────────────────────────────────
CONCEPT: Single-Responsibility Exporters
─────────────────────────────────────────────────────────────────────
Each exporter does exactly one thing: take a DataFrame and write
it to a file in a specific format. No generation logic lives here.

Why separate exporter modules instead of one export function?
  - Adding a new format (e.g. Parquet) means adding one file,
    not modifying existing code (Open/Closed Principle)
  - Each format has unique concerns (CSV encoding, Excel column
    widths, JSONL structure) that shouldn't mix in one function
  - The CLI and Streamlit UI can selectively import only the
    exporters the user asked for
─────────────────────────────────────────────────────────────────────
"""

from pathlib import Path
import pandas as pd


def export_csv(df: pd.DataFrame, output_path: str | Path) -> Path:
    """
    Write DataFrame to CSV.

    Args:
        df:          The generated incidents DataFrame
        output_path: File path (string or Path object)

    Returns:
        Resolved Path to the written file

    Key decisions:
      - encoding='utf-8-sig': adds a BOM (Byte Order Mark) so Excel
        opens UTF-8 CSVs correctly without garbling special characters
      - index=False: don't write the pandas row index as a column
    """
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(path, index=False, encoding="utf-8-sig")
    return path