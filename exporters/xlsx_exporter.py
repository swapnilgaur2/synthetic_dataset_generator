"""
exporters/xlsx_exporter.py
─────────────────────────────────────────────────────────────────────
CONCEPT: Excel Export with Auto-Fitted Columns and a Frozen Header
─────────────────────────────────────────────────────────────────────
Why not just df.to_excel(path) and stop there?
  That works, but produces a spreadsheet with default column widths
  (often too narrow for long incident descriptions) and no frozen
  header row — meaning the moment you scroll past row 1, you lose
  track of which column is which. For a 20,000-row file that's a
  real usability problem.

Key concept — pd.ExcelWriter as a context manager:
  Using `with pd.ExcelWriter(...) as writer:` ensures the file
  handle is properly flushed and closed when the block exits, even
  if an exception occurs partway through. This is the same pattern
  as `with open(...) as f:` — never manually call writer.save() or
  writer.close() outside this pattern; the context manager does it
  for you safely.

Key concept — accessing the underlying openpyxl worksheet:
  pd.ExcelWriter wraps openpyxl. After writing the DataFrame, you
  can reach into writer.sheets["SheetName"] to get the actual
  openpyxl Worksheet object and apply formatting (column widths,
  freeze panes) that pandas itself doesn't expose.

Key concept — freeze_panes:
  Setting ws.freeze_panes = "A2" freezes everything above and to
  the left of cell A2 — in practice this locks row 1 (the header)
  in place while the rest of the sheet scrolls. This is the same
  as Excel's View → Freeze Panes → Freeze Top Row.
─────────────────────────────────────────────────────────────────────
"""

from pathlib import Path
import pandas as pd


def export_xlsx(df: pd.DataFrame, output_path: str | Path) -> Path:
    """
    Write DataFrame to Excel (.xlsx) with auto-fitted column widths
    and a frozen header row.

    Args:
        df:          The generated incidents DataFrame
        output_path: File path (string or Path object)

    Returns:
        Resolved Path to the written file

    Key decisions:
      - engine='openpyxl': the only xlsx engine that lets us
        reach into the worksheet after writing to adjust formatting
      - index=False: don't write the pandas row index as a column
      - Column width = longest value length in that column + a
        small padding, capped at 60 characters so a single very
        long description doesn't blow out the whole sheet
      - freeze_panes='A2': keeps the header visible while scrolling
        through thousands of rows
    """
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)

    with pd.ExcelWriter(path, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name="Incidents")
        ws = writer.sheets["Incidents"]

        # Freeze the header row so column labels stay visible
        # while scrolling through long datasets
        ws.freeze_panes = "A2"

        # Auto-fit column widths based on the longest cell in
        # each column (including the header itself)
        for col_cells in ws.columns:
            max_len = max(
                len(str(cell.value)) if cell.value is not None else 0
                for cell in col_cells
            )
            col_letter = col_cells[0].column_letter
            # +4 gives a little breathing room beyond the exact
            # text length; 60 is a hard cap so one giant description
            # field doesn't make the column unreadably wide
            ws.column_dimensions[col_letter].width = min(max_len + 4, 60)

    return path