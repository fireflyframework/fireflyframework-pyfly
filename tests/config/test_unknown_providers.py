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
"""A provider name nobody knows, a typo above all, stops the start: no module answers with a stand-in that pretends
to work."""

from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Any

import pytest

from pyfly.actuator.wiring import _health_show
from pyfly.config.auto import AutoConfiguration
from pyfly.config.properties.logging import LoggingProperties
from pyfly.config.properties.server import ServerProperties
from pyfly.container.container import Container
from pyfly.context import ApplicationContext
from pyfly.core import Config, PyFlyApplication, pyfly_application
from pyfly.ecm.adapters.local_filesystem import LocalFilesystemStorageAdapter
from pyfly.ecm.adapters.noop_esignature import NoOpESignatureAdapter
from pyfly.ecm.auto_configuration import EcmAutoConfiguration
from pyfly.ecm.ports import DocumentStoragePort, ESignatureAdapter
from pyfly.eda.auto_configuration import EdaAutoConfiguration
from pyfly.idp.adapters.internal_db import InternalDbIdpAdapter
from pyfly.idp.auto_configuration import IdpAutoConfiguration
from pyfly.idp.port import IdpAdapter
from pyfly.logging.names import warn_of_unknown_names
from pyfly.messaging.auto_configuration import MessagingAutoConfiguration
from pyfly.notifications import DummyPushProvider, DummySmsProvider, PushProvider, SmsProvider
from pyfly.notifications.auto_configuration import NotificationsAutoConfiguration
from pyfly.rule_engine.auto_configuration import RuleEngineAutoConfiguration
from pyfly.rule_engine.evaluator import RuleEvaluator
from pyfly.scheduling.auto_configuration import SchedulingAutoConfiguration
from pyfly.scheduling.lock import DistributedLock, InProcessDistributedLock
from pyfly.security.auto_configuration import OAuth2AuthorizationServerAutoConfiguration
from pyfly.security.oauth2.client import InMemoryClientRegistrationRepository
from pyfly.transactional.auto_configuration import (
    ExecutionPersistenceProvider,
    InMemoryPersistenceProvider,
    TransactionalEngineAutoConfiguration,
)
from pyfly.web.adapters.starlette import create_app
from pyfly.webhooks.auto_configuration import WebhooksAutoConfiguration
from pyfly.webhooks.event_listener import InMemoryWebhookEventStore, WebhookEventStore


def _config(key: str, value: Any, **also: str) -> Config:
    tree: dict[str, Any] = {}
    for path, setting in {key: value, **also}.items():
        if setting is None:
            continue
        *parents, leaf = path.split(".")
        node = tree
        for parent in parents:
            node = node.setdefault(parent, {})
        node[leaf] = setting
    return Config(tree)


TOKEN_STORE = "pyfly.security.oauth2.token-store.provider"

SELECTIONS = {
    TOKEN_STORE: (
        lambda config: OAuth2AuthorizationServerAutoConfiguration()._build_token_store(config, Container(), 60)
    ),
    "pyfly.ecm.storage.provider": lambda config: EcmAutoConfiguration().document_storage(config),
    "pyfly.ecm.esignature.provider": lambda config: EcmAutoConfiguration().esignature_adapter(config),
    "pyfly.notifications.sms.provider": lambda config: NotificationsAutoConfiguration().sms_provider(config),
    "pyfly.notifications.push.provider": lambda config: NotificationsAutoConfiguration().push_provider(config),
    "pyfly.idp.provider": lambda config: IdpAutoConfiguration().idp_adapter(config),
    "pyfly.eda.provider": lambda config: EdaAutoConfiguration().event_publisher(config),
    "pyfly.messaging.provider": lambda config: MessagingAutoConfiguration().message_broker(config),
    "pyfly.transactional.persistence.provider": (
        lambda config: TransactionalEngineAutoConfiguration().orchestration_persistence(config)
    ),
    "pyfly.webhooks.idempotency.provider": lambda config: WebhooksAutoConfiguration().webhook_event_store(config),
    "pyfly.scheduling.lock.provider": (
        lambda config: SchedulingAutoConfiguration().distributed_lock(config, Container())
    ),
}


