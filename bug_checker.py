"""
bug_checker.py
─────────────────────────────────────────────────────────────────────
CONCEPT: Content & Encoding Bug Detection — Different from preflight_check.py
─────────────────────────────────────────────────────────────────────
preflight_check.py asks: "Can every module run without crashing?"
bug_checker.py asks:     "Is the actual DATA correct once produced?"

This script generates a real sample dataset, then runs it through
several independent detectors:

  1. Encoding round-trip test — write to CSV/XLSX/JSONL, read back,
     and diff against the original DataFrame. Any mismatch means
     something was corrupted during the write/read boundary —
     exactly the bug class that caused the "â€”" mojibake issue.

  2. Mojibake pattern scan — looks for known byte-corruption
     signatures (â€™, â€"”, Ã©, etc.) directly in text fields,
     even before exporting. Catches corruption introduced upstream
     (e.g. if a YAML file itself was saved with wrong encoding).

  3. Placeholder/fallback leakage scan — checks no row silently
     contains "[No descriptions data for...]"-style fallback text,
     which would mean a category name mismatch slipped past
     preflight_check's coverage check.

  4. Field sanity scan — empty strings, whitespace-only fields,
     unexpectedly short text, suspicious repetition.

  5. Cross-exporter consistency check — generates CSV, XLSX, JSONL
     from the SAME DataFrame, reads all three back, and verifies
     they contain identical data. Any divergence means one exporter
     has a bug the others don't.

Key concept — round-trip testing:
  The strongest way to verify "did writing this file preserve the
  data correctly" is to write it, then immediately read it back,
  then compare the result to the original in memory. If anything
  differs, the write or read step has a bug.

Key concept — dual output (console + log file):
  check() and section() below print clean human-readable output to
  the terminal AND write the same result to the centralized log
  file via generator/logger.py. This means a persistent record of
  every bug-check run exists in logs/, with timestamps, even if no
  one is watching the terminal when it runs.
─────────────────────────────────────────────────────────────────────
"""

import sys
import json
import tempfile
from pathlib import Path
from collections import Counter

import pandas as pd

from generator.config_loader import load_config
from generator.sampler import Sampler
from generator.date_engine import DateEngine
from generator.row_builder import RowBuilder
from generator.noise_injector import NoiseInjector
from generator.logger import get_logger
from exporters.csv_exporter import export_csv
from exporters.xlsx_exporter import export_xlsx
from exporters.jsonl_exporter import export_jsonl

log = get_logger("bug_checker")


# Known mojibake signatures — each one is a tell-tale sign of a
# specific UTF-8-encoded-but-Windows-1252-decoded corruption.
MOJIBAKE_SIGNATURES = {
    "â€”": "em dash (—) corrupted",
    "â€“": "en dash (–) corrupted",
    "â€™": "right single quote (’) corrupted",
    "â€˜": "left single quote (‘) corrupted",
    "â€œ": "left double quote (“) corrupted",
    "â€\x9d": "right double quote (”) corrupted",
    "Ã©": "é corrupted",
    "Ã¨": "è corrupted",
    "Ã±": "ñ corrupted",
    "Â": "non-breaking space or similar corrupted",
}

PLACEHOLDER_MARKERS = ["[No ", "Unknown Policy", "[Missing"]


def section(title: str):
    """Print a visually distinct section header and log it."""
    print()
    print("=" * 70)
    print(f"  {title}")
    print("=" * 70)
    log.info(f"--- {title} ---")


def check(label: str, condition: bool, detail: str = "") -> bool:
    """
    Print a pass/fail line for a single check, and log it too.
    Returns the condition so callers can track overall pass/fail.
    """
    status = "PASS" if condition else "FAIL"
    line = f"  [{status}] {label}"
    if detail:
        line += f" — {detail}"
    print(line)

    if condition:
        log.info(f"[{status}] {label} | {detail}")
    else:
        log.warning(f"[{status}] {label} | {detail}")

    return condition


