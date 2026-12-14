"""Structured JSON logging with node and transaction context."""

import json
import logging
import os
import sys
from datetime import UTC, datetime

_STANDARD = set(logging.LogRecord("", 0, "", 0, "", (), None).__dict__) | {"message", "asctime"}


class JsonFormatter(logging.Formatter):
    def __init__(self, node_id: str | None = None) -> None:
        super().__init__()
        self.node_id = node_id

    def format(self, record: logging.LogRecord) -> str:
        entry = {
            "ts": datetime.fromtimestamp(record.created, UTC).isoformat(),
            "level": record.levelname,
            "node": self.node_id,
            "logger": record.name,
            "msg": record.getMessage(),
        }
        for key, value in record.__dict__.items():
            if key not in _STANDARD and not key.startswith("_"):
                entry[key] = value
        if record.exc_info:
            entry["exc"] = self.formatException(record.exc_info)
        return json.dumps(entry, default=str)


class TextFormatter(logging.Formatter):
    """Human-readable lines that still show structured fields as key=value."""

    def __init__(self, node_id: str | None = None) -> None:
        super().__init__(f"%(asctime)s {node_id or ''} %(levelname)s %(name)s: %(message)s")

    def format(self, record: logging.LogRecord) -> str:
        line = super().format(record)
        extras = {k: v for k, v in record.__dict__.items() if k not in _STANDARD and not k.startswith("_")}
        if extras:
            line += " " + " ".join(f"{k}={v}" for k, v in extras.items())
        return line


def configure_logging(node_id: str | None = None, level: str | None = None) -> None:
    handler = logging.StreamHandler(sys.stdout)
    if os.getenv("GRIDSYNC_LOG_FORMAT", "json") == "json":
        handler.setFormatter(JsonFormatter(node_id))
    else:
        handler.setFormatter(TextFormatter(node_id))
    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(level or os.getenv("GRIDSYNC_LOG_LEVEL", "INFO"))
    for noisy in ("uvicorn.access", "pandapower", "numba"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
