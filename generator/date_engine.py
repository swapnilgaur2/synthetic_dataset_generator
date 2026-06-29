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

"""
generator/date_engine.py
─────────────────────────────────────────────────────────────────────
Date Engine — Constrained Realistic Date Generation
─────────────────────────────────────────────────────────────────────
Every incident gets a created_date and resolved_date that respect
business rules (resolution time depends on severity, no future dates).
"""

import random
from datetime import date, timedelta
from typing import Tuple

from generator.config_loader import AppConfig


class DateEngine:
    """
    Generates valid date pairs for incidents.
    """

    def __init__(self, cfg: AppConfig):
        self.cfg = cfg

        dr = cfg.distributions.get("date_range", {})
        self.start_date = date.fromisoformat(dr.get("start", "2023-01-01"))
        self.end_date = date.fromisoformat(dr.get("end", "2026-12-31"))

        self.total_days = (self.end_date - self.start_date).days
        self.resolution_days = cfg.distributions.get("resolution_days", {
            "Low": [5, 30],
            "Medium": [3, 15],
            "High": [1, 8],
            "Critical": [1, 3]
        })

    def pick_created_date(self) -> date:
        """Pick random date in configured range."""
        offset = random.randint(0, max(0, self.total_days))
        return self.start_date + timedelta(days=offset)

    def pick_resolved_date(self, created: date, severity: str) -> date:
        """Resolve date respecting severity window and end date."""
        day_range = self.resolution_days.get(severity, [1, 7])
        offset = random.randint(day_range[0], day_range[1])
        candidate = created + timedelta(days=offset)
        return min(candidate, self.end_date)

    def pick_date_pair(self, severity: str) -> Tuple[str, str]:
        """Main method used by RowBuilder."""
        created = self.pick_created_date()
        resolved = self.pick_resolved_date(created, severity)
        return created.isoformat(), resolved.isoformat()


if __name__ == "__main__":
    from generator.config_loader import load_config
    cfg = load_config()
    de = DateEngine(cfg)
    print(de.pick_date_pair("High"))