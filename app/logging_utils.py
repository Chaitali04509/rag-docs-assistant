"""Structured JSON logging: one JSON object per line."""

from __future__ import annotations

import json
import logging
import sys
from typing import Any


def log_event(logger: logging.Logger, event: str, **fields: Any) -> None:
    """Log an event as a JSON object. Never pass raw user text or personal data."""
    logger.info(json.dumps({"event": event, **fields}, default=str, sort_keys=True))


def configure_logging(level: int = logging.INFO) -> None:
    """Send app logs to stderr as plain lines (each message is already JSON)."""
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(logging.Formatter("%(message)s"))
    root = logging.getLogger("app")
    root.handlers[:] = [handler]
    root.setLevel(level)
    root.propagate = False
