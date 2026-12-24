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
"""The patterns of ``@event_listener``, one or several, in a started application."""

from __future__ import annotations

from pyfly.container import service
from pyfly.context import ApplicationContext
from pyfly.core import Config
from pyfly.eda import EventPublisher, event_listener
from pyfly.eda.types import EventEnvelope


@service
class Billing:
    def __init__(self) -> None:
        self.received: list[str] = []

    @event_listener("order.*")
    async def one(self, envelope: EventEnvelope) -> None:
        self.received.append(f"one {envelope.event_type}")

    @event_listener(event_types="invoice.paid")
    async def named(self, envelope: EventEnvelope) -> None:
        self.received.append(f"named {envelope.event_type}")

    @event_listener(["order.*", "refund.*"])
    async def several(self, envelope: EventEnvelope) -> None:
        self.received.append(f"several {envelope.event_type}")


async def test_one_pattern_needs_no_list() -> None:
    context = ApplicationContext(Config({"pyfly": {"eda": {"provider": "memory"}}}))
    context.register_bean(Billing)
    await context.start()
    try:
        bus = context.get_bean(EventPublisher)  # type: ignore[type-abstract]
        for event_type in ("order.placed", "invoice.paid", "refund.made"):
            await bus.publish("d", event_type, {})
        received = context.get_bean(Billing).received
    finally:
        await context.stop()
    assert sorted(received) == ["named invoice.paid", "one order.placed", "several order.placed", "several refund.made"]
