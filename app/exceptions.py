"""
Domain exceptions and their FastAPI handlers.

Rule from the assignment's acceptance criteria: "Failures are handled with
clear statuses and without exposing secrets or internal stack traces."
Every handler here returns a clean, constant-shaped JSON error body and
logs the real exception server-side instead of returning it to the client.
"""
import logging
import uuid

from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse

logger = logging.getLogger("app.exceptions")


class AppError(Exception):
    """Base class for expected, handled application errors."""

    status_code: int = status.HTTP_400_BAD_REQUEST
    error_code: str = "app_error"

    def __init__(self, message: str, *, error_code: str | None = None, status_code: int | None = None):
        super().__init__(message)
        self.message = message
        if error_code:
            self.error_code = error_code
        if status_code:
            self.status_code = status_code


class NotFoundError(AppError):
    status_code = status.HTTP_404_NOT_FOUND
    error_code = "not_found"


class PermissionDeniedError(AppError):
    status_code = status.HTTP_403_FORBIDDEN
    error_code = "permission_denied"


class TenantMismatchError(AppError):
    status_code = status.HTTP_403_FORBIDDEN
    error_code = "tenant_mismatch"


class UnsafeSQLError(AppError):
    status_code = status.HTTP_400_BAD_REQUEST
    error_code = "unsafe_sql"


class ConnectionTestError(AppError):
    status_code = status.HTTP_400_BAD_REQUEST
    error_code = "connection_test_failed"


class FileProcessingError(AppError):
    status_code = 422  # HTTP 422 Unprocessable Content/Entity
    error_code = "file_processing_failed"


def _error_body(request_id: str, error_code: str, message: str) -> dict:
    return {"request_id": request_id, "error_code": error_code, "message": message}


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def handle_app_error(request: Request, exc: AppError):
        request_id = getattr(request.state, "request_id", str(uuid.uuid4()))
        logger.warning("AppError [%s] %s: %s", request_id, exc.error_code, exc.message)
        return JSONResponse(
            status_code=exc.status_code,
            content=_error_body(request_id, exc.error_code, exc.message),
        )

    @app.exception_handler(Exception)
    async def handle_unexpected_error(request: Request, exc: Exception):
        request_id = getattr(request.state, "request_id", str(uuid.uuid4()))
        logger.exception("Unhandled exception [%s]", request_id)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content=_error_body(request_id, "internal_error", "An unexpected error occurred."),
        )
