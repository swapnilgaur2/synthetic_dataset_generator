"""
main.py
─────────────────────────────────────────────────────────────────────
CONCEPT: Orchestrator — The Entry Point That Wires Everything Together
─────────────────────────────────────────────────────────────────────
main.py is not a logic module. It does no sampling, no date
generation, no validation. Its only job is to:
  1. Load config
  2. Instantiate all modules
  3. Call them in the right order
  4. Report progress

This is the Orchestrator pattern — a thin layer that coordinates
other well-defined modules. It's the conductor, not the musician.

Key concept — centralized logging:
  Every step below now logs through the shared logger instead of
  print(). This means a full record of every generation run —
  including exact timestamps and any failures — persists in
  logs/generation_YYYYMMDD.log, even if no one is watching the
  terminal when it runs.

Key concept — generate as list, convert to DataFrame once:
  We build a Python list of dicts, then call pd.DataFrame() once
  at the end. This is much faster than appending rows to a
  DataFrame one at a time (which copies the entire DataFrame
  on each append — O(n²) time complexity).
─────────────────────────────────────────────────────────────────────
"""
import pandas as pd
from pathlib import Path

from generator.config_loader import load_config
from generator.sampler import Sampler
from generator.date_engine import DateEngine
from generator.row_builder import RowBuilder
from generator.noise_injector import NoiseInjector
from generator.validator import Validator
from generator.logger import get_logger
from exporters.csv_exporter  import export_csv
from exporters.xlsx_exporter import export_xlsx
from exporters.jsonl_exporter import export_jsonl

log = get_logger("main")

# Columns where noise injection makes sense
# (don't inject noise into IDs, dates, or categorical fields)
NOISE_COLUMNS = [
    "incident_description", "root_cause",
    "resolution_summary",   "corrective_action",
]


def generate(
    n_rows:      int  = 20_000,
    seed:        int  = 42,
    apply_noise: bool = True,
    output_dir:  str  = "output",
    formats:     list[str] | None = None,
    progress_cb  = None,
) -> tuple[pd.DataFrame, object]:
    """
    Main generation pipeline. Can be called from CLI or Streamlit UI.

    Args:
        n_rows:      Number of rows to generate
        seed:        Random seed for reproducibility
        apply_noise: Whether to apply noise injection
        output_dir:  Folder where output files are saved
        formats:     List of formats: ['csv', 'xlsx', 'jsonl']
        progress_cb: Optional callback(current, total) for UI progress

    Returns:
        (DataFrame, ValidationResult)
    """
    if formats is None:
        formats = ["csv", "xlsx", "jsonl"]

    log.info(
        f"Generation requested: n_rows={n_rows:,}, seed={seed}, "
        f"noise={apply_noise}, formats={formats}, output_dir='{output_dir}'"
    )

    try:
        log.info("Loading configuration...")
        cfg = load_config()
    except Exception:
        log.critical("Configuration failed to load — cannot proceed.", exc_info=True)
        raise

    try:
        log.info(f"Initialising modules (seed={seed})...")
        sampler      = Sampler(cfg, seed=seed)
        date_engine  = DateEngine(cfg)
        row_builder  = RowBuilder(cfg, sampler, date_engine)
        noise        = NoiseInjector(cfg)
        validator    = Validator(cfg)
    except Exception:
        log.critical("Module instantiation failed — cannot proceed.", exc_info=True)
        raise

    log.info(f"Generating {n_rows:,} rows...")
    rows = []
    try:
        for i in range(n_rows):
            row = row_builder.build(i)

            # Apply noise to text columns
            if apply_noise:
                for col in NOISE_COLUMNS:
                    if col in row and row[col]:
                        row[col] = noise.inject(row[col])

            rows.append(row)

            # Progress reporting every 2,000 rows
            if (i + 1) % 2_000 == 0:
                log.info(f"{i + 1:,} / {n_rows:,} rows generated...")
                if progress_cb:
                    progress_cb(i + 1, n_rows)

    except Exception:
        # log row count reached before failure — critical for
        # diagnosing exactly where in a long run something broke
        log.error(
            f"Generation failed after {len(rows):,} of {n_rows:,} rows.",
            exc_info=True
        )
        raise

    log.info("Converting to DataFrame...")
    df = pd.DataFrame(rows)
    log.info(f"DataFrame built successfully: {len(df):,} rows, {len(df.columns)} columns")

    log.info("Running validation...")
    try:
        validation_result = validator.validate(df)
    except Exception:
        log.error("Validator itself raised an exception.", exc_info=True)
        raise

    log.info(validation_result.summary)
    if validation_result.errors:
        for err in validation_result.errors:
            log.error(f"Validation error: {err}")
    if validation_result.warnings:
        for warn in validation_result.warnings:
            log.warning(f"Validation warning: {warn}")

    # Export
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    base_name = f"supply_chain_incidents_{n_rows}"

    try:
        if "csv" in formats:
            p = export_csv(df, out / f"{base_name}.csv")
            log.info(f"CSV exported -> {p}")

        if "xlsx" in formats:
            p = export_xlsx(df, out / f"{base_name}.xlsx")
            log.info(f"XLSX exported -> {p}")

        if "jsonl" in formats:
            p = export_jsonl(df, out / f"{base_name}.jsonl")
            log.info(f"JSONL exported -> {p}")
    except Exception:
        log.error("Export step failed — data was generated but not fully saved.", exc_info=True)
        raise

    log.info(f"Generation complete: {n_rows:,} rows exported to '{output_dir}/'")
    return df, validation_result


if __name__ == "__main__":
    generate()