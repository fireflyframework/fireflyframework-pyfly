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
"""Converter utilities — exception translation and data format conversion.

Exception converters: chain of responsibility for translating external library
exceptions (Pydantic, JSON, SQLAlchemy, etc.) into PyFly exceptions.

XML converters: dict/BaseModel to XML string and XML string to dict using
Python's stdlib ``xml.etree.ElementTree`` (no extra dependencies).
"""

from __future__ import annotations

import json
import xml.etree.ElementTree as ET
from typing import TYPE_CHECKING, Any, Protocol, runtime_checkable

from pydantic import BaseModel, ValidationError

from pyfly.container.ordering import get_order
from pyfly.kernel.exceptions import (
    InvalidRequestException,
    OperationTimeoutException,
    PyFlyException,
    ValidationException,
    underlying_error,
)

if TYPE_CHECKING:
    from pyfly.context.application_context import ApplicationContext


@runtime_checkable
class ExceptionConverter(Protocol):
    """Converts external exceptions to PyFly exceptions."""

    def can_handle(self, exc: Exception) -> bool: ...

    def convert(self, exc: Exception) -> PyFlyException: ...


class ExceptionConverterService:
    """Chain of responsibility for exception conversion.

    Iterates through registered converters and returns the first match.
    """

    def __init__(self, converters: list[ExceptionConverter]) -> None:
        self._converters = converters

    def converter_for(self, exc: Exception) -> ExceptionConverter | None:
        """The converter that answers *exc*: the first one that can."""
        return next((converter for converter in self._converters if converter.can_handle(exc)), None)

    def convert(self, exc: Exception) -> PyFlyException | None:
        """Convert an exception, returning None if no converter matches."""
        converter = self.converter_for(exc)
        return None if converter is None else converter.convert(exc)


def validation_detail(error: ValidationError) -> str:
    """What *error* says, field by field, without the values: fit for a message or a log line."""
    return "; ".join(f"{'.'.join(str(loc) for loc in item['loc'])}: {item['msg']}" for item in error.errors())


def error_text(exc: BaseException) -> str:
    """The text of *exc* for a log line. ``str()`` of a Pydantic error, or of a bus's wrapper around one, shows the
    rejected values; this does not."""
    cause = underlying_error(exc)
    return f"Validation failed: {validation_detail(cause)}" if isinstance(cause, ValidationError) else str(exc)


#: Marks a validation error whose rejected values the caller sent.
_FROM_CALLER = "__pyfly_input_from_caller__"


def validation_exception(error: ValidationError, *, include_input: bool) -> ValidationException:
    """*error* as the exception the web layer answers with 422. With *include_input* each entry of
    ``context["errors"]`` shows the value it rejects, which is only right for a value the caller sent."""
    exception = ValidationException(
        f"Validation failed: {validation_detail(error)}",
        code="VALIDATION_ERROR",
        context={"errors": error.errors(include_input=include_input)},
    )
    if include_input:
        setattr(exception, _FROM_CALLER, True)
    return exception


def may_show_inputs(error: ValidationException) -> bool:
    """Whether the response may repeat the rejected values in *error*. Those of a Pydantic error may, only when the
    resolver found them in the request: ``validate_model()`` in a handler may have read them from a store. An error
    the application wrote itself is its own business."""
    return getattr(error, _FROM_CALLER, False) or not isinstance(error.__cause__, ValidationError)


class PydanticExceptionConverter:
    """Converts Pydantic ValidationError to PyFly ValidationException.

    The error may come from anything the handler validated, such as a row of a store or another service's answer, so
    it does not show the rejected values."""

    def can_handle(self, exc: Exception) -> bool:
        return isinstance(exc, ValidationError)

    def convert(self, exc: Exception) -> PyFlyException:
        assert isinstance(exc, ValidationError)
        return validation_exception(exc, include_input=False)


class JSONExceptionConverter:
    """Converts json.JSONDecodeError to PyFly InvalidRequestException."""

    def can_handle(self, exc: Exception) -> bool:
        return isinstance(exc, json.JSONDecodeError)

    def convert(self, exc: Exception) -> PyFlyException:
        assert isinstance(exc, json.JSONDecodeError)
        return InvalidRequestException(
            f"Invalid JSON: {exc.msg}",
            code="INVALID_JSON",
            context={"position": exc.pos},
        )


