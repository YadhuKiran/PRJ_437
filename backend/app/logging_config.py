"""Structured JSON logging (stdlib only). Scrubs sensitive victim/auth fields."""
import json
import logging

_SCRUB_KEYS = {"description", "contact", "passphrase", "password", "old_password", "new_password"}


class _JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "ts": self.formatTime(record, "%Y-%m-%dT%H:%M:%SZ"),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
        }
        for k, v in record.__dict__.items():
            if k in _SCRUB_KEYS:
                payload[k] = "[REDACTED]"
        return json.dumps(payload, default=str)


def configure_logging() -> None:
    root = logging.getLogger("safereport")
    if root.handlers:
        return
    handler = logging.StreamHandler()
    handler.setFormatter(_JsonFormatter())
    root.addHandler(handler)
    root.setLevel(logging.INFO)
