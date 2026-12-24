# Copyright 2026 Firefly Software Foundation.
# Licensed under the Apache License, Version 2.0.
"""WebhookProcessor — main entry point that listeners delegate to.

**An event is remembered once it was handled**, never before: when a listener fails, :meth:`WebhookProcessor.process`
raises :class:`WebhookListenerError`, the endpoint answers an error, and the provider's next delivery runs the
listeners that failed (the ones that succeeded are remembered one by one). A listener that overrides
:meth:`~pyfly.webhooks.event_listener.AbstractWebhookEventListener.on_error` takes charge of its own failures.

**Duplicates.** Within a process a duplicate waits for the delivery being handled. Across processes a store that can
claim events (:class:`~pyfly.webhooks.event_listener.WebhookClaimStore`, the Redis one) refuses it with
:class:`WebhookInProgressError`, so the provider tries again later. Delivery is at least once: a process that dies
between the listener's work and the store's write has the event handled again.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
from collections.abc import AsyncIterator, Callable, Mapping

from pyfly.webhooks.event_listener import (
    AbstractWebhookEventListener,
    InMemoryWebhookEventStore,
    WebhookClaimStore,
    WebhookEvent,
    WebhookEventStore,
)
from pyfly.webhooks.signature import SignatureValidator

_logger = logging.getLogger(__name__)

EventIdReader = Callable[[WebhookEvent], object]
"""Reads the event's identifier from its content (``None``: it has none)."""


class WebhookListenerError(RuntimeError):
    """A listener could not handle an event: answer the provider with an error, so that it sends the event again."""


class WebhookInProgressError(RuntimeError):
    """Another process is handling the event now: answer with an error, so that the provider asks again later."""


