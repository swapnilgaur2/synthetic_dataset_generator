"""
date_engine.py
─────────────────────────────────────────────────────────────────────
CONCEPT: Date Generation and Resolution Time Modelling
─────────────────────────────────────────────────────────────────────
Why a dedicated date module?
  Dates sound simple — just pick a random date. But the constraints
  here are non-trivial:
    1. created_date must fall within the configured date range
    2. resolved_date must be >= created_date (no going back in time)
    3. Resolution time must vary by severity (Critical resolves fast,
       High takes longer, Low can drag on)
    4. resolved_date must not exceed the dataset end date

  When you have this many rules on one concern, it belongs in
  its own module.

Key concept — datetime vs date:
  Python's datetime module has two main classes:
    datetime.date      → just a date (year, month, day)
    datetime.datetime  → date + time (year, month, day, hour, ...)

  We use datetime.date here because our dataset only needs
  date precision, not timestamps. Simpler, cleaner.

Key concept — timedelta:
  timedelta represents a duration — a number of days, hours, etc.
  date + timedelta(days=5) = a date 5 days later.
  This is how you do date arithmetic in Python.
  Never add integers directly to dates — it doesn't work and
  forces you to think in "what does +5 mean?" ambiguously.

Key concept — (end - start).days:
  Subtracting two date objects gives a timedelta.
  Calling .days on that timedelta gives you the integer count
  of days between them. This lets you pick a random offset:
    random.randint(0, total_days)
  and add it to the start date for a uniformly random date
  in the range.
─────────────────────────────────────────────────────────────────────
"""

import random
from datetime import date, timedelta
from generator.config_loader import AppConfig


class DateEngine:
    """
    Generates created_date and resolved_date pairs for incidents.
    Respects configured date range and severity-based resolution times.
    """

    def __init__(self, cfg: AppConfig):
        self.cfg = cfg

        # Parse start and end dates from config once at init.
        # strptime = "string parse time" — parses a date string
        # into a date object using a format string.
        # %Y = 4-digit year, %m = 2-digit month, %d = 2-digit day
        dr = cfg.distributions.get("date_range", {})
        self.start_date = date.fromisoformat(dr.get("start", "2020-01-01"))
        self.end_date   = date.fromisoformat(dr.get("end",   "2026-12-31"))

        # Total days in the range — computed once, reused 20,000x
        self.total_days = (self.end_date - self.start_date).days

        # Resolution day ranges per severity, from config
        self.resolution_days = cfg.distributions.get("resolution_days", {})

    def pick_created_date(self) -> date:
        """
        Pick a uniformly random date within the configured range.

        Uniform = every day in the range has equal probability.
        This gives a realistic spread of incidents across 4 years.
        """
        offset = random.randint(0, self.total_days)
        return self.start_date + timedelta(days=offset)

    def pick_resolved_date(self, created: date, severity: str) -> date:
        """
        Pick a resolved_date that is:
          - At least created_date (can resolve same day for Low/Critical)
          - At most end_date (no dates outside our dataset range)
          - Within a realistic resolution window for the severity level

        Args:
            created:  the incident's created_date
            severity: 'Low' | 'Medium' | 'High' | 'Critical'

        Returns:
            A date object representing when the incident was resolved.
        """
        # Get the [min_days, max_days] range for this severity
        # Fallback to [1, 7] if severity somehow not in config
        day_range = self.resolution_days.get(severity, [1, 7])
        min_days, max_days = day_range[0], day_range[1]

        resolution_offset = random.randint(min_days, max_days)
        resolved = created + timedelta(days=resolution_offset)

        # Hard cap: resolved_date cannot exceed dataset end date.
        # min() on date objects works because Python compares dates
        # chronologically when you use comparison operators.
        return min(resolved, self.end_date)

    def format_date(self, d: date) -> str:
        """
        Format a date object as 'YYYY-MM-DD' string.
        ISO 8601 format — universally parseable by pandas, Excel,
        databases, and every downstream tool.
        """
        return d.isoformat()  # equivalent to d.strftime("%Y-%m-%d")

    def pick_date_pair(self, severity: str) -> tuple[str, str]:
        """
        Convenience method: pick both dates and return as
        formatted strings in one call.

        Returns:
            (created_date_str, resolved_date_str)

        This is the method row_builder.py will actually call —
        it doesn't need to know the internals of date generation.
        """
        created  = self.pick_created_date()
        resolved = self.pick_resolved_date(created, severity)
        return self.format_date(created), self.format_date(resolved)