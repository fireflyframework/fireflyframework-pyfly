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
"""A webhook as it arrives: over HTTP, with the header names as the server gives them."""

from __future__ import annotations

import hashlib
import hmac
import logging
from typing import Any

import pytest
from starlette.requests import Request
from starlette.testclient import TestClient

from pyfly.container import rest_controller, service
from pyfly.context import ApplicationContext
from pyfly.core import Config
from pyfly.observability.metrics import MetricsRegistry
from pyfly.web import Body, post_mapping, request_mapping
from pyfly.web.adapters.starlette import create_app
from pyfly.webhooks import (
    AbstractWebhookEventListener,
    HmacSignatureValidator,
    NoOpSignatureValidator,
    WebhookEvent,
    WebhookProcessor,
)

SECRET = "shared"


@service
class Received(AbstractWebhookEventListener):
    source = "gateway"

    def __init__(self) -> None:
        self.events: list[WebhookEvent] = []

    async def handle(self, event: WebhookEvent) -> None:
        self.events.append(event)


@rest_controller
@request_mapping("/hooks")
class Hooks:
    def __init__(self, processor: WebhookProcessor, received: Received) -> None:
        self._processor = processor
        self.received = received
        processor.register(received)

    @post_mapping("/gateway")
    async def gateway(self, body: Body[bytes], request: Request) -> dict[str, bool]:
        event = await self._processor.process(source="gateway", raw_body=body, headers=request.headers)
        return {"duplicate": event.duplicate}


@pytest.fixture
async def context() -> Any:
    context = ApplicationContext(
        Config({"pyfly": {"webhooks": {"enabled": "true"}, "observability": {"metrics": {"enabled": "true"}}}})
    )
    context.register_bean(Received)
    context.register_bean(Hooks)
    await context.start()
    yield context
    await context.stop()


def _post(context: ApplicationContext, content: bytes, **headers: str) -> Any:
    signature = "sha256=" + hmac.new(SECRET.encode(), content, hashlib.sha256).hexdigest()
    sent = {"X-Signature": signature, **{name.replace("_", "-"): value for name, value in headers.items()}}
    client = TestClient(create_app(context=context))
    return client.post("/hooks/gateway", content=content, headers=sent)


async def test_events_with_equal_bodies_are_told_apart_by_the_header_the_guide_names(
    context: ApplicationContext,
) -> None:
    processor = context.get_bean(WebhookProcessor)
    processor.register_validator("gateway", NoOpSignatureValidator())
    processor.register_event_id("gateway", lambda event: event.headers.get("X-Event-Id"))
    answers = [_post(context, b'{"type":"ping"}', X_Event_Id=number).json() for number in ("1", "2", "2")]
    assert [answer["duplicate"] for answer in answers] == [False, False, True]
    assert len(context.get_bean(Received).events) == 2


async def test_a_listener_finds_a_header_whatever_its_case(context: ApplicationContext) -> None:
    context.get_bean(WebhookProcessor).register_validator("gateway", HmacSignatureValidator(SECRET))
    _post(context, b"{}", X_Trace="t-1")
    (event,) = context.get_bean(Received).events
    assert event.headers["X-Trace"] == event.headers["x-trace"] == event.headers.get("X-TRACE") == "t-1"
    assert "X-Trace" in event.headers and event.headers.get("X-Other") is None
    assert dict(event.headers)["x-trace"] == "t-1"  # as the server named it


async def test_an_ignored_event_does_not_look_like_a_handled_one(
    context: ApplicationContext, caplog: pytest.LogCaptureFixture
) -> None:
    """A source that sends equal bodies for different events loses the second one until it names an identifier."""
    context.get_bean(WebhookProcessor).register_validator("gateway", HmacSignatureValidator(SECRET))
    ignored = context.get_bean(MetricsRegistry).counter(
        "pyfly_webhooks_duplicates_total", "", labels=["source", "told_by"]
    )
    before = ignored.labels(source="gateway", told_by="body")._value.get()  # noqa: SLF001
    with caplog.at_level(logging.WARNING):
        answers = [_post(context, b'{"type":"ping"}').json() for _ in range(2)]
    assert answers == [{"duplicate": False}, {"duplicate": True}]
    assert ignored.labels(source="gateway", told_by="body")._value.get() == before + 1  # noqa: SLF001
    assert "event_ids" in caplog.text
