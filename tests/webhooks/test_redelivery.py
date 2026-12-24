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
"""A provider that sends an event again after a failure gets it handled, and one that sends it twice does not get it
handled twice."""

from __future__ import annotations

import asyncio
import json

import pytest

import pyfly.webhooks as webhooks
from pyfly.webhooks import (
    AbstractWebhookEventListener,
    NoOpSignatureValidator,
    WebhookEvent,
    WebhookProcessor,
)


class Recorder(AbstractWebhookEventListener):
    source = "shop"

    def __init__(self, *, failures: int = 0) -> None:
        self.handled: list[str] = []
        self._failures = failures

    async def handle(self, event: WebhookEvent) -> None:
        if self._failures:
            self._failures -= 1
            raise ConnectionError("database unavailable")
        self.handled.append(str(event.body.get("id")))


class Compensating(Recorder):
    """A listener that takes charge of its own failures."""

    def __init__(self, *, failures: int = 0) -> None:
        super().__init__(failures=failures)
        self.kept: list[WebhookEvent] = []

    async def on_error(self, event: WebhookEvent, error: BaseException) -> None:
        self.kept.append(event)


def _processor(*listeners: AbstractWebhookEventListener) -> WebhookProcessor:
    return WebhookProcessor(
        listeners=list(listeners),
        signature_validators={"shop": NoOpSignatureValidator(), "bank": NoOpSignatureValidator()},
    )


async def _send(processor: WebhookProcessor, *, source: str = "shop", key: str | None = "evt-1") -> WebhookEvent:
    headers = {"X-Idempotency-Key": key} if key is not None else {}
    return await processor.process(source=source, raw_body=json.dumps({"id": "e1"}).encode(), headers=headers)


async def test_a_failed_event_is_handled_when_the_provider_sends_it_again() -> None:
    listener = Recorder(failures=1)
    processor = _processor(listener)
    with pytest.raises(webhooks.WebhookListenerError):
        await _send(processor)
    assert listener.handled == []

    await _send(processor)
    assert listener.handled == ["e1"]
    await _send(processor)
    assert listener.handled == ["e1"]


async def test_the_failure_names_the_source_and_keeps_the_cause() -> None:
    with pytest.raises(webhooks.WebhookListenerError, match="shop") as failure:
        await _send(_processor(Recorder(failures=1)))
    assert isinstance(failure.value.__cause__, ConnectionError)
    assert "database unavailable" not in str(failure.value)


async def test_a_new_delivery_runs_only_the_listeners_that_failed() -> None:
    healthy, failing = Recorder(), Recorder(failures=1)
    processor = _processor(healthy, failing)
    with pytest.raises(webhooks.WebhookListenerError):
        await _send(processor)
    await _send(processor)
    assert (healthy.handled, failing.handled) == (["e1"], ["e1"])


async def test_a_listener_that_takes_charge_of_its_failure_settles_the_event() -> None:
    listener = Compensating(failures=1)
    processor = _processor(listener)
    await _send(processor)
    await _send(processor)
    assert len(listener.kept) == 1
    assert listener.handled == []


async def test_an_error_handler_that_raises_asks_for_a_new_delivery() -> None:
    class Undecided(Compensating):
        async def on_error(self, event: WebhookEvent, error: BaseException) -> None:
            raise error

    listener = Undecided(failures=1)
    processor = _processor(listener)
    with pytest.raises(webhooks.WebhookListenerError):
        await _send(processor)
    await _send(processor)
    assert listener.handled == ["e1"]


async def test_a_cancelled_delivery_is_not_remembered() -> None:
    entered = asyncio.Event()

    class Slow(Recorder):
        async def handle(self, event: WebhookEvent) -> None:
            if not entered.is_set():
                entered.set()
                await asyncio.Event().wait()
            await super().handle(event)

    listener = Slow()
    processor = _processor(listener)
    delivery = asyncio.create_task(_send(processor))
    await entered.wait()
    delivery.cancel()
    with pytest.raises(asyncio.CancelledError):
        await delivery
    await _send(processor)
    assert listener.handled == ["e1"]


