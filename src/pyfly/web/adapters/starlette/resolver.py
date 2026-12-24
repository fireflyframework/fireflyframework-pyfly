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
"""ParameterResolver — inspects handler signatures and auto-binds from Request."""

from __future__ import annotations

import inspect
import types
import typing
from dataclasses import dataclass
from typing import Any, Union, get_args, get_origin

from pydantic import BaseModel
from starlette.requests import Request

from pyfly.kernel.exceptions import InvalidRequestException
from pyfly.web.message_converters import JsonMessageConverter, MessageConverter, MessageConverterRegistry
from pyfly.web.params import (
    Body,
    Cookie,
    File,
    Form,
    Header,
    PathVar,
    QueryParam,
    UploadedFile,
    declared_type,
    inspect_binding,
)
from pyfly.web.text_values import TextValue

_MISSING = object()
# Fallback reader when no app-level registry is present (e.g. a unit-constructed resolver).
_DEFAULT_READER: MessageConverter = JsonMessageConverter()
# The bindings whose value arrives as text.
_TEXT_BINDINGS = (PathVar, QueryParam, Header, Cookie)


def _permits_none(tp: Any) -> bool:
    """True if the type annotation explicitly allows None (Optional[T] / T | None / NoneType)."""
    if tp is type(None):
        return True
    if get_origin(tp) is Union or isinstance(tp, types.UnionType):
        return any(a is type(None) for a in get_args(tp))
    return False


@dataclass
class ResolvedParam:
    """Metadata for a single resolved parameter."""

    name: str
    binding_type: Any
    inner_type: Any
    default: Any = _MISSING
    validate: bool = False
    required: bool = True
    text: TextValue | None = None  # a path variable, query parameter, header or cookie