class TimeoutExceptionConverter:
    """Converts ``TimeoutError`` (and ``asyncio.TimeoutError``) to a 504-mapped exception."""

    def can_handle(self, exc: Exception) -> bool:
        return isinstance(exc, TimeoutError)

    def convert(self, exc: Exception) -> PyFlyException:
        return OperationTimeoutException(
            "Operation timed out",
            code="OPERATION_TIMEOUT",
        )


class SQLAlchemyIntegrityExceptionConverter:
    """Converts ``sqlalchemy.exc.IntegrityError`` to a PyFly 409 Conflict exception.

    The result is the persistence layer's translation (:mod:`pyfly.data.exception_translation`): a
    :class:`~pyfly.kernel.exceptions.DataIntegrityException` (a ``ConflictException``;
    ``DuplicateKeyException`` for a unique key) whose message and context name the violated constraint, and
    never the SQL statement or its bound values, which are logged at ``DEBUG`` server-side instead.

    Lazy-imports SQLAlchemy so this converter is a silent no-op when the library
    is not installed (``can_handle`` will always return ``False``).
    """

    def can_handle(self, exc: Exception) -> bool:
        try:
            from sqlalchemy.exc import IntegrityError  # noqa: PLC0415

            return isinstance(exc, IntegrityError)
        except ImportError:
            return False

    def convert(self, exc: Exception) -> PyFlyException:
        from pyfly.data.exception_translation import integrity_violation, translate_exception  # noqa: PLC0415

        translated = translate_exception(exc)
        if isinstance(translated, PyFlyException):
            return translated
        generic = integrity_violation(None, None)
        generic.__cause__ = exc
        return generic


class PersistenceExceptionConverter:
    """Converts every persistence exception the data layer translates (an optimistic-locking
    ``StaleDataError``, a backend's integrity error; :mod:`pyfly.data.exception_translation`) to its kernel
    exception, a 409. Repositories and units of work raise the kernel exceptions themselves; this catches
    one that reached the web layer untranslated (code that used a session directly)."""

    def can_handle(self, exc: Exception) -> bool:
        from pyfly.data.exception_translation import is_translatable  # noqa: PLC0415

        return is_translatable(exc)

    def convert(self, exc: Exception) -> PyFlyException:
        from pyfly.data.exception_translation import translate_exception  # noqa: PLC0415

        translated = translate_exception(exc)
        if translated is exc or not isinstance(translated, PyFlyException):
            raise TypeError(f"{type(exc).__name__} is not a persistence exception")
        return translated


class HttpxExceptionConverter:
    """Converts ``httpx.HTTPError`` (and subclasses) to PyFly gateway exceptions.

    - ``httpx.TimeoutException`` (and subclasses such as ``ConnectTimeout``,
      ``ReadTimeout``) → :class:`~pyfly.kernel.exceptions.GatewayTimeoutException`
      (HTTP **504**).
    - All other ``httpx.HTTPError`` subclasses (including ``ConnectError``,
      ``RemoteProtocolError``, etc.) →
      :class:`~pyfly.kernel.exceptions.BadGatewayException` (HTTP **502**).

    The text of the error is left out, because it holds the address of the call: an internal system, and whatever
    its path and query carry. The request log has it.

    Lazy-imports httpx so this converter is a no-op without the library.
    """

    def can_handle(self, exc: Exception) -> bool:
        try:
            import httpx  # noqa: PLC0415

            return isinstance(exc, httpx.HTTPError)
        except ImportError:
            return False

    def convert(self, exc: Exception) -> PyFlyException:
        try:
            import httpx  # noqa: PLC0415

            if isinstance(exc, httpx.TimeoutException):
                from pyfly.kernel.exceptions import GatewayTimeoutException  # noqa: PLC0415

                return GatewayTimeoutException("Upstream service timed out", code="GATEWAY_TIMEOUT")
        except ImportError:
            pass

        from pyfly.kernel.exceptions import BadGatewayException  # noqa: PLC0415

        return BadGatewayException("Upstream service error", code="BAD_GATEWAY")


class CircuitBreakerExceptionConverter:
    """Converts :class:`~pyfly.kernel.exceptions.CircuitBreakerException` to HTTP 503.

    The exception is already a PyFly exception, but registering it here allows
    the converter chain to handle it uniformly (and mirrors how Spring's
    ``CircuitBreakerExceptionConverter`` operates).  The ``errors.py`` status
    map already maps it to 503, so this converter produces the same result.
    """

    def can_handle(self, exc: Exception) -> bool:
        from pyfly.kernel.exceptions import CircuitBreakerException  # noqa: PLC0415

        return isinstance(exc, CircuitBreakerException)

    def convert(self, exc: Exception) -> PyFlyException:
        from pyfly.kernel.exceptions import ServiceUnavailableException  # noqa: PLC0415

        return ServiceUnavailableException(
            f"Circuit breaker open — service unavailable: {exc}",
            code="CIRCUIT_BREAKER_OPEN",
        )


