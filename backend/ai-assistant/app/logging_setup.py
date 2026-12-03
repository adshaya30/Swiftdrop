"""JSON logging on stdout without message content (FR-AI-006, NFR observability).

Only whitelisted fields are written: timestamp, level, logger, the event name of the
service's own records, request id, route, status, duration, tool names and tool
status codes. Third-party loggers are reduced to their name and level, because their
messages can contain URLs, headers or payloads.
"""

from __future__ import annotations

import json
import logging
import sys
from datetime import UTC, datetime

APP_LOGGER_PREFIX = "swiftdrop"
ALLOWED_FIELDS = ("event", "requestId", "route", "status", "durationMs", "tools", "provider",
                  "providerConfigured", "errorType")
# Library loggers that talk HTTP: their INFO lines carry full URLs.
_QUIET_LOGGERS = ("httpx", "httpcore", "httpx2", "httpcore2", "anthropic", "mcp", "uvicorn.access")


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        entry: dict[str, object] = {
            "timestamp": datetime.fromtimestamp(record.created, UTC).isoformat().replace("+00:00", "Z"),
            "level": record.levelname,
            "logger": record.name,
        }
        if record.name.startswith(APP_LOGGER_PREFIX):
            # The service's own records use a fixed event name as the message.
            entry["message"] = str(record.msg)
            for name in ALLOWED_FIELDS:
                if hasattr(record, name):
                    entry[name] = getattr(record, name)
        elif record.name == "uvicorn.error" and not record.exc_info and record.levelno <= logging.INFO:
            # Startup/shutdown lines ("Uvicorn running on ...") contain no request data.
            entry["message"] = record.getMessage()
        else:
            entry["event"] = "library_log"
        return json.dumps(entry, default=str)


def configure_logging(level: str) -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(level)
    for name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
        logging.getLogger(name).handlers = []
        logging.getLogger(name).propagate = True
    for name in _QUIET_LOGGERS:
        logging.getLogger(name).setLevel(logging.WARNING)
