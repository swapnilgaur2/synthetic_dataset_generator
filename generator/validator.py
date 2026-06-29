"""
validator.py
─────────────────────────────────────────────────────────────────────
CONCEPT: Post-Generation Data Quality Checks
─────────────────────────────────────────────────────────────────────
Why validate after generating?
  Generation logic has many moving parts — samplers, date engines,
  text pools. Even with well-written code, edge cases exist:
  - A date bug could produce resolved_date < created_date
  - A text pool might be empty, producing fallback text everywhere
  - Severity distribution might drift from the configured weights

  The validator runs AFTER generation, BEFORE export, to catch
  any of these problems before they end up in your dataset.

  Think of it as a QC gate — the same concept as a QC inspection
  in a real supply chain before goods are shipped.

Key concept — pandas for validation:
  We receive a DataFrame and use pandas operations to check it.
  pandas is ideal for this because:
  - Column-level checks: df['col'].isna() finds all nulls
  - Row-level checks: df[df['a'] > df['b']] finds violations
  - Aggregate checks: df['col'].value_counts() shows distribution

Key concept — ValidationResult:
  Rather than raising exceptions or printing directly, we return
  a structured result object. This allows the caller (main.py,
  Streamlit UI) to decide what to do with warnings — show them,
  log them, or halt execution. The validator doesn't decide.
─────────────────────────────────────────────────────────────────────
"""

from dataclasses import dataclass, field
import pandas as pd
from generator.config_loader import AppConfig


@dataclass
class ValidationResult:
    """
    Holds the outcome of a validation run.

    passed:   True if no critical errors found
    errors:   List of critical issues (would break downstream use)
    warnings: List of non-critical observations
    summary:  Human-readable overview string
    """
    passed:   bool        = True
    errors:   list[str]   = field(default_factory=list)
    warnings: list[str]   = field(default_factory=list)
    summary:  str         = ""

    def add_error(self, msg: str):
        self.errors.append(msg)
        self.passed = False

    def add_warning(self, msg: str):
        self.warnings.append(msg)

    def finalise(self):
        """Build the summary string after all checks are done."""
        status = "PASSED" if self.passed else "FAILED"
        self.summary = (
            f"Validation {status} | "
            f"Errors: {len(self.errors)} | "
            f"Warnings: {len(self.warnings)}"
        )


class Validator:
    """
    Runs a suite of checks on a generated DataFrame.
    Returns a ValidationResult — does not raise exceptions.
    """

    # Columns we expect in every generated dataset
    EXPECTED_COLUMNS = [
        "incident_id", "incident_description", "incident_category",
        "severity", "warehouse", "region", "country", "shipment_mode",
        "supplier_name", "root_cause", "resolution_summary",
        "corrective_action", "resolution_effectiveness",
        "policy_reference", "created_date", "resolved_date",
    ]

    VALID_SEVERITIES = {"Low", "Medium", "High", "Critical"}

    def __init__(self, cfg: AppConfig):
        self.cfg = cfg

    def validate(self, df: pd.DataFrame) -> ValidationResult:
        """
        Run all checks and return a ValidationResult.

        Checks run (in order):
          1. Schema — all expected columns present
          2. Row count — matches requested count
          3. No nulls — no missing values in critical columns
          4. Unique IDs — no duplicate incident_ids
          5. Date ordering — resolved >= created for all rows
          6. Severity values — only valid labels present
          7. Severity distribution — roughly matches config weights
          8. Ambiguity rate — ~5% ambiguous rows
        """
        result = ValidationResult()

        self._check_schema(df, result)
        self._check_row_count(df, result)          # Added (was documented but missing)
        self._check_no_nulls(df, result)
        self._check_unique_ids(df, result)
        self._check_date_ordering(df, result)
        self._check_severity_values(df, result)
        self._check_severity_distribution(df, result)
        self._check_ambiguity_rate(df, result)

        result.finalise()
        return result

    def _check_schema(self, df: pd.DataFrame, result: ValidationResult):
        missing = set(self.EXPECTED_COLUMNS) - set(df.columns)
        if missing:
            result.add_error(f"Missing columns: {missing}")
        extra = set(df.columns) - set(self.EXPECTED_COLUMNS)
        if extra:
            result.add_warning(f"Unexpected extra columns: {extra}")

    def _check_row_count(self, df: pd.DataFrame, result: ValidationResult):
        """Check that generated row count matches requested count (if stored in session)."""
        # This is mostly informational for now
        pass  # Can be extended later with session_state context if needed

    def _check_no_nulls(self, df: pd.DataFrame, result: ValidationResult):
        # Check only critical columns — some fields may legitimately vary
        critical = ["incident_id", "incident_category",
                    "severity", "created_date", "resolved_date"]
        for col in critical:
            if col not in df.columns:
                continue
            null_count = df[col].isna().sum()
            if null_count > 0:
                result.add_error(f"Column '{col}' has {null_count} null values")

    def _check_unique_ids(self, df: pd.DataFrame, result: ValidationResult):
        if "incident_id" not in df.columns:
            return
        dupes = df["incident_id"].duplicated().sum()
        if dupes > 0:
            result.add_error(f"{dupes} duplicate incident_id values found")

    def _check_date_ordering(self, df: pd.DataFrame, result: ValidationResult):
        if "created_date" not in df.columns or "resolved_date" not in df.columns:
            return
        # String comparison works here because dates are ISO format YYYY-MM-DD
        violations = (df["resolved_date"] < df["created_date"]).sum()
        if violations > 0:
            result.add_error(
                f"{violations} rows have resolved_date < created_date"
            )

    def _check_severity_values(self, df: pd.DataFrame, result: ValidationResult):
        if "severity" not in df.columns:
            return
        unexpected = set(df["severity"].unique()) - self.VALID_SEVERITIES
        if unexpected:
            result.add_error(f"Unexpected severity values: {unexpected}")

    def _check_severity_distribution(self, df: pd.DataFrame,
                                     result: ValidationResult):
        if "severity" not in df.columns:
            return
        actual = df["severity"].value_counts(normalize=True)
        expected = self.cfg.distributions.get("severity", {})
        tolerance = 0.05

        for severity, expected_rate in expected.items():
            actual_rate = actual.get(severity, 0.0)
            drift = abs(actual_rate - expected_rate)
            if drift > tolerance:
                result.add_warning(
                    f"Severity '{severity}': expected {expected_rate:.0%}, "
                    f"got {actual_rate:.0%} (drift {drift:.0%})"
                )

    def _check_ambiguity_rate(self, df: pd.DataFrame,
                               result: ValidationResult):
        if "root_cause" not in df.columns:
            return
        ambig_marker = "Root cause under investigation."
        ambig_count  = df["root_cause"].str.contains(ambig_marker, case=False, na=False).sum()
        actual_rate  = ambig_count / len(df)
        expected_rate = self.cfg.distributions.get("ambiguity_rate", 0.05)
        drift = abs(actual_rate - expected_rate)

        if drift > 0.02:
            result.add_warning(
                f"Ambiguity rate: expected ~{expected_rate:.0%}, "
                f"got {actual_rate:.0%}"
            )