"""
generator/logger.py
─────────────────────────────────────────────────────────────────────
Project-Wide Centralized Logger with Real-time Support
─────────────────────────────────────────────────────────────────────
"""

import logging
from pathlib import Path
from datetime import datetime
import sys
from logging.handlers import TimedRotatingFileHandler

LOG_DIR = Path(__file__).parent.parent / "logs"
LOG_DIR.mkdir(parents=True, exist_ok=True)
LOG_FILE = LOG_DIR / f"generation_{datetime.now().strftime('%Y%m%d_%H%M%S')}.log"


def get_logger(name: str = "scgen") -> logging.Logger:
    logger = logging.getLogger(name)
    if logger.handlers:
        return logger

    logger.setLevel(logging.DEBUG)

    formatter = logging.Formatter(
        "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
        datefmt="%H:%M:%S"
    )

    # File handler with rotation
    file_handler = TimedRotatingFileHandler(LOG_FILE, when="midnight", backupCount=7, encoding="utf-8")
    file_handler.setLevel(logging.DEBUG)
    file_handler.setFormatter(formatter)

    # Console handler
    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setLevel(logging.INFO)
    console_handler.setFormatter(formatter)

    logger.addHandler(file_handler)
    logger.addHandler(console_handler)

    logger.info(f"Logger started → {LOG_FILE}")
    return logger