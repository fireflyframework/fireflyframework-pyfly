# Copyright 2026 Firefly Software Foundation.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
"""Global exception handler — RFC 7807 inspired error responses."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from http import HTTPStatus
from typing import Any

from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from pyfly.kernel.exceptions import (
    BadGatewayException,
    BulkheadException,
    BusinessException,
    CircuitBreakerException,
    ConflictException,
    DegradedServiceException,
    ForbiddenException,
    GatewayTimeoutException,
    GoneException,
    InfrastructureException,
    InvalidRequestException,
    LockedResourceException,
    MethodNotAllowedException,
    NotImplementedException,
    OperationTimeoutException,
    PayloadTooLargeException,
    PreconditionFailedException,
    PyFlyException,
    QuotaExceededException,
    RateLimitException,
    ResourceNotFoundException,
    SecurityException,
    ServiceUnavailableException,
    UnauthorizedException,
    UnsupportedMediaTypeException,
    ValidationException,
    underlying_error,
)


def _json_safe(value: Any) -> Any:
    """Coerce *value* into a JSON-serializable form, stringifying anything
    ``json.dumps`` cannot handle.

    Pydantic validation errors embed non-serializable members in ``ctx`` (e.g.
    the ``ValueError`` raised by a custom field validator); without this the
    error envelope would crash to a bare 500 instead of rendering the 422.
    """
    if isinstance(value, dict):
        return {str(k): _json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(v) for v in value]
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return str(value)


# Exception -> HTTP status code mapping (most specific first)
_STATUS_MAP: dict[type, int] = {
    # Business
    ValidationException: 422,
    ResourceNotFoundException: 404,
    ConflictException: 409,
    PreconditionFailedException: 412,
    GoneException: 410,
    InvalidRequestException: 400,
    LockedResourceException: 423,
    MethodNotAllowedException: 405,
    UnsupportedMediaTypeException: 415,
    PayloadTooLargeException: 413,
    # Security
    UnauthorizedException: 401,
    ForbiddenException: 403,
    SecurityException: 403,
    # Rate limiting
    QuotaExceededException: 429,
    RateLimitException: 429,
    # Resilience
    CircuitBreakerException: 503,
    BulkheadException: 503,
    ServiceUnavailableException: 503,
    DegradedServiceException: 503,
    OperationTimeoutException: 504,
    NotImplementedException: 501,
    # External
    BadGatewayException: 502,
    GatewayTimeoutException: 504,
    # Catch-all
    BusinessException: 400,
    InfrastructureException: 502,
}


def _get_status_code(exc: Exception) -> int:
    """Map exception type to HTTP status code."""
    for exc_type, status in _STATUS_MAP.items():
        if isinstance(exc, exc_type):
            return status
    return 500


def _try_convert(request: Request, exc: Exception) -> PyFlyException | None:
    """Translate a non-PyFly exception via the registered converter chain.

    Reads the per-app ``ExceptionConverterService`` stashed on ``app.state`` by
    ``create_app``, falling back to the built-in default chain. Returns the
    converted PyFly exception, or ``None`` when no converter matches (audit #202).
    """
    service = getattr(getattr(request, "app", None), "state", None)
    service = getattr(service, "pyfly_exception_converter_service", None)
    if service is None:
        from pyfly.web.converters import build_exception_converter_service

        service = build_exception_converter_service()
    try:
        return service.convert(exc)
    except Exception:  # noqa: BLE001 — a converter must never mask the original error
        return None


def _reason_phrase(status: int) -> str:
    """The HTTP reason phrase for *status* (used as the RFC 7807 ``title``)."""
    try:
        return HTTPStatus(status).phrase
    except ValueError:
        return "Error"


def _state_flag(request: Request, name: str, default: bool) -> bool:
    """A flag ``create_app`` keeps on ``app.state`` (``request.app`` raises if absent)."""
    try:
        return bool(getattr(request.app.state, name, default))
    except (KeyError, AttributeError):
        return default


def _problem_details_enabled(request: Request) -> bool:
    """Whether RFC 7807 responses are enabled."""
    return _state_flag(request, "pyfly_problem_details", False)


def _without_inputs(context: Any) -> Any:
    """*context* without the rejected value of each of its ``errors``."""
    if not isinstance(context, dict) or not isinstance(context.get("errors"), list):
        return context
    errors = [
        {name: value for name, value in error.items() if name != "input"} if isinstance(error, dict) else error
        for error in context["errors"]
    ]
    return {**context, "errors": errors}


async def global_exception_handler(request: Request, exc: Exception) -> Response:
    """Handle all exceptions with structured JSON responses.

    Emits the ``{"error": {...}}`` envelope by default; when
    ``pyfly.web.problem-details.enabled`` is set, emits RFC 7807
    ``application/problem+json`` instead (Spring Boot 3 parity).
    """
    original_exception = exc
    # An error that went through the command or query bus is answered as the error the handler raised.
    cause = underlying_error(exc)
    exc = cause if isinstance(cause, Exception) else exc

    # Translate known library exceptions (Pydantic, JSON, timeout, user-registered)
    # into the appropriate PyFly exception before deciding the status (audit #202).
    if not isinstance(exc, PyFlyException):
        converted = _try_convert(request, exc)
        if converted is not None:
            exc = converted

    if isinstance(exc, PyFlyException):
        status = _get_status_code(exc)
        message = exc.public_message or str(exc)
        code = exc.code or type(exc).__name__
        from pyfly.web.converters import may_show_inputs

        context = _json_safe(exc.context) if exc.context and exc.public_message is None else None
        if isinstance(exc, ValidationException) and not (
            _state_flag(request, "pyfly_validation_include_input", True) and may_show_inputs(exc)
        ):
            context = _without_inputs(context)
    else:
        status = 500
        message = "Internal server error"
        code = "INTERNAL_ERROR"
        context = None

    from pyfly.web.adapters.starlette.html_errors import render_html_error

    html_response = await render_html_error(request, status, message, exception=original_exception)
    if html_response is not None:
        return html_response
    return error_response(request, status, message, code=code, context=context)


def error_response(request: Request, status: int, message: str, *, code: str, context: Any = None) -> JSONResponse:
    """The body every error of the application has: the ``{"error": {...}}`` envelope, or an RFC 7807 problem
    document with ``pyfly.web.problem-details.enabled``. Filters that answer a request themselves use it too."""
    transaction_id = getattr(request.state, "transaction_id", str(uuid.uuid4()))
    timestamp = datetime.now(UTC).isoformat()
    if _problem_details_enabled(request):
        # RFC 7807 problem+json (extension members: code/transactionId/timestamp/context).
        problem: dict[str, Any] = {
            "type": "about:blank",
            "title": _reason_phrase(status),
            "status": status,
            "detail": message,
            "instance": request.url.path,
            "code": code,
            "transactionId": transaction_id,
            "timestamp": timestamp,
        }
        if context is not None:
            problem["context"] = context
        return JSONResponse(problem, status_code=status, media_type="application/problem+json")

    body: dict[str, Any] = {
        "error": {
            "message": message,
            "code": code,
            "transaction_id": transaction_id,
            "timestamp": timestamp,
            "status": status,
            "path": request.url.path,
        }
    }
    if context is not None:
        body["error"]["context"] = context
    return JSONResponse(body, status_code=status)