REFUSED = {
    "pyfly.ecm.storage.provider": {"pyfly.ecm.enabled": "true"},
    "pyfly.ecm.esignature.provider": {"pyfly.ecm.enabled": "true"},
    "pyfly.notifications.sms.provider": {"pyfly.notifications.enabled": "true"},
    "pyfly.notifications.push.provider": {"pyfly.notifications.enabled": "true"},
    "pyfly.notifications.template.engine": {"pyfly.notifications.enabled": "true"},
    "pyfly.notifications.preference.store": {"pyfly.notifications.enabled": "true"},
    "pyfly.idp.provider": {"pyfly.idp.enabled": "true"},
    "pyfly.eda.provider": {},
    "pyfly.eda.serialization-format": {"pyfly.eda.provider": "kafka"},
    "pyfly.messaging.provider": {},
    "pyfly.transactional.persistence.provider": {"pyfly.transactional.enabled": "true"},
    "pyfly.webhooks.idempotency.provider": {"pyfly.webhooks.enabled": "true"},
    "pyfly.scheduling.lock.provider": {},
    "pyfly.scheduling.executor.type": {},
    "pyfly.config-server.backend.type": {"pyfly.config-server.enabled": "true"},
    "pyfly.rule-engine.mode": {"pyfly.rule-engine.enabled": "true"},
    "pyfly.session.store": {"pyfly.session.enabled": "true"},
    "pyfly.session.concurrency.strategy": {
        "pyfly.session.enabled": "true",
        "pyfly.session.concurrency.enabled": "true",
    },
    "pyfly.cache.provider": {"pyfly.cache.enabled": "true"},
    "pyfly.observability.tracing.exporter": {"pyfly.observability.tracing.register-global": "false"},
    TOKEN_STORE: {
        "pyfly.security.enabled": "true",
        "pyfly.security.oauth2.authorization-server.enabled": "true",
        "pyfly.security.oauth2.authorization-server.secret": "s" * 40,
    },
    "pyfly.web.json.property-naming-strategy": {},
    "pyfly.management.endpoint.health.show-details": {"pyfly.actuator.enabled": "true"},
}


@pytest.mark.parametrize("key", REFUSED)
async def test_a_name_nobody_knows_stops_the_start_of_the_application(key: str) -> None:
    context = ApplicationContext(_config(key, "mistyped", **REFUSED[key]))
    clients = InMemoryClientRegistrationRepository()  # an authorization server needs the application's
    context.container.register_instance(InMemoryClientRegistrationRepository, clients)
    try:
        with pytest.raises(Exception, match=re.escape(key)):
            await context.start()
            create_app(context=context)
    finally:
        await context.stop()


@pytest.mark.parametrize(
    ("key", "name", "chosen"),
    [
        ("pyfly.rule-engine.mode", "FIRST_MATCH", "first-match"),
        ("pyfly.management.endpoint.health.show-details", False, "never"),
        ("pyfly.management.endpoint.health.show-details", "Never", "never"),
    ],
)
def test_the_case_of_a_name_and_what_yaml_makes_of_it_do_not_matter(key: str, name: Any, chosen: str) -> None:
    config = _config(key, name)
    if key == "pyfly.rule-engine.mode":
        mode = RuleEngineAutoConfiguration().rule_set_evaluator(RuleEvaluator(), config)._mode  # noqa: SLF001
        assert mode.value.replace("_", "-").lower() == chosen
    else:
        assert _health_show(config, "show-details") is False


def test_an_unknown_redaction_mask_is_refused_before_anything_is_logged(tmp_path: Path) -> None:
    @pyfly_application(name="masked", scan_packages=[])
    class App: ...

    settings = tmp_path / "pyfly.yaml"
    settings.write_text("pyfly:\n  banner: {mode: 'OFF'}\n  logging: {redaction: {mask: hashed}}\n")
    with pytest.raises(ValueError, match="pyfly.logging.redaction.mask"):
        PyFlyApplication(App, config_path=settings)


def test_an_unknown_http_version_is_refused() -> None:
    pytest.importorskip("granian")
    from pyfly.server.adapters.granian.adapter import GranianServerAdapter

    server = GranianServerAdapter()
    with pytest.raises(ValueError, match="pyfly.server.http"):
        server.serve("app:app", ServerProperties(http="3"))


