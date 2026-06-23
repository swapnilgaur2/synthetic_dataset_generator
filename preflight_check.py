"""
preflight_check.py
─────────────────────────────────────────────────────────────────────
CONCEPT: Pre-Flight Validation Before Full-Scale Generation
─────────────────────────────────────────────────────────────────────
Why a separate script from validator.py?

  validator.py checks OUTPUT — it runs after 20,000 rows already
  exist and tells you if something went wrong in the result.

  preflight_check.py checks READINESS — it runs BEFORE generation
  and tells you if something WILL go wrong, by testing each module
  in isolation and then in combination, using a tiny sample size
  (10 rows) instead of the full 20,000.

  This separation matters because debugging a crash on row 14,832
  of a 20,000-row run is painful. Debugging a crash on row 3 of a
  10-row test run is fast. We want to fail fast and fail cheap.

Key concept — fail fast:
  Each check below either passes and moves to the next, or fails
  immediately with a specific, actionable error message. We don't
  try to continue past a failed check, because later checks would
  produce confusing cascading errors that obscure the real problem.

Key concept — category coverage check:
  Sampler.pick_category() can return any of 17 category names.
  Each of those categories must have a matching key in all 4 data
  pools, or row_builder will hit a KeyError or silently fall back
  to placeholder text. We explicitly cross-check this BEFORE
  generating anything.

Key concept — dual output (console + log file):
  The check() function below still prints clean [PASS]/[FAIL]
  lines to the terminal for immediate human reading, AND now also
  writes the same result to the centralized log file. This means
  a record of every pre-flight run persists, so you can later
  confirm exactly when a check last passed or failed.
─────────────────────────────────────────────────────────────────────
"""

import sys
import traceback

from generator.logger import get_logger

log = get_logger("preflight")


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


