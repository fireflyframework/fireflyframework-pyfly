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
"""An SMS or push message that may have gone out is never reported as failed: a retry would send it twice."""

from __future__ import annotations

from typing import Any

import httpx
import pytest

from pyfly.notifications.models import EmailStatus, PushMessage, SmsMessage
from pyfly.notifications.providers.firebase import FirebasePushProvider
from pyfly.notifications.providers.twilio import TwilioSmsProvider
from pyfly.notifications.services import DefaultPushService, DefaultSmsService

REQUEST = httpx.Request("POST", "https://provider.test")


def _transport(*outcomes: Any) -> httpx.AsyncClient:
    """A client whose requests end, one after the other, as *outcomes* say."""
    pending = list(outcomes)

    def handle(request: httpx.Request) -> httpx.Response:
        outcome = pending.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome  # type: ignore[no-any-return]

    return httpx.AsyncClient(transport=httpx.MockTransport(handle))


async def _sms(*outcomes: Any) -> Any:
    provider = TwilioSmsProvider("AC1", "token", from_number="+15005550006")
    provider._http = _transport(*outcomes)
    return await DefaultSmsService(provider).send(SmsMessage(to="+34600000000", body="hello"))


async def _push(*outcomes: Any) -> Any:
    provider = FirebasePushProvider(project_id="p", access_token="t")
    provider._http = _transport(*outcomes)
    tokens = [f"device-{number}" for number in range(len(outcomes))]
    return await DefaultPushService(provider).send(PushMessage(device_tokens=tokens, title="t", body="b"))


SENT_TWILIO = httpx.Response(201, json={"sid": "SM1"})
SENT_FIREBASE = httpx.Response(200, json={"name": "m1"})


@pytest.mark.parametrize("send", [_sms, _push], ids=["sms", "push"])
@pytest.mark.parametrize(
    ("outcome", "status"),
    [
        (httpx.ReadTimeout("slow", request=REQUEST), EmailStatus.UNKNOWN),
        (httpx.RemoteProtocolError("cut", request=REQUEST), EmailStatus.UNKNOWN),
        (httpx.Response(503), EmailStatus.UNKNOWN),
        (httpx.Response(200, text="not json"), EmailStatus.UNKNOWN),
        (httpx.ConnectError("refused", request=REQUEST), EmailStatus.FAILED),
        (httpx.ConnectTimeout("slow", request=REQUEST), EmailStatus.FAILED),
        (httpx.Response(400), EmailStatus.FAILED),
    ],
    ids=["read-timeout", "cut", "503", "unreadable-answer", "refused", "connect-timeout", "400"],
)
async def test_an_outcome_nobody_knows_is_unknown(send: Any, outcome: Any, status: EmailStatus) -> None:
    assert (await send(outcome)).status is status


async def test_a_push_that_is_uncertain_for_one_device_is_uncertain() -> None:
    result = await _push(SENT_FIREBASE, httpx.ReadTimeout("slow", request=REQUEST), SENT_FIREBASE)
    assert result.status is EmailStatus.UNKNOWN
    assert result.provider_id == "m1;m1"


@pytest.mark.parametrize(("sent", "status"), [("perhaps", "UNKNOWN"), ("no", "FAILED")])
async def test_a_provider_of_the_application_says_when_nothing_was_sent(sent: str, status: str) -> None:
    from pyfly.notifications.ports import NotSentError

    error = NotSentError("no credit") if sent == "no" else RuntimeError("?")

    class Custom:
        name = "custom"

        async def send(self, message: Any) -> Any:
            raise error

    assert (await DefaultSmsService(Custom()).send(SmsMessage(to="+34600000000", body="b"))).status == status


async def test_a_message_with_no_sender_was_not_sent() -> None:
    result = await DefaultSmsService(TwilioSmsProvider("AC1", "token")).send(SmsMessage(to="+34600000000", body="b"))
    assert result.status is EmailStatus.FAILED


async def test_uncertain_outcomes_are_counted() -> None:
    counted: list[tuple[str, dict[str, str]]] = []

    class Recorder:
        def counter(self, name: str, description: str, labels: list[str]) -> Any:
            class Counter:
                def labels(self, **values: str) -> Any:
                    counted.append((name, values))
                    return self

                def inc(self) -> None: ...

            return Counter()

    provider = TwilioSmsProvider("AC1", "token", from_number="+15005550006")
    provider._http = _transport(httpx.ReadTimeout("slow", request=REQUEST))
    await DefaultSmsService(provider, metrics=Recorder()).send(SmsMessage(to="+34600000000", body="b"))
    assert counted == [("pyfly_notifications_unknown_total", {"channel": "sms", "provider": "twilio"})]
