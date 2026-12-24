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
"""How the text of a path variable, a query parameter, a header or a cookie becomes the type a handler declares.

The declared type is read by Pydantic in its lax mode, so ``false`` is ``False``, ``2027-01-06`` is a date and the
constraints the OpenAPI document shows are checked. A type Pydantic does not know (a class of the application's own) is
built by calling it with the text.
"""

from __future__ import annotations

import types
from collections.abc import Callable, Sequence
from datetime import date, datetime
from typing import Annotated, Any, Union, get_args, get_origin

from pydantic import TypeAdapter, ValidationError
from pydantic.errors import PydanticSchemaGenerationError

from pyfly.kernel.exceptions import InvalidRequestException, ValidationException

_COLLECTIONS = (list, set, frozenset, tuple)

_LIMITS = frozenset(
    {
        "greater_than",
        "greater_than_equal",
        "less_than",
        "less_than_equal",
        "multiple_of",
        "finite_number",
        "too_short",
        "too_long",
        "string_too_short",
        "string_too_long",
        "string_pattern_mismatch",
        "decimal_max_digits",
        "decimal_max_places",
        "decimal_whole_digits",
        "date_past",
        "date_future",
        "datetime_past",
        "datetime_future",
        "timezone_naive",
        "timezone_aware",
    }
)
"""The errors of a value that has the declared type and breaks a declared limit."""


class TextValue:
    """The conversion of one parameter's text into the type *declared* (see the module documentation)."""

    def __init__(self, declared: Any) -> None:
        self._declared = _without_none(declared)
        bare = get_args(self._declared)[0] if get_origin(self._declared) is Annotated else self._declared
        self._bare = bare
        self.repeated = (get_origin(bare) or bare) in _COLLECTIONS
        items = [item for item in get_args(bare) if item is not Ellipsis] if self.repeated else [bare]
        self._temporal = any(item in (date, datetime) for item in items)
        self._read: Callable[[Any], Any] | None = None

    @property
    def expected(self) -> str:
        """The declared type's name, for an error message."""
        named = getattr(self._bare, "__name__", None) if get_origin(self._bare) is None else None
        return named or str(self._bare).replace("typing.", "")

    def convert(self, texts: Sequence[Any], *, name: str, location: str) -> Any:
        """The value of parameter *name*, whose texts came from *location* (``query``, ``path``...).

        Raises ``InvalidRequestException`` (400) for text that is not of the declared type, and
        ``ValidationException`` (422) for a value that breaks a declared limit. Neither repeats the value."""
        if self._declared is str:
            return texts[0]
        if self._bare is bool and texts[0] == "":
            return False
        if self._temporal and any(isinstance(text, str) and _is_number(text) for text in texts):
            raise self._not_of_the_type(name, location)  # Pydantic would read a point in time in seconds
        try:
            return self._reader()(list(texts) if self.repeated else texts[0])
        except ValidationError as error:
            errors = [
                {
                    "type": item["type"],
                    "loc": [location, name, *item["loc"]],
                    "msg": item["msg"],
                    **({"ctx": item["ctx"]} if "ctx" in item else {}),
                }
                for item in error.errors(include_input=False, include_url=False)
            ]
            if any(item["type"] not in _LIMITS for item in errors):
                raise self._not_of_the_type(name, location) from None
            detail = "; ".join(f"{name}: {item['msg']}" for item in errors)
            raise ValidationException(
                f"Validation failed: {detail}", code="VALIDATION_ERROR", context={"errors": errors}
            ) from None
        except (ValueError, TypeError):
            raise self._not_of_the_type(name, location) from None

    def _not_of_the_type(self, name: str, location: str) -> InvalidRequestException:
        return InvalidRequestException(
            f"Invalid value for {location} parameter '{name}': expected {self.expected}",
            code="TYPE_CONVERSION_ERROR",
            context={"parameter": name, "location": location, "expected": self.expected},
        )

    def _reader(self) -> Callable[[Any], Any]:
        if self._read is None:
            try:
                self._read = TypeAdapter(self._declared).validate_python
            except PydanticSchemaGenerationError:
                self._read = self._bare
        return self._read


def _without_none(declared: Any) -> Any:
    """*declared* without its ``None``: the first of the other types, when it is a union."""
    if get_origin(declared) is Union or isinstance(declared, types.UnionType):
        others = [option for option in get_args(declared) if option is not type(None)]
        return others[0] if others else str
    return declared


def _is_number(text: str) -> bool:
    try:
        float(text)
    except ValueError:
        return False
    return True
