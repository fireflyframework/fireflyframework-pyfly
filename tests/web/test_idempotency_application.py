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
"""An idempotency key in an application that signs its callers in with a token and sends commands through the bus."""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from starlette.testclient import TestClient

from pyfly.container import rest_controller, service
from pyfly.context import ApplicationContext
from pyfly.core import Config
from pyfly.cqrs import Command, CommandHandler, DefaultCommandBus, command_handler
from pyfly.kernel.exceptions import ConflictException
from pyfly.security.jwt import JWTService
from pyfly.web import post_mapping, request_mapping
from pyfly.web.adapters.fastapi.app import create_app as create_fastapi_app
from pyfly.web.adapters.starlette import create_app as create_starlette_app
from pyfly.web.adapters.starlette.filters.idempotency_filter import IdempotencyWebFilter

SECRET = "s" * 40


@dataclass(frozen=True)
class Pay(Command[int]):
    amount: int


@command_handler
@service
class PayHandler(CommandHandler[Pay, int]):
    def __init__(self) -> None:
        super().__init__()
        self.payments = 0

    async def do_handle(self, command: Pay) -> int:
        if command.amount > 100:
            raise ConflictException("over the limit", code="OVER_LIMIT")
        self.payments += 1
        return self.payments


@rest_controller
@request_mapping("/payments")
class Payments:
    def __init__(self, commands: DefaultCommandBus) -> None:
        self._commands = commands

    @post_mapping("/small")
    async def small(self) -> dict[str, int]:
        return {"payment": await self._commands.send(Pay(10))}

    @post_mapping("/large")
    async def large(self) -> dict[str, int]:
        return {"payment": await self._commands.send(Pay(1000))}


@pytest.fixture
async def context() -> AsyncIterator[ApplicationContext]:
    context = ApplicationContext(
        Config(
            {
                "pyfly": {
                    "cqrs": {"enabled": "true"},
                    "cache": {"enabled": "true", "provider": "memory"},
                    "security": {"enabled": "true", "jwt": {"secret": SECRET, "filter": {"enabled": "true"}}},
                    "web": {"idempotency": {"enabled": "true", "claim-seconds": 90}},
                }
            }
        )
    )
    context.register_bean(PayHandler)
    context.register_bean(Payments)
    await context.start()
    yield context
    await context.stop()


def _token(context: ApplicationContext, user: str, *, minutes: int = 5) -> str:
    expires = datetime.now(UTC) + timedelta(minutes=minutes)
    return context.get_bean(JWTService).encode({"sub": user, "exp": expires})


CREATE_APPS = pytest.mark.parametrize("create_app", [create_starlette_app, create_fastapi_app])


@CREATE_APPS
async def test_each_person_owns_their_keys(context: ApplicationContext, create_app: Callable[..., Any]) -> None:
    client = TestClient(create_app(context=context))

    def pay(token: str) -> Any:
        return client.post("/payments/small", headers={"Idempotency-Key": "k1", "Authorization": f"Bearer {token}"})

    ana, renewed, ben = _token(context, "ana"), _token(context, "ana", minutes=9), _token(context, "ben")
    first, retried, other = pay(ana), pay(renewed), pay(ben)
    assert (first.json(), retried.json(), other.json()) == ({"payment": 1}, {"payment": 1}, {"payment": 2})
    assert retried.headers["idempotency-replayed"] == "true"


@CREATE_APPS
async def test_a_token_that_is_not_valid_neither_reads_nor_leaves_an_answer(
    context: ApplicationContext, create_app: Callable[..., Any]
) -> None:
    client = TestClient(create_app(context=context))
    headers = {"Idempotency-Key": "k1", "Authorization": f"Bearer {_token(context, 'ana')}"}
    client.post("/payments/small", headers=headers)
    for bad in ({"Authorization": f"Bearer {_token(context, 'ana', minutes=-5)}"}, {"Authorization": "Bearer x"}, {}):
        answer = client.post("/payments/small", headers={"Idempotency-Key": "k1", **bad})
        assert "idempotency-replayed" not in answer.headers
    assert client.post("/payments/small", headers=headers).headers["idempotency-replayed"] == "true"


@CREATE_APPS
async def test_an_error_that_went_through_the_bus_is_answered_as_itself(
    context: ApplicationContext, create_app: Callable[..., Any]
) -> None:
    answer = TestClient(create_app(context=context), raise_server_exceptions=False).post("/payments/large")
    assert (answer.status_code, answer.json()["error"]["code"]) == (409, "OVER_LIMIT")
    assert answer.json()["error"]["message"] == "over the limit"


async def test_the_time_of_a_claim_comes_from_the_configuration(context: ApplicationContext) -> None:
    assert context.get_bean(IdempotencyWebFilter)._claim_ttl == timedelta(seconds=90)  # noqa: SLF001
