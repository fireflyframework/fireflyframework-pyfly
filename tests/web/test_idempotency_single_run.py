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
"""Two requests with one idempotency key at the same instant: the handler runs once."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from datetime import timedelta
from typing import Any

import httpx
import pytest
from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from pyfly.cache.adapters.memory import InMemoryCache
from pyfly.web.adapters.starlette.filter_chain import WebFilterChainMiddleware
from pyfly.web.adapters.starlette.filters.idempotency_filter import IdempotencyWebFilter
from pyfly.web.idempotency import allow_anonymous_idempotency

Handler = Callable[[Request], Awaitable[Response]]


class Payments:
    """A handler that stops half way until it is let go."""

    def __init__(self) -> None:
        self.runs = 0
        self.entered = asyncio.Event()
        self.finish = asyncio.Event()
        self.answer: Response | Exception = JSONResponse({"paid": True}, status_code=201)

    async def __call__(self, request: Request) -> Response:
        self.runs += 1
        self.entered.set()
        await self.finish.wait()
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer


def _client(payments: Payments, cache: InMemoryCache | None = None, **options: Any) -> httpx.AsyncClient:
    @allow_anonymous_idempotency
    async def pay(request: Request) -> Response:
        return await payments(request)

    web_filter = IdempotencyWebFilter(cache or InMemoryCache(), **options)
    app = Starlette(
        routes=[Route("/pay", pay, methods=["POST"])],
        middleware=[Middleware(WebFilterChainMiddleware, filters=[web_filter])],
    )
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app, raise_app_exceptions=False), base_url="http://t")


def _pay(client: httpx.AsyncClient, body: str = "ten") -> asyncio.Task[httpx.Response]:
    return asyncio.create_task(client.post("/pay", content=body, headers={"Idempotency-Key": "k1"}))


async def test_the_second_of_two_requests_is_told_that_the_first_is_running() -> None:
    payments = Payments()
    async with _client(payments) as client:
        first = _pay(client)
        await payments.entered.wait()

        second = await asyncio.wait_for(_pay(client), 5)
        assert (second.status_code, second.json()["error"]["code"]) == (409, "IDEMPOTENCY_KEY_IN_PROGRESS")
        assert int(second.headers["retry-after"]) > 0
        assert (await asyncio.wait_for(_pay(client, "ninety"), 5)).status_code == 422

        payments.finish.set()
        assert (await first).status_code == 201
        assert (await _pay(client)).headers["idempotency-replayed"] == "true"
    assert payments.runs == 1


@pytest.mark.parametrize("failure", [JSONResponse({}, status_code=503), RuntimeError("no database")])
async def test_a_failed_request_lets_the_next_one_run(failure: Response | Exception) -> None:
    payments = Payments()
    payments.finish.set()
    payments.answer = failure
    async with _client(payments) as client:
        assert (await _pay(client)).status_code >= 500
        payments.answer = JSONResponse({"paid": True}, status_code=201)
        assert (await _pay(client)).status_code == 201


async def test_a_cancelled_request_lets_the_next_one_run() -> None:
    payments = Payments()
    async with _client(payments) as client:
        first = _pay(client)
        await payments.entered.wait()
        first.cancel()
        with pytest.raises(asyncio.CancelledError):
            await first
        payments.finish.set()
        assert (await _pay(client)).status_code == 201


async def test_a_process_that_died_keeps_the_key_only_for_the_time_of_a_claim() -> None:
    class ClaimCache(InMemoryCache):
        claimed_for: timedelta | None = None

        async def put_if_absent(self, key: str, value: Any, ttl: timedelta | None = None) -> bool:
            self.claimed_for = ttl
            return await super().put_if_absent(key, value, ttl=ttl)

    cache = ClaimCache()
    died, alive = Payments(), Payments()
    async with _client(died, cache, claim_seconds=90) as before, _client(alive, cache) as after:
        lost = _pay(before)
        await died.entered.wait()  # and never answers
        assert cache.claimed_for == timedelta(seconds=90)
        await cache.clear()  # the claim ended
        alive.finish.set()
        assert (await _pay(after)).status_code == 201
        lost.cancel()


async def test_an_answer_without_a_body_is_replayed() -> None:
    payments = Payments()
    payments.finish.set()
    payments.answer = Response(status_code=204)
    async with _client(payments) as client:
        answers = [await _pay(client) for _ in range(2)]
    assert [(answer.status_code, answer.content) for answer in answers] == [(204, b""), (204, b"")]
    assert answers[1].headers["idempotency-replayed"] == "true"
    assert payments.runs == 1


async def test_an_answer_that_cannot_be_stored_still_reaches_the_caller() -> None:
    """The payment was made: a cache that fails afterwards must not turn it into an error to retry."""

    class FailingCache(InMemoryCache):
        async def put(self, key: str, value: Any, ttl: timedelta | None = None) -> None:
            if "status" in value:  # the answer; the claim was taken before
                raise ConnectionError("cache away")
            await super().put(key, value, ttl=ttl)

    payments = Payments()
    payments.finish.set()
    async with _client(payments, FailingCache()) as client:
        assert (await _pay(client)).status_code == 201
