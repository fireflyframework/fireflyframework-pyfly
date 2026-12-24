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
"""The modules that count something get the metrics of the application, whatever order they are configured in."""

from __future__ import annotations

from typing import Any

import pytest

from pyfly.container.scanner import scan_package
from pyfly.container.stereotypes import component
from pyfly.context import ApplicationContext
from pyfly.core import Config
from pyfly.cqrs.config.auto_configuration import CqrsMetricsService
from pyfly.data.relational.auto_configuration import TransactionManagerRegistryLifecycle
from pyfly.observability.metrics import MetricsRegistry
from pyfly.observability.ports import MetricsRecorder
from pyfly.rule_engine import RuleEngineService
from pyfly.webhooks import WebhookProcessor

CONFIG = {
    "cqrs": {"enabled": "true"},
    "rule-engine": {"enabled": "true"},
    "webhooks": {"enabled": "true"},
    "data": {"relational": {"enabled": "true", "url": "sqlite+aiosqlite:///:memory:"}},
}


@component
class OwnRecorder(MetricsRecorder):
    """The application's own, such as one that writes to its log."""

    def __init__(self) -> None:
        self.names: list[str] = []

    def counter(self, name: str, description: str, labels: list[str] | None = None) -> Any:
        self.names.append(name)

    def histogram(self, name: str, description: str, labels: Any = None, buckets: Any = None) -> Any:
        self.names.append(name)


async def _started(*, scan: bool = False) -> ApplicationContext:
    context = ApplicationContext(Config({"pyfly": CONFIG}))
    if scan:
        assert scan_package(__name__, context.container) == 1  # OwnRecorder
    await context.start()
    return context


@pytest.mark.parametrize(
    ("module", "attribute"),
    [
        (CqrsMetricsService, "_registry"),
        (TransactionManagerRegistryLifecycle, "_metrics"),
        (WebhookProcessor, "_duplicates"),
        (RuleEngineService, "_evaluations"),
    ],
)
async def test_a_module_that_counts_gets_the_metrics(module: type, attribute: str) -> None:
    context = await _started()
    try:
        assert getattr(context.get_bean(module), attribute, None) is not None
        assert context.get_bean(MetricsRecorder) is context.get_bean(MetricsRegistry)  # type: ignore[type-abstract]
    finally:
        await context.stop()


async def test_the_recorder_of_the_application_is_the_one_that_counts() -> None:
    context = await _started(scan=True)
    try:
        assert "pyfly_webhooks_duplicates_total" in context.get_bean(OwnRecorder).names
    finally:
        await context.stop()
