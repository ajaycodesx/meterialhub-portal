import json
import logging
import sys
import time
import uuid
from contextvars import ContextVar
from datetime import datetime, timezone
from typing import Any, Callable, Optional

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response
from starlette.types import ASGIApp

request_id_context: ContextVar[Optional[str]] = ContextVar("request_id", default=None)
user_id_context: ContextVar[Optional[str]] = ContextVar("user_id", default=None)

_SENSITIVE_KEYS = {"password", "token", "secret", "key", "otp", "api_key", "access_token", "refresh_token", "private_key", "auth"}

ENVIRONMENT: str = "development"


def _is_sensitive_key(key: str) -> bool:
    lower = key.lower()
    return any(sensitive in lower for sensitive in _SENSITIVE_KEYS)


def redact_sensitive_dict(data: dict) -> dict:
    result = {}
    for k, v in data.items():
        if _is_sensitive_key(k):
            result[k] = "[REDACTED]"
        elif isinstance(v, dict):
            result[k] = redact_sensitive_dict(v)
        elif isinstance(v, list):
            result[k] = [redact_sensitive_dict(i) if isinstance(i, dict) else i for i in v]
        else:
            result[k] = v
    return result


def redact_sensitive_value(v: Any) -> Any:
    if isinstance(v, dict):
        return redact_sensitive_dict(v)
    return v


class SensitiveDataFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = record.msg
        if record.args:
            if isinstance(record.args, dict):
                record.args = redact_sensitive_dict(record.args)
            elif isinstance(record.args, tuple):
                record.args = tuple(
                    redact_sensitive_dict(a) if isinstance(a, dict) else a for a in record.args
                )
        return True


class HealthCheckFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        msg = record.getMessage()
        if "GET / " in msg or "GET /api/v1/health" in msg or "GET /docs" in msg:
            return False
        return True


class JSONLogFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        log_entry: dict = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "request_id": request_id_context.get(None),
            "user_id": user_id_context.get(None),
            "environment": ENVIRONMENT,
            "file": f"{record.filename}:{record.lineno}",
        }

        for field in ("path", "method", "status_code", "duration_ms"):
            if hasattr(record, field):
                log_entry[field] = getattr(record, field)

        if record.exc_info:
            log_entry["exception"] = self.formatException(record.exc_info)

        return json.dumps(log_entry)


class TextLogFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        s = super().format(record)
        req_id = request_id_context.get(None)
        if req_id:
            return f"[{req_id}] {s}"
        return s


class RequestIdMiddleware(BaseHTTPMiddleware):
    def __init__(self, app: ASGIApp) -> None:
        super().__init__(app)

    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        request_id = request.headers.get("X-Request-ID") or str(uuid.uuid4())
        token = request_id_context.set(request_id)

        start_time = time.perf_counter()

        try:
            response = await call_next(request)
        finally:
            request_id_context.reset(token)

        duration_ms = round((time.perf_counter() - start_time) * 1000, 2)

        response.headers["X-Request-ID"] = request_id
        response.headers["X-Response-Time"] = f"{duration_ms}ms"

        logger = get_logger("access")
        logger.info(
            "request completed",
            extra={
                "path": request.url.path,
                "method": request.method,
                "status_code": response.status_code,
                "duration_ms": duration_ms,
            },
        )

        return response


def setup_logging(log_level: str = "INFO", log_format: str = "json", environment: str = "development") -> None:
    global ENVIRONMENT
    ENVIRONMENT = environment

    root_logger = logging.getLogger()
    root_logger.setLevel(getattr(logging, log_level.upper(), logging.INFO))

    for handler in list(root_logger.handlers):
        root_logger.removeHandler(handler)

    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setLevel(getattr(logging, log_level.upper(), logging.INFO))
    console_handler.addFilter(SensitiveDataFilter())

    if log_format.lower() == "json":
        console_handler.setFormatter(JSONLogFormatter())
    else:
        console_handler.setFormatter(
            TextLogFormatter("%(asctime)s | %(levelname)-7s | %(name)s | %(message)s")
        )

    root_logger.addHandler(console_handler)

    uvicorn_access = logging.getLogger("uvicorn.access")
    uvicorn_access.addFilter(HealthCheckFilter())


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(name)
