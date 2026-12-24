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

from datetime import timedelta
from typing import Any

import pytest
from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route
from starlette.testclient import TestClient

from pyfly.cache.adapters.memory import InMemoryCache
from pyfly.container.ordering import HIGHEST_PRECEDENCE, get_order, order
from pyfly.security.context import SecurityContext
from pyfly.security.http_security import HttpSecurity
from pyfly.web.adapters.starlette.filter_chain import WebFilterChainMiddleware
from pyfly.web.adapters.starlette.filters.idempotency_filter import IDEMPOTENCY_REPLAYED_HEADER, IdempotencyWebFilter
from pyfly.web.filters import OncePerRequestFilter


@order(HIGHEST_PRECEDENCE + 250)
class HeaderAuthentication(OncePerRequestFilter):
    """Signs the caller in as late as the OAuth2 resource server does."""

    async def do_filter(self, request: Any, call_next: Any) -> Any:
        user = request.headers.get("x-user")
        request.state.security_context = SecurityContext(user_id=user) if user else SecurityContext.anonymous()
        return await call_next(request)


class Accounts:
    """An endpoint that answers with who asked and what they sent."""

    def __init__(self) -> None:
        self.calls = 0

    async def __call__(self, request: Request) -> JSONResponse:
        self.calls += 1
        user = request.state.security_context.user_id
        body = (await request.body()).decode()
        return JSONResponse({"user": user, "body": body, "call": self.calls}, status_code=201)


@pytest.fixture
def endpoint() -> Accounts:
    return Accounts()


def _client(endpoint: Accounts, *filters: Any, cache: InMemoryCache | None = None) -> TestClient:
    async def handler(request: Request) -> JSONResponse:
        return await endpoint(request)

    chain = [IdempotencyWebFilter(cache=cache or InMemoryCache()), HeaderAuthentication(), *filters]
    chain.sort(key=lambda web_filter: get_order(type(web_filter)))  # as create_app orders them
    return TestClient(
        Starlette(
            routes=[Route("/transfers", handler, methods=["POST"])],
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


def test_anonymous_requests_replay_only_the_same_request(endpoint: Accounts) -> None:
    client = _client(endpoint)
    first, again = _post(client), _post(client)
    assert again.json() == first.json()
    assert _post(client, body="another").status_code == 422


@pytest.mark.parametrize("credential", ["authorization", "cookie"])
def test_a_credential_the_chain_did_not_recognize_still_separates_callers(endpoint: Accounts, credential: str) -> None:
    client = _client(endpoint)
    _post(client, **{credential: "session=one"})
    other = _post(client, **{credential: "session=two"})
    assert IDEMPOTENCY_REPLAYED_HEADER not in other.headers
    assert endpoint.calls == 2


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
    assert len(cache.keys) == 1
    assert "ana" not in cache.keys[0] and "k1" not in cache.keys[0]
