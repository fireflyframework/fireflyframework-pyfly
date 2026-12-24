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
"""A singleton that cannot be built stops the start: an application without one of its beans is not running."""

from __future__ import annotations

import logging
from typing import Protocol

import pytest

from pyfly.container import configuration
from pyfly.container.bean import bean
from pyfly.container.exceptions import BeanCreationException, NoSuchBeanError
from pyfly.container.lazy import lazy
from pyfly.container.stereotypes import service
from pyfly.context import ApplicationContext
from pyfly.core import Config


class Gateway(Protocol):
    def pay(self) -> None: ...


@service
class NeedsGateway:
    def __init__(self, gateway: Gateway) -> None:
        self.gateway = gateway


@service
class Independent:
    pass


class Channel:
    def __init__(self, name: str = "unnamed") -> None:
        self.name = name


@configuration
class Channels:
    @bean(name="fast")
    def fast(self) -> Channel:
        return Channel("fast")

    @bean(name="slow")
    def slow(self) -> Channel:
        return Channel("slow")


class Worker:
    pass


async def test_a_bean_with_a_missing_dependency_stops_the_start() -> None:
    context = ApplicationContext(Config({}))
    context.register_bean(NeedsGateway)
    with pytest.raises(NoSuchBeanError, match="Gateway") as failure:
        await context.start()
    assert "NeedsGateway" in str(failure.value)
    assert not context._started  # noqa: SLF001


async def test_the_setting_starts_without_the_bean_and_says_which(caplog: pytest.LogCaptureFixture) -> None:
    context = ApplicationContext(Config({"pyfly": {"context": {"allow-unresolvable-beans": "true"}}}))
    context.register_bean(NeedsGateway)
    context.register_bean(Independent)
    with caplog.at_level(logging.WARNING):
        await context.start()
    try:
        assert context.get_bean(Independent)
        (warning,) = [record for record in caplog.records if record.message == "bean_not_created"]
        assert warning.bean == "NeedsGateway" and "Gateway" in warning.reason  # type: ignore[attr-defined]
    finally:
        await context.stop()


async def test_a_lazy_bean_does_not_stop_the_start() -> None:
    @lazy
    @service
    class Later:
        def __init__(self, gateway: Gateway) -> None:
            self.gateway = gateway

    context = ApplicationContext(Config({}))
    context.register_bean(Later)
    await context.start()
    try:
        with pytest.raises(BeanCreationException):
            context.get_bean(Later)
    finally:
        await context.stop()


async def test_two_beans_of_one_type_are_not_a_failure() -> None:
    """Asking for the type alone is ambiguous; the beans themselves are fine, and are injected by name."""

    context = ApplicationContext(Config({}))
    context.register_bean(Channels)
    context.container.register(Worker, name="day")
    context.container.register(Worker, name="night")
    await context.start()
    try:
        assert context.get_bean_by_name("slow").name == "slow"
    finally:
        await context.stop()