class WebhookProcessor:
    """Validates, dedupes and dispatches inbound webhook events (see the module documentation).

    The duplicate check uses the idempotency header by default. No signature covers a header, so whoever can repeat
    a signed request can change it: *event_ids* names, per source, the function that reads the identifier from the
    signed content instead (``{"shop": lambda event: event.body.get("id")}``), and the header is then ignored."""

    def __init__(
        self,
        listeners: list[AbstractWebhookEventListener] | None = None,
        *,
        signature_validators: dict[str, SignatureValidator] | None = None,
        event_store: WebhookEventStore | None = None,
        max_body_bytes: int = 1024 * 1024,
        event_ids: Mapping[str, EventIdReader] | None = None,
    ) -> None:
        if max_body_bytes < 1:
            raise ValueError("max_body_bytes must be positive")
        self._max_body_bytes = max_body_bytes
        self._listeners: dict[str, list[AbstractWebhookEventListener]] = {}
        for listener in listeners or []:
            self._listeners.setdefault(listener.source, []).append(listener)
        self._validators = signature_validators or {}
        self._store = event_store or InMemoryWebhookEventStore()
        self._event_ids: dict[str, EventIdReader] = dict(event_ids or {})
        self._in_flight: dict[str, tuple[asyncio.Lock, int]] = {}

    def register(self, listener: AbstractWebhookEventListener) -> None:
        self._listeners.setdefault(listener.source, []).append(listener)

    def register_validator(self, source: str, validator: SignatureValidator) -> None:
        self._validators[source] = validator

    def register_event_id(self, source: str, reader: EventIdReader) -> None:
        """Read the identifier of *source*'s events from their signed content, not from the idempotency header."""
        self._event_ids[source] = reader

    async def process(
        self,
        *,
        source: str,
        raw_body: bytes,
        headers: dict[str, str],
        signature_header: str = "X-Signature",
        idempotency_header: str = "X-Idempotency-Key",
    ) -> WebhookEvent:
        """Verify, dedupe and dispatch one delivery.

        Raises ``ValueError`` for a request that is not acceptable, :class:`WebhookListenerError` when a listener
        failed and :class:`WebhookInProgressError` when another process is handling the event: answer the last two
        with a server error (5xx), so that the provider sends the event again."""
        if len(raw_body) > self._max_body_bytes:
            raise ValueError("Webhook body exceeds configured limit")
        normalized: dict[str, str] = {}
        for name, value in headers.items():
            name = name.lower()
            if name in normalized:
                raise ValueError("ambiguous webhook header")
            normalized[name] = value
        validator = self._validators.get(source)
        if validator is None:
            raise ValueError("No signature validator configured for webhook source")
        if not validator.is_valid(body=raw_body, signature=normalized.get(signature_header.lower())):
            msg = f"invalid signature for source '{source}'"
            raise ValueError(msg)

        body: dict[str, object] = {}
        if raw_body:
            try:
                decoded = json.loads(raw_body)
                if not isinstance(decoded, dict):
                    raise ValueError("Webhook JSON must be an object")
                body = decoded
            except Exception:  # noqa: BLE001
                body = {"_raw": raw_body.decode("utf-8", errors="replace")}

        event = WebhookEvent(
            source=source,
            event_type=str(body.get("type", "unknown")),
            headers=dict(headers),
            body=body,
            raw_body=raw_body,
            idempotency_key=normalized.get(idempotency_header.lower()),
        )
        reader = self._event_ids.get(source)
        if reader is not None:
            identifier = reader(event)
            event.idempotency_key = None if identifier is None else str(identifier)

        if not event.idempotency_key:
            await self._dispatch(event, None)
            return event
        # Two sources number their events on their own, so the key says whose event it is.
        key = f"{source}:{event.idempotency_key}"
        async with self._alone_in_process(key):
            if await self._store.already_processed(key):
                _logger.info("duplicate webhook ignored: %s", key)
                return event
            async with self._claimed(key) as shared:
                if shared and await self._store.already_processed(key):
                    return event  # another process handled it between the check and the claim
                await self._dispatch(event, key)
                await self._store.remember(key)
        return event

    async def _dispatch(self, event: WebhookEvent, key: str | None) -> None:
        """Run the source's listeners, each on its own; raise when one failed and nobody took charge of it."""
        failure: BaseException | None = None
        done: list[str] = []
        for position, listener in enumerate(self._listeners.get(event.source, [])):
            kind = type(listener)
            own_key = f"{key}#{position}:{kind.__module__}.{kind.__qualname__}"
            if key is not None and await self._store.already_processed(own_key):
                continue  # it handled this event in a delivery another listener failed
            try:
                try:
                    await listener.handle(event)
                except Exception as error:  # noqa: BLE001 — the listener's on_error decides what it means
                    _logger.error("webhook listener %s failed: %s", listener.source, error)
                    await listener.on_error(event, error)
            except Exception as error:  # noqa: BLE001 — reported once the other listeners ran
                failure = failure or error
            else:
                done.append(own_key)
        if failure is None:
            return
        if key is not None:
            for own_key in done:
                await self._store.remember(own_key)
        raise WebhookListenerError(f"A listener of webhook source '{event.source}' failed") from failure

    @contextlib.asynccontextmanager
    async def _alone_in_process(self, key: str) -> AsyncIterator[None]:
        """Handle one delivery of *key* at a time in this process: a duplicate waits and then finds it handled."""
        lock, waiting = self._in_flight.get(key, (asyncio.Lock(), 0))
        self._in_flight[key] = (lock, waiting + 1)
        try:
            async with lock:
                yield
        finally:
            lock, waiting = self._in_flight[key]
            if waiting == 1:
                del self._in_flight[key]
            else:
                self._in_flight[key] = (lock, waiting - 1)

    @contextlib.asynccontextmanager
    async def _claimed(self, key: str) -> AsyncIterator[bool]:
        """Hold the store's claim on *key* meanwhile; gives whether the store can claim events at all."""
        store = self._store
        if not isinstance(store, WebhookClaimStore):
            yield False
            return
        if not await store.claim(key):
            raise WebhookInProgressError("Another process is handling this webhook event")
        try:
            yield True
        finally:
            await store.release(key)
