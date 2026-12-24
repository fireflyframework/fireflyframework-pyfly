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
"""Whose answer an idempotency key replays: only the caller's own, only for the same request, and only once the
request is allowed."""

from __future__ import annotations

import logging
from datetime import timedelta
from typing import Any

import pytest
from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Mount, Route
from starlette.testclient import TestClient

from pyfly.cache.adapters.memory import InMemoryCache
from pyfly.container.ordering import HIGHEST_PRECEDENCE, get_order, order
from pyfly.security.context import SecurityContext
from pyfly.security.http_security import HttpSecurity
from pyfly.web.adapters.starlette.filter_chain import WebFilterChainMiddleware
from pyfly.web.adapters.starlette.filters.idempotency_filter import IDEMPOTENCY_REPLAYED_HEADER, IdempotencyWebFilter
from pyfly.web.filters import OncePerRequestFilter
from pyfly.web.idempotency import allow_anonymous_idempotency


@order(HIGHEST_PRECEDENCE + 250)
class HeaderAuthentication(OncePerRequestFilter):
    """Signs the caller in as late as the OAuth2 resource server does."""

    async def do_filter(self, request: Any, call_next: Any) -> Any:
        user, _, tenant = request.headers.get("x-user", "").partition("@")
        request.state.security_context = (
            SecurityContext(user_id=user, attributes={"tenant": tenant}) if user else SecurityContext.anonymous()
        )
        return await call_next(request)


class Accounts:
    """An endpoint that answers with who asked and what they sent."""

    def __init__(self) -> None:
        self.calls = 0
        self.status = 201

    async def __call__(self, request: Request) -> JSONResponse:
        self.calls += 1
        user = request.state.security_context.user_id
        body = (await request.body()).decode()
        return JSONResponse({"user": user, "body": body, "call": self.calls}, status_code=self.status)


@pytest.fixture
def endpoint() -> Accounts:
    return Accounts()


def _client(endpoint: Accounts, *filters: Any, cache: InMemoryCache | None = None) -> TestClient:
    async def handler(request: Request) -> JSONResponse:
        return await endpoint(request)

    @allow_anonymous_idempotency
    async def open_handler(request: Request) -> JSONResponse:
        return await endpoint(request)

    chain = [IdempotencyWebFilter(cache=cache or InMemoryCache()), HeaderAuthentication(), *filters]
    chain.sort(key=lambda web_filter: get_order(type(web_filter)))  # as create_app orders them
    return TestClient(
        Starlette(
            routes=[
                Route("/transfers", handler, methods=["POST"]),
                Mount("/open", routes=[Route("/sign-up", open_handler, methods=["POST"])]),
            ],
            middleware=[Middleware(WebFilterChainMiddleware, filters=chain)],
        )
    )


def _post(client: TestClient, *, body: str = "ten", path: str = "/transfers", **headers: str) -> Any:
    sent = {name.replace("_", "-"): value for name, value in headers.items()}
    return client.post(path, content=body, headers={"Idempotency-Key": "k1", **sent})


def test_another_caller_with_the_same_key_gets_an_answer_of_their_own(endpoint: Accounts) -> None:
    client = _client(endpoint)
    _post(client, x_user="ana")
    other = _post(client, x_user="ben")
    assert other.json() == {"user": "ben", "body": "ten", "call": 2}
    assert IDEMPOTENCY_REPLAYED_HEADER not in other.headers


def test_an_anonymous_caller_never_gets_the_answer_of_a_signed_in_one(endpoint: Accounts) -> None:
    client = _client(endpoint)
    _post(client, x_user="ana")
    assert _post(client).json()["user"] is None


def test_a_request_that_is_not_allowed_is_refused_before_any_replay(endpoint: Accounts) -> None:
    security = HttpSecurity()
    security.authorize_requests().any_request().authenticated()
    client = _client(endpoint, security.build())
    _post(client, x_user="ana")
    assert _post(client).status_code == 401
    assert endpoint.calls == 1


