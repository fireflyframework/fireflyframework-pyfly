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
"""What a pause of a store or a broker does to the probes: the process leaves the balancer, and is not restarted."""

from __future__ import annotations

from typing import Any

import pytest

from pyfly.actuator.health import HealthAggregator
from pyfly.cache.health import CacheHealthIndicator
from pyfly.eda.auto_configuration import EdaHealthAutoConfiguration
from pyfly.eda.health import EventPublisherHealthIndicator
from pyfly.transactional.health import OrchestrationHealthIndicator


class Unreachable:
    """A store or a broker that does not answer."""

    async def put(self, key: str, value: Any) -> None:
        raise ConnectionError("no answer")

    async def is_healthy(self) -> bool:
        return False

    async def ping(self) -> None:
        raise ConnectionError("no answer")


@pytest.mark.parametrize(
    "indicator",
    [
        EventPublisherHealthIndicator(Unreachable()),  # type: ignore[arg-type]
        CacheHealthIndicator(Unreachable()),
        OrchestrationHealthIndicator(Unreachable()),  # type: ignore[arg-type]
    ],
    ids=["events", "cache", "orchestration"],
)
async def test_an_unreachable_dependency_fails_readiness_and_not_liveness(indicator: Any) -> None:
    probes = HealthAggregator()
    probes.add_indicator("dependency", indicator)
    assert (await probes.check_readiness()).status == "DOWN"
    assert (await probes.check_liveness()).status == "UP"


@pytest.mark.parametrize(("delivering", "expected"), [(False, "DOWN"), (True, "UP"), (None, "UP")])
async def test_a_bus_that_stopped_delivering_for_good_fails_liveness(delivering: bool | None, expected: str) -> None:
    """Only a restart starts a relay whose task ended; a bus that does not say whether it delivers is left alone."""

    class Bus(Unreachable):
        pass

    if delivering is not None:
        Bus.delivering = delivering  # type: ignore[attr-defined]
    probes = HealthAggregator()
    configuration = EdaHealthAutoConfiguration()
    probes.add_indicator("eda_health", configuration.eda_health_indicator(Bus()))  # type: ignore[arg-type]
    probes.add_indicator("eda_delivery", configuration.eda_delivery_indicator(Bus()))  # type: ignore[arg-type]
    assert (await probes.check_liveness()).status == expected


async def test_the_outbox_bus_says_when_its_relay_ended() -> None:
    import asyncio

    from pyfly.eda.adapters.database import BusState, DatabaseEventBus

    bus = DatabaseEventBus(datasource="no-such-datasource", group="workers")
    assert bus.delivering  # not started yet: nothing has ended

    async def ended() -> None:
        return None

    task = asyncio.create_task(ended())
    await task
    bus._state = BusState.RUNNING
    bus._relay._task = task
    assert not bus.delivering