class ParameterResolver:
    """Inspects a handler method's signature and resolves parameters from a Request.

    At startup, inspects type hints to detect PathVar, QueryParam, Body, Header, Cookie.
    At runtime, resolves each parameter from the Starlette Request.
    """

    def __init__(self, handler: Any) -> None:
        self.params = self._inspect(handler)

    def _inspect(self, handler: Any) -> list[ResolvedParam]:
        hints = typing.get_type_hints(handler, include_extras=True)
        sig = inspect.signature(handler)
        params: list[ResolvedParam] = []

        for name, param in sig.parameters.items():
            if name == "self":
                continue

            hint = hints.get(name)
            if hint is None:
                continue

            # Support injecting the raw Starlette Request
            if hint is Request:
                params.append(ResolvedParam(name=name, binding_type=Request, inner_type=Request))
                continue

            # Recover the binding marker from the annotation metadata.
            # ``inspect_binding`` peels ``Valid`` and any binding alias, handling
            # the flattened ``Valid[Body[T]]`` -> ``Annotated[T, _BODY, _VALID]`` form.
            binding, inner_type, validate = inspect_binding(hint)
            if binding is None:
                continue

            default = param.default if param.default is not inspect.Parameter.empty else _MISSING
            # A param is required when it has no Python default and its type does not admit None.
            # Body is validated/handled separately, so only scalar bindings enforce presence here.
            required = default is _MISSING and not _permits_none(inner_type)

            params.append(
                ResolvedParam(
                    name=name,
                    binding_type=binding,
                    inner_type=inner_type,
                    default=default,
                    validate=validate,
                    required=required,
                    text=TextValue(declared_type(hint)) if binding in _TEXT_BINDINGS else None,
                )
            )

        return params

    async def resolve(self, request: Request) -> dict[str, Any]:
        """Resolve all parameters from the request."""
        kwargs: dict[str, Any] = {}
        for param in self.params:
            value = await self._resolve_one(request, param)
            if param.validate:
                value = self._run_validation(value, param)
            kwargs[param.name] = value
        return kwargs

    async def _resolve_one(self, request: Request, param: ResolvedParam) -> Any:
        if param.binding_type is Request:
            return request
        if param.binding_type is PathVar:
            return self._resolve_path_var(request, param)
        if param.binding_type is QueryParam:
            return self._resolve_query_param(request, param)
        if param.binding_type is Form:
            from pyfly.web.adapters.starlette.form_binding import bind_form

            return await bind_form(request, param.name, param.inner_type, param.default, param.default is not _MISSING)
        if param.binding_type is Body:
            return await self._resolve_body(request, param)
        if param.binding_type is Header:
            return self._resolve_header(request, param)
        if param.binding_type is Cookie:
            return self._resolve_cookie(request, param)
        if param.binding_type is File:
            return await self._resolve_file(request, param)
        return None  # pragma: no cover

    def _resolve_path_var(self, request: Request, param: ResolvedParam) -> Any:
        raw = request.path_params.get(param.name)
        if raw is None:
            if param.default is not _MISSING:
                return param.default
            msg = f"Missing path variable: {param.name}"
            raise ValueError(msg)
        return self._convert([raw], param, "path")

    def _resolve_query_param(self, request: Request, param: ResolvedParam) -> Any:
        raw = request.query_params.getlist(param.name)
        if not raw:
            if param.default is not _MISSING:
                return param.default
            if param.required:
                raise InvalidRequestException(
                    f"Missing required query parameter: {param.name}",
                    code="MISSING_PARAMETER",
                    context={"parameter": param.name, "location": "query"},
                )
            return None
        return self._convert(raw, param, "query")

    def _select_reader(self, request: Request) -> MessageConverter:
        """Pick a message converter for the request Content-Type (app registry or default)."""
        try:
            candidate = getattr(request.app.state, "pyfly_message_converters", None)
        except (KeyError, AttributeError):
            candidate = None
        if isinstance(candidate, MessageConverterRegistry):
            reader = candidate.find_reader(request.headers.get("content-type"))
            if reader is not None:
                return reader
        return _DEFAULT_READER

    async def _resolve_body(self, request: Request, param: ResolvedParam) -> Any:
        body_bytes = await request.body()
        if param.inner_type is bytes:
            return body_bytes
        # Scalar/str bodies are format-agnostic — keep the simple constructor path.
        if not (isinstance(param.inner_type, type) and issubclass(param.inner_type, BaseModel)):
            return param.inner_type(body_bytes.decode())

        reader = self._select_reader(request)
        if param.validate:
            # Valid[Body[T]] or Valid[T]: catch Pydantic errors for a structured 422
            from pydantic import ValidationError as PydanticValidationError

            try:
                return reader.read(body_bytes, param.inner_type)
            except PydanticValidationError as exc:
                raise self._rejected_body(request, exc) from exc
        return reader.read(body_bytes, param.inner_type)

    @staticmethod
    def _rejected_body(request: Request, error: Any) -> Exception:
        """The answer to a body that is not valid: the application's own converter's, when one comes before the
        built-in converter, or the documented 422, which shows the caller the values it sent."""
        from pyfly.web.converters import ExceptionConverterService, PydanticExceptionConverter, validation_exception

        try:
            service = getattr(request.app.state, "pyfly_exception_converter_service", None)
        except (KeyError, AttributeError):
            service = None
        converter = service.converter_for(error) if isinstance(service, ExceptionConverterService) else None
        if converter is None or isinstance(converter, PydanticExceptionConverter):
            return validation_exception(error, include_input=True)
        return converter.convert(error)

    def _resolve_header(self, request: Request, param: ResolvedParam) -> Any:
        header_name = param.name.replace("_", "-")
        raw = request.headers.getlist(header_name)
        if not raw:
            if param.default is not _MISSING:
                return param.default
            if param.required:
                raise InvalidRequestException(
                    f"Missing required header: {header_name}",
                    code="MISSING_PARAMETER",
                    context={"parameter": header_name, "location": "header"},
                )
            return None
        return self._convert(raw, param, "header", name=header_name)

    def _resolve_cookie(self, request: Request, param: ResolvedParam) -> Any:
        raw = request.cookies.get(param.name)
        if raw is None:
            if param.default is not _MISSING:
                return param.default
            if param.required:
                raise InvalidRequestException(
                    f"Missing required cookie: {param.name}",
                    code="MISSING_PARAMETER",
                    context={"parameter": param.name, "location": "cookie"},
                )
            return None
        return self._convert([raw], param, "cookie")

    @staticmethod
    def _convert(texts: list[Any], param: ResolvedParam, location: str, *, name: str | None = None) -> Any:
        """The declared type's value of a parameter that arrived as *texts* (several when it was repeated)."""
        text = param.text
        assert text is not None  # every binding that reaches this is one of _TEXT_BINDINGS
        # A scalar that was repeated keeps the value it always had: the last one of a query, the first header.
        chosen = texts if text.repeated else [texts[-1] if location == "query" else texts[0]]
        return text.convert(chosen, name=name or param.name, location=location)

    def _run_validation(self, value: Any, param: ResolvedParam) -> Any:
        """Run Pydantic validation on a resolved value.

        For BaseModel instances (already validated by model_validate_json), this
        re-validates to produce structured 422 errors via ValidationException.
        For dicts, validates against the inner_type model.
        """
        if value is None:
            return value

        if isinstance(value, BaseModel):
            # Already a model instance (from Body resolution) — it's valid
            return value

        if isinstance(value, dict) and isinstance(param.inner_type, type) and issubclass(param.inner_type, BaseModel):
            from pyfly.validation.helpers import validate_model

            return validate_model(param.inner_type, value)

        return value

    async def _resolve_file(self, request: Request, param: ResolvedParam) -> Any:
        """Resolve a File[UploadedFile] or File[list[UploadedFile]] parameter."""
        from pyfly.web.adapters.starlette.form_binding import parse_form

        form = await parse_form(request)

        # Check if inner type is list[UploadedFile] (multi-file)
        if get_origin(param.inner_type) is list:
            files = form.getlist(param.name)
            return [self._wrap_upload(f) for f in files if hasattr(f, "filename")]

        # Single file
        upload = form.get(param.name)
        if upload is None or not hasattr(upload, "filename"):
            if param.default is not _MISSING:
                return param.default
            return None
        return self._wrap_upload(upload)

    @staticmethod
    def _wrap_upload(upload: Any) -> UploadedFile:
        """Wrap a Starlette UploadFile into PyFly's UploadedFile."""
        return UploadedFile(
            filename=upload.filename or "",
            content_type=upload.content_type or "application/octet-stream",
            size=upload.size or 0,
            _file=upload.file,
        )
