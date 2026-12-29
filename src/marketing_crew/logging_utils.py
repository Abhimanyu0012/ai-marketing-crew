"""Structured JSON logging with safe secret redaction."""

from __future__ import annotations

import json
import logging
import re
import threading
from datetime import datetime, timezone
from typing import Any

_SECRET_PATTERN = re.compile(r"(gsk_[A-Za-z0-9_-]{8,}|sk-[A-Za-z0-9_-]{8,})")
_RUNTIME_SECRETS_LOCK = threading.Lock()
_RUNTIME_SECRETS: set[str] = set()


def register_secret(value: str | None) -> None:
    """Register a runtime secret value so redact_secrets() masks it in logs/errors."""
    if not value:
        return
    cleaned = value.strip()
    if len(cleaned) < 4:
        return
    with _RUNTIME_SECRETS_LOCK:
        _RUNTIME_SECRETS.add(cleaned)


def redact_secrets(text: str) -> str:
    """Mask common API key prefixes and registered runtime secrets in messages."""
    redacted = _SECRET_PATTERN.sub("[REDACTED_SECRET]", text or "")
    if not redacted:
        return redacted
    with _RUNTIME_SECRETS_LOCK:
        secrets_snapshot = sorted(_RUNTIME_SECRETS, key=len, reverse=True)
    for secret in secrets_snapshot:
        if secret in redacted:
            redacted = redacted.replace(secret, "[REDACTED_SECRET]")
    return redacted


def get_structured_logger(name: str = "marketing_crew", level: str = "INFO") -> logging.Logger:
    """Return a logger that formats records as single-line JSON dicts."""
    logger = logging.getLogger(name)
    logger.setLevel(getattr(logging, level.upper(), logging.INFO))
    if not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(message)s"))
        logger.addHandler(handler)
    return logger


def log_event(
    logger: logging.Logger,
    event: str,
    *,
    level: str = "INFO",
    run_id: str | None = None,
    project_id: str | None = None,
    **fields: Any,
) -> dict[str, Any]:
    """Emit a structured JSON log record and return the payload."""
    payload: dict[str, Any] = {
        "ts": datetime.now(timezone.utc).isoformat(),
        "level": level.upper(),
        "event": event,
    }
    if run_id:
        payload["run_id"] = run_id
    if project_id:
        payload["project_id"] = project_id
    for k, v in fields.items():
        if isinstance(v, str):
            payload[k] = redact_secrets(v)
        else:
            payload[k] = v

    line = json.dumps(payload, default=str)
    getattr(logger, level.lower(), logger.info)(line)
    return payload
