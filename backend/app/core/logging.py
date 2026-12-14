import contextvars
import json
import logging
import re
from datetime import datetime, timezone
from typing import Any

request_id_ctx: contextvars.ContextVar[str] = contextvars.ContextVar("request_id", default="-")

SENSITIVE_KEYS = {
    "password",
    "password_hash",
    "token",
    "access_token",
    "refresh_token",
    "secret",
    "api_key",
    "authorization",
    "date_of_birth",
    "phone",
    "address",
    "gemini_api_key",
    "azure_openai_api_key",
    "openai_api_key",
    "policy_number",
    "policy_number_synthetic",
}

BEARER_PATTERN = re.compile(r"(Bearer\s+)[A-Za-z0-9\-_\.]+", re.IGNORECASE)


def redact_sensitive_value(value: Any) -> Any:
    """Redact sensitive tokens or dictionaries recursively."""
    if isinstance(value, dict):
        return {
            k: ("[REDACTED]" if k.lower() in SENSITIVE_KEYS else redact_sensitive_value(v))
            for k, v in value.items()
        }
    if isinstance(value, list):
        return [redact_sensitive_value(item) for item in value]
    if isinstance(value, str):
        return BEARER_PATTERN.sub(r"\1[REDACTED]", value)
    return value


class JsonLogFormatter(logging.Formatter):
    """Structured JSON formatter with correlation ID and PII/secret redaction."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "trace_id": request_id_ctx.get(),
            "message": redact_sensitive_value(record.getMessage()),
        }
        extra_data = getattr(record, "extra_data", None)
        if extra_data is not None:
            payload["data"] = redact_sensitive_value(extra_data)
        if record.exc_info:
            payload["exception"] = redact_sensitive_value(self.formatException(record.exc_info))
        return json.dumps(payload, default=str)


def configure_logging(level: str = "INFO") -> None:
    """Configure root logger with structured JSON output."""
    root_logger = logging.getLogger()
    root_logger.setLevel(level.upper())

    handler = logging.StreamHandler()
    handler.setFormatter(JsonLogFormatter())

    root_logger.handlers.clear()
    root_logger.addHandler(handler)

    # Reduce noisy third-party loggers while retaining warnings/errors
    logging.getLogger("uvicorn.access").setLevel(logging.WARNING)
