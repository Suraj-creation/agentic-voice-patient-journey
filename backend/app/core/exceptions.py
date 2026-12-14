import logging
from typing import Any

from fastapi import FastAPI, HTTPException, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import OperationalError

from app.core.logging import request_id_ctx

logger = logging.getLogger(__name__)


class AppError(Exception):
    """Base domain/application error mapped to RFC 7807 Problem Details."""

    status_code: int = status.HTTP_400_BAD_REQUEST
    error_type: str = "about:blank"
    title: str = "Application Error"

    def __init__(self, detail: str, *, extra: dict[str, Any] | None = None) -> None:
        super().__init__(detail)
        self.detail = detail
        self.extra = extra or {}


class NotFoundError(AppError):
    status_code = status.HTTP_404_NOT_FOUND
    error_type = "https://pja.local/errors/not-found"
    title = "Resource Not Found"


class ConflictError(AppError):
    status_code = status.HTTP_409_CONFLICT
    error_type = "https://pja.local/errors/conflict"
    title = "Conflict"


class UnauthorizedError(AppError):
    status_code = status.HTTP_401_UNAUTHORIZED
    error_type = "https://pja.local/errors/unauthorized"
    title = "Unauthorized"


class ForbiddenError(AppError):
    status_code = status.HTTP_403_FORBIDDEN
    error_type = "https://pja.local/errors/forbidden"
    title = "Forbidden"


class ValidationDomainError(AppError):
    status_code = status.HTTP_422_UNPROCESSABLE_CONTENT
    error_type = "https://pja.local/errors/domain-validation"
    title = "Domain Validation Error"


class InvalidStateTransitionError(AppError):
    status_code = status.HTTP_409_CONFLICT
    error_type = "https://pja.local/errors/invalid-state-transition"
    title = "Invalid Journey State Transition"


class RateLimitExceededError(AppError):
    status_code = status.HTTP_429_TOO_MANY_REQUESTS
    error_type = "https://pja.local/errors/rate-limit"
    title = "Rate Limit Exceeded"


class ExternalServiceError(AppError):
    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    error_type = "https://pja.local/errors/external-service-unavailable"
    title = "External Service Unavailable"


def _problem_response(
    *,
    status_code: int,
    error_type: str,
    title: str,
    detail: str,
    extra: dict[str, Any] | None = None,
) -> JSONResponse:
    body: dict[str, Any] = {
        "type": error_type,
        "title": title,
        "status": status_code,
        "detail": detail,
        "trace_id": request_id_ctx.get(),
    }
    if extra:
        body.update(extra)
    return JSONResponse(
        status_code=status_code, content=body, media_type="application/problem+json"
    )


def register_exception_handlers(app: FastAPI) -> None:
    """Register global RFC 7807 exception handlers."""

    @app.exception_handler(AppError)
    async def handle_app_error(_request: Request, exc: AppError) -> JSONResponse:
        return _problem_response(
            status_code=exc.status_code,
            error_type=exc.error_type,
            title=exc.title,
            detail=exc.detail,
            extra=exc.extra,
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(
        _request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        sanitized_errors = [
            {
                "loc": err.get("loc"),
                "msg": err.get("msg"),
                "type": err.get("type"),
            }
            for err in exc.errors()
        ]
        return _problem_response(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            error_type="https://pja.local/errors/request-validation",
            title="Request Validation Failed",
            detail="One or more request fields failed validation.",
            extra={"errors": sanitized_errors},
        )

    @app.exception_handler(HTTPException)
    async def handle_http_exception(_request: Request, exc: HTTPException) -> JSONResponse:
        return _problem_response(
            status_code=exc.status_code,
            error_type="https://pja.local/errors/http-error",
            title="HTTP Error",
            detail=str(exc.detail),
        )

    @app.exception_handler(OperationalError)
    async def handle_db_operational_error(request: Request, _exc: OperationalError) -> JSONResponse:
        logger.warning(
            "Database unavailable during request",
            extra={"extra_data": {"path": str(request.url.path), "method": request.method}},
        )
        return _problem_response(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            error_type="https://pja.local/errors/database-unavailable",
            title="Database Unavailable",
            detail=(
                "Database connection is currently unavailable. "
                "Verify your database configuration in .env and retry."
            ),
        )

    @app.exception_handler(Exception)
    async def handle_unexpected_error(request: Request, exc: Exception) -> JSONResponse:
        logger.exception(
            "Unhandled exception during request",
            extra={"extra_data": {"path": str(request.url.path), "method": request.method}},
        )
        return _problem_response(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            error_type="https://pja.local/errors/internal-server-error",
            title="Internal Server Error",
            detail="An unexpected internal error occurred.",
        )