@pytest.mark.parametrize("changed", [{"body": "ten thousand"}, {"path": "/transfers?to=other"}])
def test_the_same_key_for_another_request_is_refused(endpoint: Accounts, changed: dict[str, str]) -> None:
    client = _client(endpoint)
    _post(client, x_user="ana")
    refused = _post(client, x_user="ana", **changed)
    assert refused.status_code == 422
    assert refused.json()["error"]["code"] == "IDEMPOTENCY_KEY_REUSED"
    assert "ana" not in refused.text
    assert endpoint.calls == 1


@pytest.mark.parametrize("credential", ["authorization", "cookie", "x-api-key"])
def test_a_caller_the_security_layer_did_not_recognize_is_never_replayed_an_answer(
    endpoint: Accounts, credential: str
) -> None:
    """The endpoint may check the credential itself, after the filter: it must see every request."""
    client = _client(endpoint)
    _post(client, **{credential: "of-ana"})
    for headers in ({credential: "of-ben"}, {credential: "of-ana"}, {}):
        assert IDEMPOTENCY_REPLAYED_HEADER not in _post(client, **headers).headers
    assert endpoint.calls == 4


def test_a_key_the_filter_cannot_use_is_told_once(endpoint: Accounts, caplog: pytest.LogCaptureFixture) -> None:
    client = _client(endpoint)
    with caplog.at_level(logging.WARNING):
        _post(client)
        _post(client)
    (warning,) = [line for line in caplog.messages if line.startswith("idempotency_key_ignored")]
    assert "POST /transfers" in warning


def test_an_endpoint_may_ask_for_anonymous_callers_to_be_replayed(endpoint: Accounts) -> None:
    client = _client(endpoint)
    first, again = _post(client, path="/open/sign-up"), _post(client, path="/open/sign-up")
    assert again.json() == first.json()
    assert again.headers[IDEMPOTENCY_REPLAYED_HEADER] == "true"
    assert _post(client, path="/open/sign-up", body="another").status_code == 422


def test_the_same_user_in_another_tenant_makes_another_request(endpoint: Accounts) -> None:
    client = _client(endpoint)
    _post(client, x_user="ana", x_tenant_id="north")
    assert _post(client, x_user="ana", x_tenant_id="south").json()["call"] == 2
    assert _post(client, x_user="ana", x_tenant_id="north").json()["call"] == 1


def test_the_tenant_of_the_signed_in_user_counts(endpoint: Accounts) -> None:
    client = _client(endpoint)
    _post(client, x_user="ana@north")
    assert _post(client, x_user="ana@south").json()["call"] == 2


def test_the_same_body_as_another_content_type_is_another_request(endpoint: Accounts) -> None:
    client = _client(endpoint)
    _post(client, x_user="ana", content_type="application/json")
    assert _post(client, x_user="ana", content_type="text/plain").status_code == 422


@pytest.mark.parametrize("status", [401, 403, 429])
def test_a_refusal_is_not_replayed_once_the_caller_is_allowed(endpoint: Accounts, status: int) -> None:
    client = _client(endpoint)
    endpoint.status = status
    assert _post(client, x_user="ana").status_code == status
    endpoint.status = 201
    assert _post(client, x_user="ana").status_code == 201


class RecordingCache(InMemoryCache):
    """Remembers the keys it is given."""

    def __init__(self) -> None:
        super().__init__()
        self.keys: list[str] = []

    async def put(self, key: str, value: Any, ttl: timedelta | None = None) -> None:
        self.keys.append(key)
        await super().put(key, value, ttl=ttl)


def test_the_stored_entry_names_neither_the_caller_nor_the_key(endpoint: Accounts) -> None:
    cache = RecordingCache()
    _post(_client(endpoint, cache=cache), x_user="ana")
    (name,) = set(cache.keys)
    assert "ana" not in name and "k1" not in name
