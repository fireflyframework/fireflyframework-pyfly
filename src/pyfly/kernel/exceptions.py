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
"""Unified exception hierarchy for PyFly.

All framework exceptions inherit from PyFlyException, enabling unified
error handling across modules. Mirrors fireflyframework-kernel's design.

Categories:
- BusinessException: Domain rule violations, validation errors
- SecurityException: Authentication and authorization errors
- InfrastructureException: Database, cache, messaging, network failures
- ExternalServiceException: Third-party and gateway failures
"""

from __future__ import annotations

from typing import Any

# =============================================================================
# Base Exception
# =============================================================================


class PyFlyException(Exception):
    """Base exception for all PyFly errors.

    Carries an optional error code and context dict for structured error data.
    This enables unified exception handling: catch PyFlyException to handle
    all framework errors, or catch specific subclasses for targeted handling.

    Args:
        message: Human-readable error description.
        code: Machine-readable error code (e.g. "VALIDATION_001").
        context: Arbitrary key-value pairs for error context and debugging.
    """

    #: What the application's own caller is told instead of the message and the context, for an error whose message
    #: names something that caller must not learn, such as the address of an internal call. ``None``: the message.
    public_message: str | None = None

    def __init__(
        self,
        message: str,
        code: str | None = None,
        context: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.context: dict[str, Any] = context if context is not None else {}


# =============================================================================
# Business Exceptions
# =============================================================================


class BusinessException(PyFlyException):
    """Domain rule violations and business logic errors."""


class ValidationException(BusinessException):
    """Input validation failures."""


class ResourceNotFoundException(BusinessException):
    """Requested resource does not exist."""


class ConflictException(BusinessException):
    """Operation conflicts with current state (e.g. duplicate, version mismatch)."""


class PreconditionFailedException(BusinessException):
    """A precondition for the operation was not met."""


class GoneException(BusinessException):
    """Requested resource has been permanently removed."""


class InvalidRequestException(BusinessException):
    """Request is syntactically valid but semantically incorrect."""


class DataIntegrityException(ConflictException):
    """Data integrity constraint violated (a duplicate key, a missing foreign row, a failed check).

    A conflict with the current state, so HTTP 409. The persistence layer raises it for its backends'
    integrity errors (``pyfly.data.exception_translation``), with ``context["violation"]`` (``unique``,
    ``foreign_key``, ``not_null``, ``check``, ``exclusion``) and ``context["constraint"]`` (the violated
    constraint's name, when the backend reports it) and a message that carries neither SQL nor values.
    """


class DuplicateKeyException(DataIntegrityException):
    """A unique or primary key constraint was violated (Spring's ``DuplicateKeyException``)."""


class ConcurrencyException(ConflictException):
    """Concurrent modification conflict (e.g. optimistic locking failure). HTTP 409."""


class OptimisticLockingFailureException(ConcurrencyException):
    """The entity was changed or deleted by another transaction since it was read: its optimistic lock
    (``VersionedMixin``) failed (Spring's ``OptimisticLockingFailureException``)."""


class LockedResourceException(BusinessException):
    """Resource is locked and cannot be modified."""


class MethodNotAllowedException(BusinessException):
    """The requested operation or HTTP method is not allowed on this resource."""


class UnsupportedMediaTypeException(BusinessException):
    """The provided media type or content type is not supported."""


class PayloadTooLargeException(BusinessException):
    """The request payload exceeds the maximum allowed size."""


# =============================================================================
# Security Exceptions
# =============================================================================


class SecurityException(PyFlyException):
    """Authentication and authorization errors."""


class UnauthorizedException(SecurityException):
    """Authentication is required but was not provided or is invalid."""


class ForbiddenException(SecurityException):
    """Authenticated caller lacks permission to perform the operation."""


class AuthorizationException(SecurityException):
    """Authorization policy denied access to the requested resource."""


# =============================================================================
# Infrastructure Exceptions
# =============================================================================


class InfrastructureException(PyFlyException):
    """Infrastructure failures: database, cache, messaging, network."""


class ServiceUnavailableException(InfrastructureException):
    """Downstream service is unavailable."""


class CircuitBreakerException(InfrastructureException):
    """Circuit breaker is open, operation rejected."""


class RateLimitException(InfrastructureException):
    """Request rate limit exceeded."""


class BulkheadException(InfrastructureException):
    """Bulkhead capacity exhausted, operation rejected to protect the system."""


class OperationTimeoutException(InfrastructureException):
    """Operation exceeded its allowed time limit."""


class RetryExhaustedException(InfrastructureException):
    """All retry attempts have been exhausted without success."""


class DegradedServiceException(InfrastructureException):
    """Service is running in a degraded state with reduced functionality."""


class NotImplementedException(InfrastructureException):
    """Requested operation is not yet implemented."""


# =============================================================================
# External Service Exceptions
# =============================================================================


class ExternalServiceException(InfrastructureException):
    """Failure communicating with an external or third-party service."""


class ThirdPartyServiceException(ExternalServiceException):
    """A third-party service returned an error or is unavailable."""


class BadGatewayException(ExternalServiceException):
    """Gateway received an invalid response from an upstream service."""


class GatewayTimeoutException(ExternalServiceException):
    """Gateway did not receive a timely response from an upstream service."""


class QuotaExceededException(RateLimitException):
    """API or resource quota has been exceeded."""


# =============================================================================
# Plugin Exceptions
# =============================================================================


class PluginException(PyFlyException):
    """Base exception for all plugin system errors."""


class PluginLoadError(PluginException):
    """A plugin could not be loaded or registered."""


class PluginStartError(PluginException):
    """A plugin's start/init hook raised an error."""


class PluginStopError(PluginException):
    """A plugin's stop/unload hook raised an error."""


class PluginStateError(PluginException):
    """An operation was attempted on a plugin in an incompatible state
    (e.g. starting an already-started plugin, or referencing an unknown id)."""


# =============================================================================
# Error classification
# =============================================================================


def underlying_error(exc: BaseException) -> BaseException:
    """The error *exc* stands for.

    An exception that only says where another one was raised declares ``stands_for_cause = True`` and carries it as
    ``cause`` (the command and query buses' wrappers do). It is answered, and judged, as that one; any other
    exception stands for itself."""
    while getattr(exc, "stands_for_cause", False) and isinstance(cause := getattr(exc, "cause", None), BaseException):
        exc = cause
    return exc


def is_expected_error(exc: BaseException) -> bool:
    """Whether *exc* is an *expected* error that should be logged cleanly.

    Expected errors are client/domain faults — validation failures, business
    rule violations, not-found, auth — i.e. ``BusinessException`` and
    ``SecurityException`` (the HTTP 4xx family). These are part of normal
    operation, so they are logged at WARNING **without** a stack trace and
    surfaced to users as clean messages rather than raw tracebacks.

    Everything else (``InfrastructureException`` and unexpected exceptions —
    the 5xx family) returns ``False`` and warrants a full traceback.
    """
    return isinstance(underlying_error(exc), BusinessException | SecurityException)
