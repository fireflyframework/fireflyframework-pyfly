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
"""What a value in the address, a header or a cookie becomes, and what the caller hears when it cannot."""

from __future__ import annotations

import enum
import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Any, Literal
from urllib.parse import urlencode

import pytest
from pydantic import Field
from starlette.requests import Request

from pyfly.kernel.exceptions import InvalidRequestException, PyFlyException, ValidationException
from pyfly.web.adapters.starlette.resolver import ParameterResolver
from pyfly.web.params import Cookie, Header, PathVar, QueryParam


class Color(enum.Enum):
    RED = "red"


class Sku:
    """A type of the application's own, built from text."""

    def __init__(self, text: str) -> None:
        if not text.startswith("S-"):
            raise ValueError("not a SKU")
        self.text = text


def _request(
    query: list[tuple[str, str]] | None = None, *, path: dict[str, str] | None = None, **headers: str
) -> Request:
    return Request(
        {
            "type": "http",
            "method": "GET",
            "path": "/",
            "query_string": urlencode(query or []).encode(),
            "path_params": path or {},
            "headers": [(name.replace("_", "-").encode(), value.encode()) for name, value in headers.items()],
        }
    )


async def _query(hint: Any, *values: str, default: Any = ...) -> Any:
    async def handler(value: Any = default) -> None: ...

    async def required(value: Any) -> None: ...

    target = required if default is ... else handler
    target.__annotations__["value"] = QueryParam[hint]
    resolved = await ParameterResolver(target).resolve(_request([("value", item) for item in values]))
    return resolved["value"]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("false", False),
        ("False", False),
        ("0", False),
        ("no", False),
        ("", False),
        ("true", True),
        ("1", True),
        ("on", True),
    ],
)
async def test_a_flag_means_what_it_says(text: str, expected: bool) -> None:
    assert await _query(bool, text) is expected


@pytest.mark.parametrize(
    ("hint", "text", "expected"),
    [
        (date, "2027-01-06", date(2027, 1, 6)),
        (datetime, "2027-01-06T10:30:00", datetime(2027, 1, 6, 10, 30)),
        (date | None, "2027-01-06", date(2027, 1, 6)),
        (int, "7", 7),
        (float, "1.5", 1.5),
        (Decimal, "10.10", Decimal("10.10")),
        (uuid.UUID, "7f0c1c1e-8d2c-4b55-9a53-3c1d5a8f8a11", uuid.UUID("7f0c1c1e-8d2c-4b55-9a53-3c1d5a8f8a11")),
        (Color, "red", Color.RED),
        (Literal["asc", "desc"], "desc", "desc"),
        (str, " kept as sent ", " kept as sent "),
    ],
)
async def test_a_value_becomes_the_declared_type(hint: Any, text: str, expected: Any) -> None:
    converted = await _query(hint, text)
    assert converted == expected
    assert type(converted) is type(expected)


@pytest.mark.parametrize(("hint", "text"), [(datetime, "2027"), (date, "0"), (int, "seven"), (bool, "maybe")])
async def test_text_that_is_not_of_the_declared_type_is_refused(hint: Any, text: str) -> None:
    """A bare number is not a date, although Pydantic reads one as seconds since 1970."""
    with pytest.raises(InvalidRequestException):
        await _query(hint, text)


async def test_a_repeated_scalar_keeps_its_last_value() -> None:
    assert await _query(int, "1", "2") == 2


async def test_a_type_of_the_application_is_built_from_the_text() -> None:
    assert (await _query(Sku, "S-1")).text == "S-1"
    with pytest.raises(InvalidRequestException):
        await _query(Sku, "nonsense")


@pytest.mark.parametrize(
    ("hint", "sent", "expected"),
    [
        (list[int], ["1", "22"], [1, 22]),
        (list[str], ["abc"], ["abc"]),
        (list[Color] | None, ["red"], [Color.RED]),
        (set[str], ["a", "b", "a"], {"a", "b"}),
        (tuple[int, ...], ["3", "4"], (3, 4)),
    ],
)
async def test_a_repeated_parameter_is_a_list_of_values(hint: Any, sent: list[str], expected: Any) -> None:
    assert await _query(hint, *sent) == expected


async def test_a_list_parameter_that_is_not_sent_keeps_its_default() -> None:
    assert await _query(list[int], default=None) is None


@pytest.mark.parametrize("hint", [Annotated[int, Field(ge=1, le=20)], Annotated[int, Field(ge=1, le=20)] | None])
async def test_a_value_out_of_its_declared_range_is_refused(hint: Any) -> None:
    assert await _query(hint, "20") == 20
    with pytest.raises(ValidationException) as refused:
        await _query(hint, "21")
    assert refused.value.context["errors"] == [
        {
            "type": "less_than_equal",
            "loc": ["query", "value"],
            "msg": "Input should be less than or equal to 20",
            "ctx": {"le": 20},
        }
    ]


async def test_each_item_of_a_list_is_checked() -> None:
    with pytest.raises(ValidationException) as refused:
        await _query(list[Annotated[int, Field(ge=1)]], "5", "0")
    assert refused.value.context["errors"][0]["loc"] == ["query", "value", 1]


SECRET = "s3cr3t-value"


@pytest.mark.parametrize("source", ["query", "path", "header", "cookie"])
async def test_a_value_that_cannot_be_converted_is_named_by_its_parameter_only(source: str) -> None:
    async def handler(token: Any) -> None: ...

    marker = {"query": QueryParam, "path": PathVar, "header": Header, "cookie": Cookie}[source]
    handler.__annotations__["token"] = marker[int]
    request = {
        "query": _request([("token", SECRET)]),
        "path": _request(path={"token": SECRET}),
        "header": _request(token=SECRET),
        "cookie": _request(cookie=f"token={SECRET}"),
    }[source]
    with pytest.raises(InvalidRequestException) as refused:
        await ParameterResolver(handler).resolve(request)
    error: PyFlyException = refused.value
    assert error.code == "TYPE_CONVERSION_ERROR"
    assert error.context == {"parameter": "token", "location": source, "expected": "int"}
    assert "token" in str(error)
    assert SECRET not in str(error)