def default_exception_converters() -> list[ExceptionConverter]:
    """The built-in converter chain consulted for non-PyFly exceptions.

    Mirrors Spring's registered ``*ExceptionConverter`` chain (validation, JSON,
    timeout, persistence). Users can contribute converters as beans implementing
    :class:`ExceptionConverter`, before or after these (:func:`build_exception_converter_service`).
    """
    return [
        PydanticExceptionConverter(),
        JSONExceptionConverter(),
        TimeoutExceptionConverter(),
        SQLAlchemyIntegrityExceptionConverter(),
        PersistenceExceptionConverter(),
        HttpxExceptionConverter(),
        CircuitBreakerExceptionConverter(),
    ]


def build_exception_converter_service(
    context: ApplicationContext | None = None,
) -> ExceptionConverterService:
    """Build the global :class:`ExceptionConverterService`.

    Combines the built-in converter chain with any user-provided
    :class:`ExceptionConverter` beans discovered in the application context, so
    arbitrary library exceptions are translated to the correct HTTP status
    before the global handler responds (audit #202).

    The first converter that can handle an exception answers it. A bean with a
    negative ``@order`` comes before the built-in converters, and so replaces the
    one for an exception they handle too; the others come after them.
    """
    beans: list[ExceptionConverter] = []
    if context is not None:
        for reg in context.container._registrations.values():
            inst = reg.instance
            if inst is not None and isinstance(inst, ExceptionConverter) and not isinstance(inst, type):
                beans.append(inst)
    beans.sort(key=lambda bean: get_order(type(bean)))
    first = [bean for bean in beans if get_order(type(bean)) < 0]
    return ExceptionConverterService([*first, *default_exception_converters(), *beans[len(first) :]])


# ---------------------------------------------------------------------------
# XML data conversion utilities
# ---------------------------------------------------------------------------


def _build_element(parent: ET.Element, key: str, value: Any) -> None:
    """Recursively attach *value* to *parent* as a child element named *key*."""
    if isinstance(value, BaseModel):
        _build_element(parent, key, value.model_dump(mode="json"))
    elif isinstance(value, dict):
        child = ET.SubElement(parent, key)
        for k, v in value.items():
            _build_element(child, k, v)
    elif isinstance(value, list):
        for item in value:
            _build_element(parent, key, item)
    elif value is None:
        child = ET.SubElement(parent, key)
    else:
        child = ET.SubElement(parent, key)
        child.text = str(value)


def dict_to_xml(data: Any, root_tag: str = "response") -> str:
    """Convert a dict, list, BaseModel, or primitive to an XML string.

    - ``BaseModel`` instances are converted via ``model_dump(mode="json")``.
    - ``list`` values produce repeated sibling elements named ``<item>``.
    - ``None`` produces an empty element.
    - Primitives are rendered as text content of the root element.
    """
    if isinstance(data, BaseModel):
        data = data.model_dump(mode="json")

    root = ET.Element(root_tag)

    if isinstance(data, dict):
        for key, value in data.items():
            _build_element(root, key, value)
    elif isinstance(data, list):
        for item in data:
            _build_element(root, "item", item)
    else:
        root.text = str(data)

    return ET.tostring(root, encoding="unicode", xml_declaration=True)


def _element_to_dict(element: ET.Element) -> dict[str, Any] | str | None:
    """Recursively convert an XML element to a dict, string, or None."""
    children = list(element)
    if not children:
        return element.text

    result: dict[str, Any] = {}
    for child in children:
        child_value = _element_to_dict(child)
        tag = child.tag
        if tag in result:
            existing = result[tag]
            if isinstance(existing, list):
                existing.append(child_value)
            else:
                result[tag] = [existing, child_value]
        else:
            result[tag] = child_value
    return result


def xml_to_dict(xml_string: str) -> dict[str, Any]:
    """Parse an XML string and return a dict representation.

    The root element becomes the single top-level key.  Repeated sibling
    elements with the same tag name are collected into a list.
    """
    root = ET.fromstring(xml_string)
    return {root.tag: _element_to_dict(root)}
