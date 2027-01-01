"""Central HTTP responses for infrastructure failures, separate from business rules."""

import logging

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.clients.ai_client import (
    ModelAuthenticationError,
    ModelConfigurationError,
    ModelConnectionError,
    ModelServiceError,
    ModelTimeoutError,
)
from app.clients.sec_client import SecConfigurationError

logger = logging.getLogger(__name__)

INFRASTRUCTURE_ERROR_RESPONSES = {
    ModelConfigurationError: (
        503,
        "The model service is not configured, so analysis is unavailable.",
    ),
    ModelAuthenticationError: (
        503,
        "The model service rejected the API key. Check the key in backend/.env.",
    ),
    ModelTimeoutError: (504, "The model analysis timed out. Please try again later."),
    ModelConnectionError: (
        502,
        "Could not connect to the model service. Please try again later.",
    ),
    ModelServiceError: (
        502,
        "The model service is temporarily unavailable. Please try again later.",
    ),
    SecConfigurationError: (
        503,
        "The SEC data service is not configured. Check SEC_USER_AGENT on the backend.",
    ),
}

# Shown for any error that has no entry above, so no internal detail leaks.
FALLBACK_ERROR_MESSAGE = (
    "The server could not complete the request. Please try again later."
)


async def handle_infrastructure_error(request: Request, error: Exception):
    """Convert known infrastructure failures and hide unexpected internal details."""
    if isinstance(error, httpx.TimeoutException):
        status_code, detail = (
            504,
            "The upstream data request timed out. Please try again later.",
        )
    elif isinstance(error, httpx.HTTPError):
        status_code, detail = (
            502,
            "The upstream data service is temporarily unavailable. Please try again later.",
        )
    else:
        status_code, detail = next(
            (
                response
                for error_class, response in INFRASTRUCTURE_ERROR_RESPONSES.items()
                if isinstance(error, error_class)
            ),
            (500, FALLBACK_ERROR_MESSAGE),
        )

    # Do not log request bodies, credentials, SQL parameters or raw upstream exceptions.
    logger.error("Request failed: %s (HTTP %s)", type(error).__name__, status_code)
    return JSONResponse(status_code=status_code, content={"detail": detail})


def get_displayable_error_message(error: BaseException | None) -> str:
    """Return the text that is safe to show the user, without the raw exception."""
    _, detail = next(
        (
            response
            for error_class, response in INFRASTRUCTURE_ERROR_RESPONSES.items()
            if isinstance(error, error_class)
        ),
        (500, FALLBACK_ERROR_MESSAGE),
    )

    return detail


def register_exception_handlers(application: FastAPI):
    """Keep FastAPI's HTTP/business and request-validation handlers unchanged."""
    for error_class in (
        *INFRASTRUCTURE_ERROR_RESPONSES,
        httpx.HTTPError,
        Exception,
    ):
        application.add_exception_handler(error_class, handle_infrastructure_error)
