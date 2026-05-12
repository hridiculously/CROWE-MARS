"""structlog setup. Single entry point: `configure_logging()`."""

from __future__ import annotations

import logging
import os
import sys
from typing import Any

import structlog
from structlog.types import EventDict, Processor


def _add_app_context(_logger: Any, _method: str, event_dict: EventDict) -> EventDict:
    event_dict.setdefault("app", "mars")
    return event_dict


def configure_logging(level: str | int | None = None, *, json: bool | None = None) -> None:
    """Configure structlog + stdlib logging.

    `level`: log level name or int; falls back to env `MARS_LOG_LEVEL` then INFO.
    `json`:  emit JSON lines if True; falls back to env `MARS_LOG_JSON` (truthy) then False.
    """
    resolved_level_raw: str | int = level or os.getenv("MARS_LOG_LEVEL", "INFO") or logging.INFO
    if isinstance(resolved_level_raw, str):
        resolved_level: int = getattr(logging, resolved_level_raw.upper(), logging.INFO)
    else:
        resolved_level = resolved_level_raw

    use_json = (
        json
        if json is not None
        else os.getenv("MARS_LOG_JSON", "").lower()
        in {
            "1",
            "true",
            "yes",
        }
    )

    timestamper = structlog.processors.TimeStamper(fmt="iso", utc=True)
    shared: list[Processor] = [
        structlog.contextvars.merge_contextvars,
        structlog.processors.add_log_level,
        _add_app_context,
        timestamper,
        structlog.processors.StackInfoRenderer(),
    ]

    if use_json:
        renderer: Processor = structlog.processors.JSONRenderer()
    else:
        renderer = structlog.dev.ConsoleRenderer(colors=sys.stderr.isatty())

    structlog.configure(
        processors=[*shared, structlog.processors.format_exc_info, renderer],
        wrapper_class=structlog.make_filtering_bound_logger(resolved_level),
        logger_factory=structlog.PrintLoggerFactory(file=sys.stderr),
        cache_logger_on_first_use=True,
    )

    logging.basicConfig(
        level=resolved_level,
        format="%(message)s",
        stream=sys.stderr,
        force=True,
    )


def get_logger(name: str | None = None) -> structlog.stdlib.BoundLogger:
    """Bound logger; safe to call before `configure_logging`."""
    logger: structlog.stdlib.BoundLogger = structlog.get_logger(name)
    return logger
