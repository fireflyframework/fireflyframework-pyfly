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
"""An event of the outbox that no handler of the group subscribes to: it is said, counted, and kept by choice."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from pyfly.eda.adapters.database import DatabaseEventBus
from pyfly.eda.types import EventEnvelope


@pytest.fixture
async def engine(tmp_path: Path) -> AsyncIterator[AsyncEngine]:
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'outbox.db'}")
    yield engine
    await engine.dispose()


async def _publish(engine: AsyncEngine, *event_types: str, **options: Any) -> tuple[DatabaseEventBus, list[str]]:
    """A bus that handles ``order.*`` alone, after its relay took *event_types*, and what the handler got."""
    bus = DatabaseEventBus(engine, notify=False, group="billing", **options)
    received: list[str] = []

    async def handle(envelope: EventEnvelope) -> None:
        received.append(envelope.event_type)

    bus.subscribe("order.*", handle)
    await bus.outbox.start()
    await bus.relay.run_once()  # registers the group
    for event_type in event_types:
        await bus.publish("orders", event_type, {})
    await bus.relay.run_once()
    return bus, received


async def test_an_event_nobody_handles_is_counted_and_said_once_per_type(
    engine: AsyncEngine, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.WARNING):
        bus, received = await _publish(engine, "order.placed", "order_placed", "order_placed")

    assert received == ["order.placed"]
    assert bus.relay.counters.unmatched == 2
    warnings = [record for record in caplog.records if record.message == "outbox_event_without_handler"]
    assert [(record.event_type, record.group) for record in warnings] == [("order_placed", "billing")]  # type: ignore[attr-defined]
    assert await bus.outbox.pending("billing") == []
    assert await bus.outbox.dead_letters() == []


async def test_the_health_details_count_them(engine: AsyncEngine) -> None:
    bus, _received = await _publish(engine, "order_placed")
    assert (await bus.health_status()).details["unmatched"] == 1


async def test_an_event_nobody_handles_is_kept_in_the_dead_letters_on_request(engine: AsyncEngine) -> None:
    bus, received = await _publish(engine, "order_placed", "order.placed", unmatched_events="dead-letter")

    assert received == ["order.placed"]
    (dead,) = await bus.outbox.dead_letters()
    assert dead.event.event_type == "order_placed"
    assert "no handler" in (dead.error_message or "")
    assert await bus.outbox.pending("billing") == []