def main() -> bool:
    """
    Run all pre-flight checks in sequence.
    Returns True if everything passes, False otherwise.
    """
    log.info("=" * 70)
    log.info("PREFLIGHT CHECK RUN STARTED")
    log.info("=" * 70)

    all_passed = True

    # ── 1. Import check ──────────────────────────────────────────
    section("1. MODULE IMPORTS")
    try:
        from generator.config_loader import load_config, AppConfig
        from generator.sampler import Sampler
        from generator.date_engine import DateEngine
        from generator.row_builder import RowBuilder
        from generator.noise_injector import NoiseInjector
        from generator.validator import Validator
        from exporters.csv_exporter import export_csv
        from exporters.xlsx_exporter import export_xlsx
        from exporters.jsonl_exporter import export_jsonl
        all_passed &= check("All 9 modules import without error", True)
    except Exception as e:
        check("Module import", False, str(e))
        log.critical("Module import failed — preflight cannot continue.", exc_info=True)
        traceback.print_exc()
        return False  # Can't continue without imports

    # ── 2. Config loading ────────────────────────────────────────
    section("2. CONFIG LOADING")
    try:
        cfg = load_config()
        all_passed &= check("load_config() executes", True)
    except Exception as e:
        check("load_config() executes", False, str(e))
        log.critical("Config load failed — preflight cannot continue.", exc_info=True)
        traceback.print_exc()
        return False

    all_passed &= check(
        "Category list populated",
        len(cfg.category_names) > 0,
        f"{len(cfg.category_names)} categories found"
    )
    all_passed &= check(
        "Category weights match category count",
        len(cfg.category_names) == len(cfg.category_weights),
        f"{len(cfg.category_names)} names vs {len(cfg.category_weights)} weights"
    )
    all_passed &= check(
        "Warehouses loaded",
        len(cfg.warehouses) > 0,
        f"{len(cfg.warehouses)} warehouses"
    )
    all_passed &= check(
        "Suppliers loaded",
        len(cfg.suppliers) > 0,
        f"{len(cfg.suppliers)} suppliers"
    )
    all_passed &= check(
        "Policies loaded",
        len(cfg.policies) > 0,
        f"{len(cfg.policies)} policies"
    )

    # ── 3. Data pool coverage check ──────────────────────────────
    section("3. DATA POOL COVERAGE")
    pools = {
        "descriptions":       cfg.descriptions,
        "root_causes":        cfg.root_causes,
        "resolutions":        cfg.resolutions,
        "corrective_actions": cfg.corrective_actions,
    }

    def to_key(cat: str) -> str:
        return cat.lower().replace(" ", "_")

    expected_keys = {to_key(c) for c in cfg.category_names}

    for pool_name, pool in pools.items():
        all_passed &= check(
            f"'{pool_name}' has 17 category keys",
            len(pool) == len(cfg.category_names),
            f"{len(pool)} found, {len(cfg.category_names)} expected"
        )

        actual_keys = set(pool.keys())
        missing = expected_keys - actual_keys
        all_passed &= check(
            f"'{pool_name}' covers all configured categories",
            len(missing) == 0,
            f"missing: {missing}" if missing else "all present"
        )

        empty_cats = [k for k, v in pool.items() if len(v) == 0]
        all_passed &= check(
            f"'{pool_name}' has no empty category lists",
            len(empty_cats) == 0,
            f"empty: {empty_cats}" if empty_cats else "all non-empty"
        )

    # ── 4. Module instantiation ──────────────────────────────────
    section("4. MODULE INSTANTIATION")
    try:
        sampler     = Sampler(cfg, seed=42)
        date_engine = DateEngine(cfg)
        row_builder = RowBuilder(cfg, sampler, date_engine)
        noise_inj   = NoiseInjector(cfg)
        validator   = Validator(cfg)
        all_passed &= check("Sampler, DateEngine, RowBuilder, "
                            "NoiseInjector, Validator all instantiate", True)
    except Exception as e:
        check("Module instantiation", False, str(e))
        log.critical("Module instantiation failed.", exc_info=True)
        traceback.print_exc()
        return False

    # ── 5. Sampler method smoke test ─────────────────────────────
    section("5. SAMPLER METHODS")
    try:
        cat = sampler.pick_category()
        sev = sampler.pick_severity()
        wh, country, region = sampler.pick_warehouse()
        sup = sampler.pick_supplier()
        mode = sampler.pick_shipment_mode()
        eff = sampler.pick_effectiveness()
        pol = sampler.pick_policy(cat)
        amb = sampler.is_ambiguous()

        all_passed &= check("pick_category() returns a string", isinstance(cat, str), cat)
        all_passed &= check("pick_severity() returns valid label",
                            sev in {"Low", "Medium", "High", "Critical"}, sev)
        all_passed &= check("pick_warehouse() returns 3-tuple",
                            isinstance(wh, str) and isinstance(country, str), f"{wh}, {country}, {region}")
        all_passed &= check("pick_policy() returns formatted string",
                            "–" in pol or "-" in pol, pol)
    except Exception as e:
        check("Sampler methods", False, str(e))
        log.error("Sampler methods raised an exception.", exc_info=True)
        traceback.print_exc()
        return False

    # ── 6. Date engine smoke test ─────────────────────────────────
    section("6. DATE ENGINE")
    try:
        for severity in ["Low", "Medium", "High", "Critical"]:
            created, resolved = date_engine.pick_date_pair(severity)
            ok = created <= resolved
            all_passed &= check(
                f"Date pair valid for severity={severity}",
                ok,
                f"created={created}, resolved={resolved}"
            )
    except Exception as e:
        check("Date engine", False, str(e))
        log.error("Date engine raised an exception.", exc_info=True)
        traceback.print_exc()
        return False

    # ── 7. Full row build test (10 sample rows) ──────────────────
    section("7. ROW BUILDER — 10 SAMPLE ROWS")
    placeholder_marker = "[No "
    sample_rows = []
    try:
        for i in range(10):
            row = row_builder.build(i)
            sample_rows.append(row)

        all_passed &= check("10 rows built without exception", True)

        has_placeholder = any(
            placeholder_marker in str(v)
            for row in sample_rows
            for v in row.values()
        )
        all_passed &= check(
            "No fallback placeholder text in any sample row",
            not has_placeholder,
            "found placeholder text!" if has_placeholder else "clean"
        )

        expected_cols = {
            "incident_id", "incident_description", "incident_category",
            "severity", "warehouse", "region", "country", "shipment_mode",
            "supplier_name", "root_cause", "resolution_summary",
            "corrective_action", "resolution_effectiveness",
            "policy_reference", "created_date", "resolved_date",
        }
        actual_cols = set(sample_rows[0].keys())
        all_passed &= check(
            "Row has all 16 expected columns",
            actual_cols == expected_cols,
            f"missing: {expected_cols - actual_cols}, extra: {actual_cols - expected_cols}"
        )

    except Exception as e:
        check("Row builder", False, str(e))
        log.error("Row builder raised an exception.", exc_info=True)
        traceback.print_exc()
        return False

    # ── 8. Noise injector smoke test ──────────────────────────────
    section("8. NOISE INJECTOR")
    try:
        test_text = "Shipment delayed due to customs inspection at port of entry."
        noised = noise_inj.inject(test_text)
        all_passed &= check(
            "inject() runs without error and returns a string",
            isinstance(noised, str) and len(noised) > 0,
            f"output: {noised}"
        )
    except Exception as e:
        check("Noise injector", False, str(e))
        log.error("Noise injector raised an exception.", exc_info=True)
        traceback.print_exc()
        return False

    # ── 9. Validator smoke test on sample rows ───────────────────
    section("9. VALIDATOR ON SAMPLE DATA")
    try:
        import pandas as pd
        df_sample = pd.DataFrame(sample_rows)
        result = validator.validate(df_sample)
        all_passed &= check(
            "Validator runs without error on sample DataFrame",
            True,
            result.summary
        )
    except Exception as e:
        check("Validator", False, str(e))
        log.error("Validator raised an exception.", exc_info=True)
        traceback.print_exc()
        return False

    # ── 10. Exporters smoke test (tiny temp files) ────────────────
    section("10. EXPORTERS — TINY TEST FILES")
    try:
        from pathlib import Path
        test_dir = Path("output/_preflight_test")
        csv_path   = export_csv(df_sample, test_dir / "test.csv")
        xlsx_path  = export_xlsx(df_sample, test_dir / "test.xlsx")
        jsonl_path = export_jsonl(df_sample, test_dir / "test.jsonl")

        all_passed &= check("CSV exporter writes a file", csv_path.exists())
        all_passed &= check("XLSX exporter writes a file", xlsx_path.exists())
        all_passed &= check("JSONL exporter writes a file", jsonl_path.exists())

        import shutil
        shutil.rmtree(test_dir, ignore_errors=True)
        check("Test files cleaned up", True)

    except Exception as e:
        check("Exporters", False, str(e))
        log.error("Exporters raised an exception.", exc_info=True)
        traceback.print_exc()
        return False

    # ── Final summary ─────────────────────────────────────────────
    section("FINAL RESULT")
    if all_passed:
        print("  ALL PRE-FLIGHT CHECKS PASSED")
        print("  Safe to run: python main.py")
        log.info("ALL PRE-FLIGHT CHECKS PASSED — safe to run main.py")
    else:
        print("  ONE OR MORE CHECKS FAILED — see [FAIL] lines above")
        print("  Do NOT run main.py until all checks pass")
        log.warning("ONE OR MORE PREFLIGHT CHECKS FAILED — see log for details")
    print()

    return all_passed


if __name__ == "__main__":
    success = main()
    sys.exit(0 if success else 1)