def test_a_logging_name_nobody_knows_is_told_and_the_application_goes_on(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    props = LoggingProperties(format="text", level={"root": "VERBOSE", "app": "DEBUG"})
    with caplog.at_level(logging.WARNING):
        warn_of_unknown_names(props)
    assert "pyfly.logging.format 'text'" in caplog.text and "pyfly.logging.level.root 'VERBOSE'" in caplog.text
    assert "DEBUG" not in caplog.text


@pytest.mark.parametrize(
    ("key", "name"),
    [
        ("pyfly.ecm.storage.provider", "local"),
        ("pyfly.ecm.esignature.provider", "NoOp"),
        ("pyfly.notifications.sms.provider", "dummy"),
        ("pyfly.notifications.push.provider", "dummy"),
        ("pyfly.idp.provider", "internal-db"),
        ("pyfly.eda.provider", "memory"),
        ("pyfly.messaging.provider", "in-memory"),
        ("pyfly.transactional.persistence.provider", "memory"),
        ("pyfly.webhooks.idempotency.provider", "in-memory"),
        ("pyfly.webhooks.idempotency.provider", "memory"),
        ("pyfly.scheduling.lock.provider", "none"),
        (TOKEN_STORE, "memory"),
    ],
)
def test_the_stand_in_that_was_asked_for_is_given(key: str, name: str) -> None:
    assert SELECTIONS[key](_config(key, name)) is not None


@pytest.mark.parametrize("key", ["pyfly.notifications.sms.provider", "pyfly.notifications.push.provider"])
def test_a_stand_in_nobody_chose_says_so(key: str, caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.WARNING):
        SELECTIONS[key](_config(key, None))
    assert key in caplog.text
    caplog.clear()
    with caplog.at_level(logging.WARNING):
        SELECTIONS[key](_config(key, "dummy"))
    assert caplog.text == ""


def test_the_token_store_says_when_it_falls_back_to_memory(
    caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The guide documents the fallback without the redis package; that it happened was not told."""
    monkeypatch.setattr(AutoConfiguration, "is_available", staticmethod(lambda module: False))
    with caplog.at_level(logging.WARNING):
        store = SELECTIONS[TOKEN_STORE](_config(TOKEN_STORE, "redis"))
    assert type(store).__name__ == "InMemoryTokenStore"
    assert TOKEN_STORE in caplog.text


@pytest.mark.parametrize(
    ("key", "enabled", "port", "own"),
    [
        ("pyfly.ecm.storage.provider", "pyfly.ecm.enabled", DocumentStoragePort, LocalFilesystemStorageAdapter),
        ("pyfly.ecm.esignature.provider", "pyfly.ecm.enabled", ESignatureAdapter, NoOpESignatureAdapter),
        ("pyfly.notifications.sms.provider", "pyfly.notifications.enabled", SmsProvider, DummySmsProvider),
        ("pyfly.notifications.push.provider", "pyfly.notifications.enabled", PushProvider, DummyPushProvider),
        ("pyfly.idp.provider", "pyfly.idp.enabled", IdpAdapter, InternalDbIdpAdapter),
        (
            "pyfly.transactional.persistence.provider",
            "pyfly.transactional.enabled",
            ExecutionPersistenceProvider,
            InMemoryPersistenceProvider,
        ),
        (
            "pyfly.webhooks.idempotency.provider",
            "pyfly.webhooks.enabled",
            WebhookEventStore,
            InMemoryWebhookEventStore,
        ),
        ("pyfly.scheduling.lock.provider", "pyfly.scheduling.enabled", DistributedLock, InProcessDistributedLock),
    ],
)
async def test_an_adapter_of_the_application_goes_by_a_name_of_its_own(
    key: str, enabled: str, port: type, own: type, tmp_path: Path
) -> None:
    adapter = own(tmp_path) if own is LocalFilesystemStorageAdapter else own()
    context = ApplicationContext(_config(key, "ours", **{enabled: "true"}))
    context.container.register_instance(port, adapter, name="ours")
    await context.start()
    try:
        assert context.get_bean(port) is adapter
    finally:
        await context.stop()