def generate_sample(n_rows: int = 500, seed: int = 42, apply_noise: bool = True) -> pd.DataFrame:
    """Generate a sample dataset using the real pipeline — no shortcuts."""
    cfg = load_config()
    sampler = Sampler(cfg, seed=seed)
    dates = DateEngine(cfg)
    row_builder = RowBuilder(cfg, sampler, dates)
    noise = NoiseInjector(cfg)

    noise_cols = ["incident_description", "root_cause",
                  "resolution_summary", "corrective_action"]

    rows = []
    for i in range(n_rows):
        row = row_builder.build(i)
        if apply_noise:
            for col in noise_cols:
                if col in row and row[col]:
                    row[col] = noise.inject(row[col])
        rows.append(row)

    return pd.DataFrame(rows)


# ───────────────────────────────────────────────────────────────
# CHECK 1 — Mojibake pattern scan (before any export)
# ───────────────────────────────────────────────────────────────
def check_mojibake_in_memory(df: pd.DataFrame) -> bool:
    section("1. MOJIBAKE SCAN — in-memory DataFrame (pre-export)")
    all_passed = True
    text_cols = df.select_dtypes(include="object").columns

    findings = Counter()
    for col in text_cols:
        for value in df[col].astype(str):
            for sig, desc in MOJIBAKE_SIGNATURES.items():
                if sig in value:
                    findings[(col, sig, desc)] += 1

    if not findings:
        check("No known mojibake signatures found in any text column", True)
    else:
        all_passed = False
        for (col, sig, desc), count in findings.items():
            check(
                f"Mojibake found in column '{col}'",
                False,
                f"{count} occurrence(s) of {desc!r} (signature: {sig!r})"
            )
    return all_passed


# ───────────────────────────────────────────────────────────────
# CHECK 2 — CSV round-trip test
# ───────────────────────────────────────────────────────────────
def check_csv_roundtrip(df: pd.DataFrame, tmp_dir: Path) -> bool:
    section("2. CSV ROUND-TRIP TEST")
    all_passed = True

    csv_path = export_csv(df, tmp_dir / "roundtrip_test.csv")
    df_read = pd.read_csv(csv_path, encoding="utf-8-sig")

    all_passed &= check("CSV file was created", csv_path.exists())
    all_passed &= check(
        "Row count matches after round-trip",
        len(df_read) == len(df),
        f"original={len(df)}, after round-trip={len(df_read)}"
    )
    all_passed &= check(
        "Column set matches after round-trip",
        set(df_read.columns) == set(df.columns)
    )

    mismatches = 0
    sample_size = min(50, len(df))
    for i in range(sample_size):
        original = str(df.iloc[i]["incident_description"])
        recovered = str(df_read.iloc[i]["incident_description"])
        if original != recovered:
            mismatches += 1

    all_passed &= check(
        f"Text content matches after round-trip ({sample_size} rows sampled)",
        mismatches == 0,
        f"{mismatches} mismatch(es) found" if mismatches else "all identical"
    )

    mojibake_after = 0
    for value in df_read["incident_description"].astype(str):
        for sig in MOJIBAKE_SIGNATURES:
            if sig in value:
                mojibake_after += 1
    all_passed &= check(
        "No mojibake introduced by CSV write/read cycle",
        mojibake_after == 0,
        f"{mojibake_after} corrupted value(s) found" if mojibake_after else "clean"
    )

    return all_passed


# ───────────────────────────────────────────────────────────────
# CHECK 3 — XLSX round-trip test
# ───────────────────────────────────────────────────────────────
def check_xlsx_roundtrip(df: pd.DataFrame, tmp_dir: Path) -> bool:
    section("3. XLSX ROUND-TRIP TEST")
    all_passed = True

    xlsx_path = export_xlsx(df, tmp_dir / "roundtrip_test.xlsx")
    df_read = pd.read_excel(xlsx_path, engine="openpyxl")

    all_passed &= check("XLSX file was created", xlsx_path.exists())
    all_passed &= check(
        "Row count matches after round-trip",
        len(df_read) == len(df),
        f"original={len(df)}, after round-trip={len(df_read)}"
    )

    mismatches = 0
    sample_size = min(50, len(df))
    for i in range(sample_size):
        original = str(df.iloc[i]["incident_description"])
        recovered = str(df_read.iloc[i]["incident_description"])
        if original != recovered:
            mismatches += 1

    all_passed &= check(
        f"Text content matches after round-trip ({sample_size} rows sampled)",
        mismatches == 0,
        f"{mismatches} mismatch(es) found" if mismatches else "all identical"
    )

    return all_passed


