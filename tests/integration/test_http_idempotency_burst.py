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
"""Two processes that share a cache get one idempotent request at the same instant: one of them runs it.

PostgreSQL, MySQL, MariaDB and Redis with ``-m integration``.
"""

from __future__ import annotations

import asyncio
from typing import Any

import httpx
from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route

from pyfly.cache.adapters.postgres import PostgresCacheAdapter
from pyfly.testing import requires_docker
from pyfly.web.adapters.starlette.filter_chain import WebFilterChainMiddleware
from pyfly.web.adapters.starlette.filters.idempotency_filter import IdempotencyWebFilter
from pyfly.web.idempotency import allow_anonymous_idempotency
from tests.support.backend_matrix import RelationalBackend

CLIENTS = 8


async def _statuses_of_a_burst(caches: list[Any]) -> tuple[list[int], int]:
    """The answers to one request sent at once to a process for each of *caches*, and how often it ran."""
    runs = 0

    @allow_anonymous_idempotency
    async def pay(request: Request) -> JSONResponse:
        nonlocal runs
        runs += 1
        await asyncio.sleep(0.5)  # the others arrive meanwhile
        return JSONResponse({"paid": True}, status_code=201)

    def process(cache: Any) -> httpx.AsyncClient:
        app = Starlette(
            routes=[Route("/pay", pay, methods=["POST"])],
            middleware=[Middleware(WebFilterChainMiddleware, filters=[IdempotencyWebFilter(cache)])],
        )
        return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t")

    processes = [process(cache) for cache in caches]
    try:
        send = [processes[n % len(processes)].post("/pay", headers={"Idempotency-Key": "k"}) for n in range(CLIENTS)]
        answers = [answer.status_code for answer in await asyncio.gather(*send)]
        retried = await processes[0].post("/pay", headers={"Idempotency-Key": "k"})
        assert (retried.status_code, retried.headers["idempotency-replayed"]) == (201, "true")
    finally:
        for client in processes:
            await client.aclose()
    return sorted(answers), runs


async def test_one_process_runs_the_request_on_a_shared_database(relational_backend: RelationalBackend) -> None:
    caches = [PostgresCacheAdapter(relational_backend.create_engine()) for _ in range(2)]
    for cache in caches:
        await cache.start()
    assert await _statuses_of_a_burst(caches) == ([201] + [409] * (CLIENTS - 1), 1)


@requires_docker
async def test_one_process_runs_the_request_on_redis(redis_url: str) -> None:
    import redis.asyncio as aioredis

    from pyfly.cache.adapters.redis import RedisCacheAdapter

    clients = [aioredis.from_url(redis_url) for _ in range(2)]
    try:
        caches = [RedisCacheAdapter(client, namespace="idempotency-burst") for client in clients]
        assert await _statuses_of_a_burst(caches) == ([201] + [409] * (CLIENTS - 1), 1)
        await caches[0].clear()
    finally:
        for client in clients:
            await client.aclose()
