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
"""A parameter declared as a class of the application: the value is what the class's constructor makes of the text."""

from __future__ import annotations

import asyncio
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Annotated, Any, NamedTuple, NewType

import pytest
from pydantic import BaseModel, RootModel
from pydantic.dataclasses import dataclass as pydantic_dataclass
from starlette.testclient import TestClient

from pyfly.container import rest_controller
from pyfly.context import ApplicationContext
from pyfly.core import Config
from pyfly.kernel.exceptions import ResourceNotFoundException
from pyfly.web import Cookie, Header, PathVar, QueryParam, get_mapping, request_mapping
from pyfly.web.adapters.fastapi.app import create_app as create_fastapi_app
from pyfly.web.adapters.starlette import create_app as create_starlette_app


@dataclass(frozen=True)
class OrderId:
    value: str

    def __post_init__(self) -> None:
        if not self.value.startswith("A-"):
            raise ValueError("an order's number starts with A-")
        if self.value == "A-0":
            raise ResourceNotFoundException("no such order", code="NO_ORDER")


@pydantic_dataclass(frozen=True)
class Checked:
    value: str


class Key(NamedTuple):
    value: str


class Plain:
    def __init__(self, value: str) -> None:
        self.value = value


class Text(str):
    @property
    def value(self) -> str:
        return str(self)


class Root(RootModel[str]):
    @property
    def value(self) -> str:
        return self.root


Alias = NewType("Alias", str)


@dataclass(frozen=True)
class Point:
    x: str
    y: str


class Body(BaseModel):
    value: str


@rest_controller
@request_mapping("/orders")
class Orders:
    @get_mapping("/dataclass/{id}")
    async def by_dataclass(self, id: PathVar[OrderId]) -> str:
        return f"{type(id).__name__} {id.value}"

    @get_mapping("/checked/{id}")
    async def by_checked(self, id: PathVar[Checked]) -> str:
        return f"{type(id).__name__} {id.value}"

    @get_mapping("/tuple/{id}")
    async def by_tuple(self, id: PathVar[Key]) -> str:
        return f"{type(id).__name__} {id.value}"

    @get_mapping("/plain/{id}")
    async def by_plain(self, id: PathVar[Plain]) -> str:
        return f"{type(id).__name__} {id.value}"

    @get_mapping("/text/{id}")
    async def by_text(self, id: PathVar[Text]) -> str:
        return f"{type(id).__name__} {id.value}"

    @get_mapping("/root/{id}")
    async def by_root(self, id: PathVar[Root]) -> str:
        return f"{type(id).__name__} {id.value}"

    @get_mapping("/alias/{id}")
    async def by_alias(self, id: PathVar[Alias]) -> str:
        return f"{type(id).__name__} {id}"

    @get_mapping("/point/{id}")
    async def by_point(self, id: PathVar[Point]) -> str:
        return id.x

    @get_mapping("/body/{id}")
    async def by_body(self, id: PathVar[Body]) -> str:
        return id.value

    @get_mapping("/elsewhere")
    async def elsewhere(
        self,
        id: QueryParam[OrderId | None] = None,
        ids: QueryParam[list[OrderId]] = None,  # type: ignore[assignment]
        keys: QueryParam[list[Annotated[Plain, "a note"]]] = None,  # type: ignore[assignment]
        x_order: Header[Key | None] = None,
        order: Cookie[Plain | None] = None,
    ) -> dict[str, Any]:
        return {
            "id": id and id.value,
            "ids": [one.value for one in ids or []],
            "keys": [one.value for one in keys or []],
            "header": x_order and x_order.value,
            "cookie": order and order.value,
        }


@pytest.fixture(params=[create_starlette_app, create_fastapi_app])
def client(request: pytest.FixtureRequest) -> Iterator[TestClient]:
    context = ApplicationContext(Config({}))
    context.register_bean(Orders)
    with asyncio.Runner() as runner:
        runner.run(context.start())
        yield TestClient(request.param(context=context), raise_server_exceptions=False)
        runner.run(context.stop())


@pytest.mark.parametrize(
    ("path", "name"),
    [
        ("dataclass", "OrderId"),
        ("checked", "Checked"),
        ("tuple", "Key"),
        ("plain", "Plain"),
        ("text", "Text"),
        ("root", "Root"),
        ("alias", "str"),
    ],
)
def test_a_class_of_the_application_is_built_from_the_text(client: TestClient, path: str, name: str) -> None:
    answer = client.get(f"/orders/{path}/A-1")
    assert (answer.status_code, answer.json()) == (200, f"{name} A-1")


def test_it_is_built_wherever_the_text_comes_from(client: TestClient) -> None:
    client.cookies.set("order", "A-6")
    answer = client.get("/orders/elsewhere?id=A-1&ids=A-2&ids=A-3&keys=A-4&keys=A-5", headers={"X-Order": "A-7"})
    assert answer.json() == {
        "id": "A-1",
        "ids": ["A-2", "A-3"],
        "keys": ["A-4", "A-5"],
        "header": "A-7",
        "cookie": "A-6",
    }


@pytest.mark.parametrize("path", ["dataclass/B-1", "point/A-1", "body/A-1", "elsewhere?ids=A-1&ids=B-2"])
def test_a_text_the_constructor_refuses_is_a_bad_request_that_does_not_repeat_it(client: TestClient, path: str) -> None:
    answer = client.get(f"/orders/{path}")
    assert (answer.status_code, answer.json()["error"]["code"]) == (400, "TYPE_CONVERSION_ERROR")
    assert path[-3:] not in answer.json()["error"]["message"]


def test_the_document_describes_it_as_text(client: TestClient) -> None:
    """It described a dataclass as an object, and a plain class kept the application from being built."""
    paths = client.get("/openapi.json").json()["paths"]
    schemas = {
        path.split("/")[2]: [parameter["schema"] for parameter in methods["get"]["parameters"]]
        for path, methods in paths.items()
        if path.startswith("/orders")
    }
    for own in ("dataclass", "checked", "tuple", "plain", "text"):
        assert schemas[own] == [{"type": "string"}]
    assert schemas["elsewhere"][1]["items"] == {"type": "string"}


def test_an_error_of_the_application_in_the_constructor_is_answered_as_itself(client: TestClient) -> None:
    answer = client.get("/orders/dataclass/A-0")
    assert (answer.status_code, answer.json()["error"]["code"]) == (404, "NO_ORDER")