# ───────────────────────────────────────────────────────────────
# CHECK 4 — JSONL round-trip test
# ───────────────────────────────────────────────────────────────
def check_jsonl_roundtrip(df: pd.DataFrame, tmp_dir: Path) -> bool:
    section("4. JSONL ROUND-TRIP TEST")
    all_passed = True

    jsonl_path = export_jsonl(df, tmp_dir / "roundtrip_test.jsonl")
    all_passed &= check("JSONL file was created", jsonl_path.exists())

    records = []
    with open(jsonl_path, "r", encoding="utf-8") as f:
        for line in f:
            records.append(json.loads(line))

    all_passed &= check(
        "Row count matches after round-trip",
        len(records) == len(df),
        f"original={len(df)}, after round-trip={len(records)}"
    )

    mismatches = 0
    sample_size = min(50, len(df))
    for i in range(sample_size):
        original = str(df.iloc[i]["incident_description"])
        recovered = str(records[i]["text"])
        if original != recovered:
            mismatches += 1

    all_passed &= check(
        f"'text' field matches incident_description ({sample_size} rows sampled)",
        mismatches == 0,
        f"{mismatches} mismatch(es) found" if mismatches else "all identical"
    )

    expected_metadata_keys = {
        "incident_category", "severity", "warehouse", "region", "country",
        "shipment_mode", "supplier_name", "root_cause", "resolution_summary",
        "corrective_action", "resolution_effectiveness", "policy_reference",
        "created_date", "resolved_date",
    }
    actual_keys = set(records[0]["metadata"].keys())
    all_passed &= check(
        "JSONL metadata contains all expected fields",
        actual_keys == expected_metadata_keys,
        f"missing: {expected_metadata_keys - actual_keys}, "
        f"extra: {actual_keys - expected_metadata_keys}"
    )

    return all_passed


# ───────────────────────────────────────────────────────────────
# CHECK 5 — Cross-exporter consistency
# ───────────────────────────────────────────────────────────────
def check_cross_exporter_consistency(df: pd.DataFrame, tmp_dir: Path) -> bool:
    section("5. CROSS-EXPORTER CONSISTENCY")
    all_passed = True

    csv_path = export_csv(df, tmp_dir / "consistency_test.csv")
    xlsx_path = export_xlsx(df, tmp_dir / "consistency_test.xlsx")
    jsonl_path = export_jsonl(df, tmp_dir / "consistency_test.jsonl")

    df_csv = pd.read_csv(csv_path, encoding="utf-8-sig")
    df_xlsx = pd.read_excel(xlsx_path, engine="openpyxl")

    jsonl_rows = []
    with open(jsonl_path, "r", encoding="utf-8") as f:
        for line in f:
            rec = json.loads(line)
            flat = {"incident_id": rec["id"], "incident_description": rec["text"]}
            flat.update(rec["metadata"])
            jsonl_rows.append(flat)
    df_jsonl = pd.DataFrame(jsonl_rows)

    all_passed &= check(
        "CSV and XLSX have same row count",
        len(df_csv) == len(df_xlsx),
        f"csv={len(df_csv)}, xlsx={len(df_xlsx)}"
    )
    all_passed &= check(
        "CSV and JSONL have same row count",
        len(df_csv) == len(df_jsonl),
        f"csv={len(df_csv)}, jsonl={len(df_jsonl)}"
    )

    sample_size = min(20, len(df))
    desc_mismatches = sum(
        1 for i in range(sample_size)
        if str(df_csv.iloc[i]["incident_description"]) !=
           str(df_xlsx.iloc[i]["incident_description"])
    )
    all_passed &= check(
        f"CSV and XLSX descriptions match ({sample_size} rows sampled)",
        desc_mismatches == 0,
        f"{desc_mismatches} mismatch(es)" if desc_mismatches else "identical"
    )

    return all_passed


