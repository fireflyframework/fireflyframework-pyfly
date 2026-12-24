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
"""What the notification services of a started application are given: the ones the configuration asks for."""

from __future__ import annotations

import logging
from typing import Any

import pytest

from pyfly.container import component, service
from pyfly.context import ApplicationContext
from pyfly.core import Config
from pyfly.notifications import (
    DefaultEmailService,
    DefaultPushService,
    DefaultSmsService,
    DummyEmailProvider,
    EmailMessage,
    EmailStatus,
    PushMessage,
    SmsMessage,
)
from pyfly.notifications.preferences import InMemoryPreferenceService, NotificationPreferenceService
from pyfly.notifications.template import Jinja2TemplateEngine
from pyfly.observability.metrics import MetricsRegistry
from pyfly.observability.ports import MetricsRecorder


async def _started(
    *, own_preferences: bool = False, broken_recorder: bool = False, **notifications: Any
) -> ApplicationContext:
    context = ApplicationContext(
        Config(
            {
                "pyfly": {
                    "notifications": {"enabled": "true", **notifications},
                    "observability": {"metrics": {"enabled": "true"}},
                }
            }
        )
    )
    # Bound to their ports, as the scan of a package does.
    if own_preferences:
        context.container.register(StoredPreferences)
        context.container.bind(NotificationPreferenceService, StoredPreferences)
    if broken_recorder:
        context.container.register(BrokenRecorder)
        context.container.bind(MetricsRecorder, BrokenRecorder)
    await context.start()
    return context


async def test_nobody_who_opted_out_is_written_to() -> None:
    context = await _started(preference={"store": "memory"})
    try:
        preferences = context.get_bean(InMemoryPreferenceService)
        preferences.opt_out("ana@example.test", "email")
        preferences.opt_out("+34600000000", "sms")
        preferences.opt_out("device-1", "push")
        results = [
            await context.get_bean(DefaultEmailService).send(EmailMessage(to=["ana@example.test"], subject="s")),
            await context.get_bean(DefaultSmsService).send(SmsMessage(to="+34600000000", body="b")),
            await context.get_bean(DefaultPushService).send(
                PushMessage(device_tokens=["device-1"], title="t", body="b")
            ),
        ]
    finally:
        await context.stop()
    assert [result.status for result in results] == [EmailStatus.SUPPRESSED] * 3


@service
class StoredPreferences(NotificationPreferenceService):
    """The application's own, which keeps the choices in a table."""

    async def is_opted_in(self, recipient: str, channel: str) -> bool:
        return recipient != "ana@example.test"


async def test_the_preferences_of_the_application_are_asked() -> None:
    context = await _started(own_preferences=True)
    try:
        result = await context.get_bean(DefaultEmailService).send(EmailMessage(to=["ana@example.test"], subject="s"))
    finally:
        await context.stop()
    assert result.status is EmailStatus.SUPPRESSED


async def test_a_template_is_rendered_by_the_engine_the_configuration_names() -> None:
    context = await _started(template={"engine": "jinja2"})
    try:
        context.get_bean(Jinja2TemplateEngine).register("welcome", "<p>Hello, {{ name }}</p>")
        message = EmailMessage(
            to=["ana@example.test"], subject="s", template_id="welcome", template_data={"name": "Ana"}
        )
        await context.get_bean(DefaultEmailService).send(message)
        provider = context.get_bean(DummyEmailProvider)
    finally:
        await context.stop()
    assert provider.sent[-1].body_html == "<p>Hello, Ana</p>"


