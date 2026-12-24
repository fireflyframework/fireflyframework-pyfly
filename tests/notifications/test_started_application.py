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

from typing import Any

import pytest

from pyfly.container import service
from pyfly.container.scanner import scan_package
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


async def _started(*, scan: bool = False, **notifications: Any) -> ApplicationContext:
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
    if scan:
        assert scan_package(__name__, context.container) == 1  # StoredPreferences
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
    context = await _started(scan=True)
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
