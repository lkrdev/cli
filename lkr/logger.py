from __future__ import annotations

import logging
import os
from typing import Protocol, cast

from lkr.custom_types import LogLevel


class StructuredLogger(Protocol):
    def debug(self, event: str, *args: object, **kw: object) -> object: ...
    def info(self, event: str, *args: object, **kw: object) -> object: ...
    def warning(self, event: str, *args: object, **kw: object) -> object: ...
    def error(self, event: str, *args: object, **kw: object) -> object: ...


class _LazyRichHandler(logging.Handler):
    """Defer importing `rich` until a log record is actually emitted."""

    def __init__(self) -> None:
        super().__init__()
        self._delegate: logging.Handler | None = None

    def _get_delegate(self) -> logging.Handler:
        if self._delegate is None:
            try:
                from rich.console import Console
                from rich.logging import RichHandler
                from rich.theme import Theme

                theme = Theme(
                    {
                        "logging.level.debug": "dim blue",
                        "logging.level.info": "bold green",
                        "logging.level.warning": "bold yellow",
                        "logging.level.error": "bold red",
                        "logging.level.critical": "bold white on red",
                    }
                )
                self._delegate = RichHandler(
                    console=Console(theme=theme, stderr=True),
                    show_time=True,
                    show_path=True,
                    markup=True,
                    rich_tracebacks=True,
                    tracebacks_show_locals=True,
                )
            except ModuleNotFoundError:
                self._delegate = logging.StreamHandler()
            if self.formatter is not None:
                self._delegate.setFormatter(self.formatter)
        return self._delegate

    def emit(self, record: logging.LogRecord) -> None:
        self._get_delegate().emit(record)


class _LazyStructuredLogger:
    """Defer importing `structlog` until the first structured log call."""

    def __init__(self) -> None:
        self._delegate: StructuredLogger | None = None

    def _get_delegate(self) -> StructuredLogger:
        if self._delegate is None:
            try:
                import structlog

                structlog.configure(
                    processors=[
                        structlog.stdlib.filter_by_level,
                        structlog.processors.TimeStamper(fmt="iso"),
                        structlog.processors.JSONRenderer(),
                    ],
                    logger_factory=structlog.stdlib.LoggerFactory(),
                )
                self._delegate = cast(
                    StructuredLogger, structlog.get_logger("lkr.structured")
                )
            except ModuleNotFoundError:
                self._delegate = cast(
                    StructuredLogger, logging.getLogger("lkr.structured")
                )
        return self._delegate

    def debug(self, event: str, *args: object, **kw: object) -> object:
        return self._get_delegate().debug(event, *args, **kw)

    def info(self, event: str, *args: object, **kw: object) -> object:
        return self._get_delegate().info(event, *args, **kw)

    def warning(self, event: str, *args: object, **kw: object) -> object:
        return self._get_delegate().warning(event, *args, **kw)

    def error(self, event: str, *args: object, **kw: object) -> object:
        return self._get_delegate().error(event, *args, **kw)


DEFAULT_LOG_LEVEL = "INFO"
log_level = os.getenv("LOG_LEVEL", DEFAULT_LOG_LEVEL).upper()
handler = _LazyRichHandler()

logging.basicConfig(
    level=getattr(logging, log_level, logging.INFO),
    format="%(message)s",
    datefmt="[%X]",
    handlers=[handler],
)

logger = logging.getLogger("lkr")
structured_logger: StructuredLogger = _LazyStructuredLogger()

requests_logger = logging.getLogger("looker_sdk.rtl.requests_transport")
if log_level != "DEBUG":
    requests_logger.setLevel(logging.WARNING)


def set_log_level(level: LogLevel) -> None:
    """Set the logging level for the application."""
    level_val = getattr(logging, level.value)
    logger.setLevel(level_val)
    logging.getLogger("lkr.structured").setLevel(level_val)
    requests_logger.setLevel(
        logging.DEBUG if level == LogLevel.DEBUG else logging.WARNING
    )