async def test_a_duplicate_that_arrives_while_the_first_is_handled_does_not_run_twice() -> None:
    entered, finish = asyncio.Event(), asyncio.Event()

    class Slow(Recorder):
        async def handle(self, event: WebhookEvent) -> None:
            entered.set()
            await finish.wait()
            await super().handle(event)

    listener = Slow()
    processor = _processor(listener)
    first = asyncio.create_task(_send(processor))
    await entered.wait()
    second = asyncio.create_task(_send(processor))
    await asyncio.sleep(0)
    finish.set()
    await asyncio.gather(first, second)
    assert listener.handled == ["e1"]


async def test_the_same_key_from_two_sources_is_two_events() -> None:
    shop, bank = Recorder(), Recorder()
    bank.source = "bank"
    processor = _processor(shop, bank)
    await _send(processor, source="shop", key="1")
    await _send(processor, source="bank", key="1")
    assert (shop.handled, bank.handled) == (["e1"], ["e1"])


async def test_a_key_read_from_the_signed_body_ignores_the_unsigned_header() -> None:
    listener = Recorder()
    processor = WebhookProcessor(
        listeners=[listener],
        signature_validators={"shop": NoOpSignatureValidator()},
        event_ids={"shop": lambda event: event.body.get("id")},
    )
    await _send(processor, key="first")
    await _send(processor, key="second")
    await _send(processor, key=None)
    assert listener.handled == ["e1"]


class SharedStore:
    """A store two processors share, as two processes share Redis."""

    def __init__(self) -> None:
        self.remembered: set[str] = set()
        self.claims: set[str] = set()

    async def already_processed(self, idempotency_key: str) -> bool:
        return idempotency_key in self.remembered

    async def remember(self, idempotency_key: str) -> None:
        self.remembered.add(idempotency_key)

    async def claim(self, idempotency_key: str) -> bool:
        if idempotency_key in self.claims:
            return False
        self.claims.add(idempotency_key)
        return True

    async def release(self, idempotency_key: str) -> None:
        self.claims.discard(idempotency_key)


async def test_a_duplicate_another_process_receives_meanwhile_is_refused_not_settled() -> None:
    entered, finish = asyncio.Event(), asyncio.Event()

    class Slow(Recorder):
        async def handle(self, event: WebhookEvent) -> None:
            entered.set()
            await finish.wait()
            await super().handle(event)

    store, slow, other = SharedStore(), Slow(), Recorder()
    validators = {"shop": NoOpSignatureValidator()}
    first = WebhookProcessor([slow], signature_validators=validators, event_store=store)
    second = WebhookProcessor([other], signature_validators=validators, event_store=store)
    running = asyncio.create_task(_send(first))
    await entered.wait()
    with pytest.raises(webhooks.WebhookInProgressError):
        await _send(second)
    finish.set()
    await running
    await _send(second)
    assert (slow.handled, other.handled) == (["e1"], [])


async def test_a_failed_delivery_gives_up_its_claim() -> None:
    store, listener = SharedStore(), Recorder(failures=1)
    processor = WebhookProcessor([listener], signature_validators={"shop": NoOpSignatureValidator()}, event_store=store)
    with pytest.raises(webhooks.WebhookListenerError):
        await _send(processor)
    assert store.claims == set()
    await _send(processor)
    assert listener.handled == ["e1"]


async def test_an_event_handled_between_the_check_and_the_claim_is_not_handled_again() -> None:
    class LateStore(SharedStore):
        async def claim(self, idempotency_key: str) -> bool:
            self.remembered.add(idempotency_key)  # the other process finished just now
            return await super().claim(idempotency_key)

    listener = Recorder()
    processor = WebhookProcessor(
        [listener], signature_validators={"shop": NoOpSignatureValidator()}, event_store=LateStore()
    )
    await _send(processor)
    assert listener.handled == []
