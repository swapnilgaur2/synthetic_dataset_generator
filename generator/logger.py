"""
generator/logger.py
─────────────────────────────────────────────────────────────────────
CONCEPT: Centralized Logging
─────────────────────────────────────────────────────────────────────
Why not just use print()?
  print() has no timestamp, no severity level, and disappears the
  moment the terminal closes. If this script ran unattended (e.g.
  a scheduled nightly job) and crashed at 2am, print() output is
  gone — nobody would ever know what happened.

  Python's built-in `logging` module solves this: every message
  gets a timestamp, a severity level (INFO/WARNING/ERROR/CRITICAL),
  and gets written to a persistent file AND optionally the console
  at the same time.

Key concept — log levels:
  DEBUG    — fine-grained diagnostic detail (usually off in production)
  INFO     — normal operational messages ("started generation")
  WARNING  — something unexpected but not fatal (validator warnings)
  ERROR    — something failed, but the program can continue
  CRITICAL — something failed so badly the program should stop

Key concept — one shared logger instance:
  We create ONE logger object here and import it everywhere else.
  This means every module's log messages end up in the SAME file,
  in the SAME chronological order, making it possible to reconstruct
  exactly what happened across the whole pipeline during a single run.
─────────────────────────────────────────────────────────────────────
"""

import logging
from pathlib import Path
from datetime import datetime

LOG_DIR = Path(__file__).parent.parent / "logs"
LOG_DIR.mkdir(exist_ok=True)

LOG_FILE = LOG_DIR / f"generation_{datetime.now().strftime('%Y%m%d')}.log"


def get_logger(name: str = "scgen") -> logging.Logger:
    """
    Returns a configured logger. Safe to call multiple times —
    won't duplicate handlers if already configured.

    Args:
        name: logger name, shown in each log line. Pass __name__
              from the calling module for clarity, or use default.

    Returns:
        A configured logging.Logger instance.
    """
    logger = logging.getLogger(name)

    # Avoid adding duplicate handlers if get_logger() is called
    # multiple times (e.g. once per module import)
    if logger.handlers:
        return logger

    logger.setLevel(logging.DEBUG)

    # File handler — writes everything to a persistent log file
    file_handler = logging.FileHandler(LOG_FILE, encoding="utf-8")
    file_handler.setLevel(logging.DEBUG)

    # Console handler — also prints INFO and above to terminal,
    # so you still see real-time feedback like before
    console_handler = logging.StreamHandler()
    console_handler.setLevel(logging.INFO)

    formatter = logging.Formatter(
        "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S"
    )
    file_handler.setFormatter(formatter)
    console_handler.setFormatter(formatter)

    logger.addHandler(file_handler)
    logger.addHandler(console_handler)

    return logger