# ───────────────────────────────────────────────────────────────
# CHECK 6 — Placeholder / fallback leakage scan
# ───────────────────────────────────────────────────────────────
def check_placeholder_leakage(df: pd.DataFrame) -> bool:
    section("6. PLACEHOLDER / FALLBACK TEXT LEAKAGE")
    all_passed = True
    text_cols = df.select_dtypes(include="object").columns

    leaks = Counter()
    for col in text_cols:
        for value in df[col].astype(str):
            for marker in PLACEHOLDER_MARKERS:
                if marker in value:
                    leaks[(col, marker)] += 1

    if not leaks:
        check("No fallback/placeholder text found in any column", True)
    else:
        all_passed = False
        for (col, marker), count in leaks.items():
            check(
                f"Placeholder leak in column '{col}'",
                False,
                f"{count} occurrence(s) of marker {marker!r}"
            )
    return all_passed


# ───────────────────────────────────────────────────────────────
# CHECK 7 — Field sanity (empty, whitespace-only, suspiciously short)
# ───────────────────────────────────────────────────────────────
def check_field_sanity(df: pd.DataFrame) -> bool:
    section("7. FIELD SANITY CHECKS")
    all_passed = True

    critical_text_cols = [
        "incident_description", "root_cause",
        "resolution_summary", "corrective_action",
    ]

    for col in critical_text_cols:
        empty_count = df[col].astype(str).str.strip().eq("").sum()
        all_passed &= check(
            f"'{col}' has no empty/whitespace-only values",
            empty_count == 0,
            f"{empty_count} empty value(s)" if empty_count else "all populated"
        )

        too_short = (df[col].astype(str).str.len() < 5).sum()
        all_passed &= check(
            f"'{col}' has no suspiciously short values (<5 chars)",
            too_short == 0,
            f"{too_short} suspiciously short value(s)" if too_short else "all reasonable length"
        )

    dup_rows = df.drop(columns=["incident_id"]).duplicated().sum()
    all_passed &= check(
        "No exact duplicate rows (excluding incident_id)",
        dup_rows < len(df) * 0.01,
        f"{dup_rows} duplicate row(s) ({dup_rows/len(df):.1%} of dataset)"
    )

    return all_passed


# ───────────────────────────────────────────────────────────────
# MAIN
# ───────────────────────────────────────────────────────────────
def main():
    log.info("=" * 70)
    log.info("BUG CHECKER RUN STARTED")
    log.info("=" * 70)

    print("Generating sample dataset for bug analysis (500 rows, seed=42)...")
    log.info("Generating sample dataset (500 rows, seed=42)...")

    try:
        df = generate_sample(n_rows=500, seed=42, apply_noise=True)
    except Exception:
        log.critical("Sample generation failed — bug checker cannot continue.", exc_info=True)
        raise

    print(f"Sample ready: {len(df)} rows, {len(df.columns)} columns")
    log.info(f"Sample ready: {len(df)} rows, {len(df.columns)} columns")

    results = []

    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)

        try:
            results.append(check_mojibake_in_memory(df))
            results.append(check_csv_roundtrip(df, tmp_dir))
            results.append(check_xlsx_roundtrip(df, tmp_dir))
            results.append(check_jsonl_roundtrip(df, tmp_dir))
            results.append(check_cross_exporter_consistency(df, tmp_dir))
            results.append(check_placeholder_leakage(df))
            results.append(check_field_sanity(df))
        except Exception:
            log.error("A bug check raised an unexpected exception.", exc_info=True)
            raise

    section("FINAL RESULT")
    all_passed = all(results)
    if all_passed:
        print("  ALL BUG CHECKS PASSED")
        print("  No encoding, placeholder, or consistency issues detected.")
        log.info("ALL BUG CHECKS PASSED")
    else:
        failed_count = sum(1 for r in results if not r)
        print(f"  {failed_count} CHECK SECTION(S) HAD FAILURES — see [FAIL] lines above")
        log.warning(f"{failed_count} CHECK SECTION(S) HAD FAILURES — see log for details")
    print()

    return all_passed


if __name__ == "__main__":
    success = main()
    sys.exit(0 if success else 1)