async def test_a_template_the_engine_does_not_know_is_the_providers(caplog: pytest.LogCaptureFixture) -> None:
    """The configured engine starts empty, and an application may send the ids of its provider's own templates."""
    context = await _started(template={"engine": "jinja2"})
    try:
        with caplog.at_level(logging.WARNING):
            for name in ("Ana", "Ben"):
                message = EmailMessage(
                    to=["ana@example.test"], subject="s", template_id="d-123", template_data={"name": name}
                )
                result = await context.get_bean(DefaultEmailService).send(message)
                assert result.status is EmailStatus.SENT
        sent = context.get_bean(DummyEmailProvider).sent
    finally:
        await context.stop()
    assert [(message.template_id, message.template_data) for message in sent] == [
        ("d-123", {"name": "Ana"}),
        ("d-123", {"name": "Ben"}),
    ]
    (warning,) = [line for line in caplog.messages if "d-123" in line]
    assert "register" in warning and "Ana" not in warning


async def test_a_known_template_that_cannot_be_rendered_is_not_the_providers(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A KeyError while it renders says that a value is missing, not that the template is unknown."""
    context = await _started(template={"engine": "jinja2"})
    try:
        context.get_bean(Jinja2TemplateEngine).register("price", "{{ price_of('tea') }}")
        message = EmailMessage(
            to=["ana@example.test"], subject="s", template_id="price", template_data={"price_of": {}.__getitem__}
        )
        with caplog.at_level(logging.ERROR):
            result = await context.get_bean(DefaultEmailService).send(message)
        sent = context.get_bean(DummyEmailProvider).sent
    finally:
        await context.stop()
    assert (result.status, result.error, sent) == (EmailStatus.FAILED, "EMAIL_PREPARATION_FAILED", [])
    assert message.id in caplog.text and "ana@example.test" not in caplog.text


@component
class BrokenRecorder(MetricsRecorder):
    """A recorder whose counters fail when something is counted, such as one that writes to a disk that is full."""

    def counter(self, name: str, description: str, labels: list[str] | None = None) -> Any:
        return self

    def histogram(self, name: str, description: str, labels: Any = None, buckets: Any = None) -> Any:
        return self

    def labels(self, **values: str) -> Any:
        raise OSError("no space left")


@pytest.mark.parametrize("opted_out", [False, True])
async def test_a_message_that_left_is_reported_even_if_it_cannot_be_counted(opted_out: bool) -> None:
    """send() raised after the message had gone, so an application that tries again sent it twice."""
    context = await _started(broken_recorder=True, preference={"store": "memory"})
    try:
        if opted_out:
            preferences = context.get_bean(InMemoryPreferenceService)
            for recipient, channel in (("ana@example.test", "email"), ("+34600000000", "sms"), ("device-1", "push")):
                preferences.opt_out(recipient, channel)
        results = [
            await context.get_bean(DefaultEmailService).send(EmailMessage(to=["ana@example.test"], subject="s")),
            await context.get_bean(DefaultSmsService).send(SmsMessage(to="+34600000000", body="b")),
            await context.get_bean(DefaultPushService).send(
                PushMessage(device_tokens=["device-1"], title="t", body="b")
            ),
        ]
    finally:
        await context.stop()
    expected = EmailStatus.SUPPRESSED if opted_out else EmailStatus.SENT
    assert [result.status for result in results] == [expected] * 3


async def test_the_sends_are_counted() -> None:
    context = await _started()
    try:
        sent = context.get_bean(MetricsRegistry).counter(
            "pyfly_notifications_sent_total", "", labels=["channel", "provider"]
        )
        counted = sent.labels(channel="sms", provider="dummy")
        before = counted._value.get()  # noqa: SLF001
        await context.get_bean(DefaultSmsService).send(SmsMessage(to="+34600000001", body="b"))
        assert counted._value.get() == before + 1  # noqa: SLF001
    finally:
        await context.stop()


@pytest.mark.parametrize(
    ("setting", "known"),
    [({"preference": {"store": "redis"}}, "memory"), ({"template": {"engine": "jinja"}}, "jinja2")],
)
async def test_a_name_nobody_knows_stops_the_start(setting: dict[str, Any], known: str) -> None:
    """People who opted out were written to, because the store that keeps their choice was mistyped."""
    with pytest.raises(Exception, match=f"choose .*{known}"):
        await _started(**setting)
