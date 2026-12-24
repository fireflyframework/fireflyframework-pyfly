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
"""The probes of a started application whose events live in a database: what takes it out, and what restarts it."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from pyfly.container import service
from pyfly.context import ApplicationContext
from pyfly.core import Config
from pyfly.eda import EventPublisher, event_listener
from pyfly.eda.adapters.database import DatabaseEventBus
from pyfly.eda.types import EventEnvelope
from pyfly.web.adapters.starlette import create_app


@service
class Billing:
    @event_listener(["order.*"])
    async def placed(self, envelope: EventEnvelope) -> None: ...


@pytest.fixture
async def context(tmp_path: Path) -> AsyncIterator[ApplicationContext]:
    url = f"sqlite+aiosqlite:///{tmp_path / 'app.db'}"
    context = ApplicationContext(
        Config(
            {
                "pyfly": {
                    "actuator": {"enabled": "true"},
                    "eda": {
                        "provider": "database",
                        "destinations": "orders",
                        # From the earliest: an event counts even before the relay registered its group.
                        "outbox": {"unmatched-events": "dead-letter", "poll-interval": "50ms", "start": "earliest"},
                    },
                    "data": {"relational": {"enabled": "true", "url": url, "ddl-auto": "create"}},
                }
            }
        )
    )
    context.register_bean(Billing)
    await context.start()
    yield context
    await context.stop()


def _probes(context: ApplicationContext) -> tuple[int, int]:
    """The statuses of readiness and liveness."""
    client = TestClient(create_app(context=context))
    return (client.get("/actuator/health/readiness").status_code, client.get("/actuator/health/liveness").status_code)


async def test_a_healthy_application_passes_both(context: ApplicationContext) -> None:
    assert await asyncio.to_thread(_probes, context) == (200, 200)


async def test_a_database_that_is_away_takes_it_out_and_does_not_restart_it(
    context: ApplicationContext, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def away(self: DatabaseEventBus) -> None:
        raise ConnectionError("the database is away")

    monkeypatch.setattr(DatabaseEventBus, "ping", away)
    assert await asyncio.to_thread(_probes, context) == (503, 200)


async def test_a_relay_that_ended_restarts_it(context: ApplicationContext) -> None:
    bus = context.get_bean(EventPublisher)  # type: ignore[type-abstract]
    assert isinstance(bus, DatabaseEventBus)
    task = bus.relay._task  # noqa: SLF001
    assert task is not None
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)
    assert (await asyncio.to_thread(_probes, context))[1] == 503


async def test_the_configuration_keeps_the_events_nobody_handles(
    context: ApplicationContext, caplog: pytest.LogCaptureFixture
) -> None:
    bus = context.get_bean(EventPublisher)  # type: ignore[type-abstract]
    assert isinstance(bus, DatabaseEventBus)
    with caplog.at_level(logging.WARNING):
        await bus.publish("orders", "order_placed", {"n": 1})
        async with asyncio.timeout(10):
            while not (dead := await bus.outbox.dead_letters()):
                await asyncio.sleep(0.05)
    assert [entry.event.event_type for entry in dead] == ["order_placed"]
    assert "order_placed" in caplog.text
