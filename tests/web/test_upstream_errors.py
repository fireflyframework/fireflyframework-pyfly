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
"""What the caller of an application learns when another service fails: that it failed, and nothing of the call.

The address, path, query and body of a call name an internal system, and carry identifiers and tokens."""

from __future__ import annotations

import asyncio
from collections.abc import Iterator
from typing import Any

import httpx
import pytest
from starlette.testclient import TestClient

from pyfly.client import get, service_client
from pyfly.client.exceptions import ServiceClientException, map_http_error
from pyfly.client.protocols.graphql_client import GraphQLClient
from pyfly.client.protocols.soap_client import SoapClient
from pyfly.container import rest_controller
from pyfly.context import ApplicationContext
from pyfly.core import Config
from pyfly.cqrs.exceptions import CommandProcessingException
from pyfly.security.oauth2.resource_server import OpaqueTokenIntrospector
from pyfly.web import get_mapping, request_mapping
from pyfly.web.adapters.fastapi.app import create_app as create_fastapi_app
from pyfly.web.adapters.starlette import create_app as create_starlette_app

ADDRESS = "https://people.internal:8443/v1"
SECRETS = ("people.internal", "12345678Z", "t0ken", "row 7 of ledger")


def _answer(request: httpx.Request) -> httpx.Response:
    """The other service, without a network."""
    if "unreachable" in str(request.url):
        raise httpx.ConnectError(f"cannot connect to {request.url}", request=request)
    status = int(request.url.params.get("status", "503"))
    return httpx.Response(status, text="failed at row 7 of ledger", request=request)


async def _answer_async(_transport: Any, request: httpx.Request) -> httpx.Response:
    return _answer(request)


@service_client(base_url=ADDRESS, retry=False, circuit_breaker=False)
class People:
    @get("/people/{number}")
    async def person(self, number: str, token: str, status: str) -> dict[str, Any]: ...  # type: ignore[empty-body]


@rest_controller
@request_mapping("/calls")
class Calls:
    def __init__(self, people: People) -> None:
        self._people = people

    @get_mapping("/declarative")
    async def declarative(self) -> Any:
        return await self._people.person("12345678Z", "t0ken", "503")

    @get_mapping("/declarative-missing")
    async def declarative_missing(self) -> Any:
        return await self._people.person("12345678Z", "t0ken", "404")

    @get_mapping("/raw")
    async def raw(self) -> Any:
        async with httpx.AsyncClient(base_url=ADDRESS) as client:
            (await client.get("/people/12345678Z?token=t0ken")).raise_for_status()

    @get_mapping("/unreachable")
    async def unreachable(self) -> Any:
        async with httpx.AsyncClient(base_url=ADDRESS) as client:
            await client.get("/people/12345678Z/unreachable?token=t0ken")

    @get_mapping("/mapped")
    async def mapped(self) -> Any:
        raise map_http_error(
            503, method="GET", url=f"{ADDRESS}/people/12345678Z?token=t0ken", body="failed at row 7 of ledger"
        )

    @get_mapping("/command")
    async def command(self) -> Any:
        error = map_http_error(503, method="GET", url=f"{ADDRESS}/people/12345678Z?token=t0ken")
        raise CommandProcessingException(message=f"Failed to process command: {error}", cause=error) from error

    @get_mapping("/graphql")
    async def graphql(self) -> Any:
        return await GraphQLClient(f"{ADDRESS}/graphql?token=t0ken").execute("query { person }")

    @get_mapping("/soap")
    async def soap(self) -> Any:
        return await SoapClient(f"{ADDRESS}/soap?token=t0ken").call("<x/>")

    @get_mapping("/token")
    async def token(self) -> Any:
        address = f"{ADDRESS}/unreachable?token=t0ken"
        return OpaqueTokenIntrospector(address, client_id="c", client_secret="s").introspect("12345678Z")


@pytest.fixture(params=[create_starlette_app, create_fastapi_app])
def client(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", _answer_async)
    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", lambda _transport, request: _answer(request))
    context = ApplicationContext(Config({}))
    context.register_bean(People)
    context.register_bean(Calls)
    with asyncio.Runner() as runner:
        runner.run(context.start())
        yield TestClient(request.param(context=context), raise_server_exceptions=False)
        runner.run(context.stop())


@pytest.mark.parametrize(
    "call",
    ["declarative", "declarative-missing", "raw", "unreachable", "mapped", "command", "graphql", "soap", "token"],
)
def test_the_answer_says_nothing_of_the_call(client: TestClient, call: str) -> None:
    answer = client.get(f"/calls/{call}")
    assert answer.status_code >= 400
    assert answer.json()["error"]["message"]
    for secret in SECRETS:
        assert secret not in answer.text


def test_the_application_still_learns_what_failed() -> None:
    error = map_http_error(404, method="GET", url="/people/12345678Z", body="gone")
    assert isinstance(error, ServiceClientException)
    assert (error.status_code, error.method, error.url, error.body) == (404, "GET", "/people/12345678Z", "gone")
    assert "/people/12345678Z" in str(error)
