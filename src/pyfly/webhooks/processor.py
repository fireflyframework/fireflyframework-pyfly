# Copyright 2026 Firefly Software Foundation.
# Licensed under the Apache License, Version 2.0.
"""WebhookProcessor — main entry point that listeners delegate to.

**An event is remembered once it was handled**, never before: when a listener fails, :meth:`WebhookProcessor.process`
raises :class:`WebhookListenerError`, the endpoint answers an error, and the provider's next delivery runs the
listeners that failed (the ones that succeeded are remembered one by one). A listener takes charge of its own
failures by returning ``True`` from :meth:`~pyfly.webhooks.event_listener.AbstractWebhookEventListener.on_error`.

**Duplicates.** Within a process a duplicate waits for the delivery being handled. Across processes a store that can
claim events (:class:`~pyfly.webhooks.event_listener.WebhookClaimStore`, the Redis one) refuses it with
:class:`WebhookInProgressError`, so the provider tries again later. Delivery is at least once: a process that dies
between the listener's work and the store's write has the event handled again.
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import json
import logging
from collections.abc import AsyncIterator, Callable, Mapping
from typing import Any

from pyfly.data.transaction.template import shielded
from pyfly.observability.ports import MetricsRecorder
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


def _event_key(source: str, identifier: str | None, raw_body: bytes) -> str:
    """The name of an event in the store. Two sources number their events on their own, so the digest covers the
    source as well; an identifier and a body never give the same name."""
    kind, value = ("body", hashlib.sha256(raw_body).hexdigest()) if identifier is None else ("id", identifier)
    return f"{source}:{hashlib.sha256(json.dumps([source, kind, value]).encode()).hexdigest()}"


class WebhookProcessor:
    """Validates, dedupes and dispatches inbound webhook events (see the module documentation).

    What makes two deliveries one event is the signed content. *event_ids* names, per source, the function that reads
    the event's identifier from it (``{"shop": lambda event: event.body.get("id")}``). Without a function, or when it
    finds no identifier, two deliveries with the same body are one event. No signature covers a header, so whoever can
    repeat a signed request can change it: a header decides only when a function of the application reads it."""

    def __init__(
        self,
        listeners: list[AbstractWebhookEventListener] | None = None,
        *,
        signature_validators: dict[str, SignatureValidator] | None = None,
        event_store: WebhookEventStore | None = None,
        max_body_bytes: int = 1024 * 1024,
        event_ids: Mapping[str, EventIdReader] | None = None,
        metrics: MetricsRecorder | None = None,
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
        self._duplicates: Any = None
        if metrics is not None:
            self._duplicates = metrics.counter(
                "pyfly_webhooks_duplicates_total",
                "Webhook deliveries ignored because their event was handled before",
                labels=["source", "told_by"],
            )

    def register(self, listener: AbstractWebhookEventListener) -> None:
        self._listeners.setdefault(listener.source, []).append(listener)

    def register_validator(self, source: str, validator: SignatureValidator) -> None:
        self._validators[source] = validator

    def register_event_id(self, source: str, reader: EventIdReader) -> None:
        """Read the identifier of *source*'s events with *reader*, instead of comparing their bodies."""
        self._event_ids[source] = reader

    async def process(
        self,
        *,
        source: str,
        raw_body: bytes,
        headers: Mapping[str, str],
        signature_header: str = "X-Signature",
        idempotency_header: str = "X-Idempotency-Key",
    ) -> WebhookEvent:
        """Verify, dedupe and dispatch one delivery, and give its event: ``event.duplicate`` is true when it was
        ignored, because it was handled before. The value of *idempotency_header* is given to the listeners as
        ``event.idempotency_key``, when no function reads the source's identifiers; it is not signed, and does not
        decide what is a duplicate.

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
        identifier: str | None = None
        if reader is not None:
            found = reader(event)
            identifier = None if found is None else str(found).strip() or None
            event.idempotency_key = identifier

        key = _event_key(source, identifier, raw_body)
        async with self._alone_in_process(key):
            if await self._store.already_processed(key):
                return self._ignored(event, key, told_by="body" if identifier is None else "id")
            async with self._claimed(key) as shared:
                if shared and await self._store.already_processed(key):
                    # another process handled it between the check and the claim
                    return self._ignored(event, key, told_by="body" if identifier is None else "id")
                await self._dispatch(event, key)
                await shielded(self._store.remember(key))
        return event

    def _ignored(self, event: WebhookEvent, key: str, *, told_by: str) -> WebhookEvent:
        """Mark, count and log a delivery whose event was handled before."""
        event.duplicate = True
        if self._duplicates is not None:
            self._duplicates.labels(source=event.source, told_by=told_by).inc()
        if told_by == "id":
            _logger.info("duplicate webhook ignored: %s", key)
        else:
            _logger.warning(
                "webhook ignored: source %s sent this body before (%s). If it sends equal bodies for different events, "
                "name what tells them apart with event_ids",
                event.source,
                key,
            )
        return event

    async def _dispatch(self, event: WebhookEvent, key: str) -> None:
        """Run the source's listeners, each on its own; raise when one failed and did not take charge of it."""
        failure: BaseException | None = None
        listeners = self._listeners.get(event.source, [])
        for position, listener in enumerate(listeners):
            kind = type(listener)
            own_key = f"{key}#{position}:{kind.__module__}.{kind.__qualname__}"
            if len(listeners) > 1 and await self._store.already_processed(own_key):
                continue  # it handled this event in a delivery that another listener did not finish
            try:
                await self._handle(listener, event)
            except Exception as error:  # noqa: BLE001 — reported once the other listeners ran
                failure = failure or error
            else:
                if len(listeners) > 1:  # at once: the next listener may fail, or the request may be cancelled in it
                    await shielded(self._store.remember(own_key))
        if failure is not None:
            raise WebhookListenerError(f"A listener of webhook source '{event.source}' failed") from failure

    @staticmethod
    async def _handle(listener: AbstractWebhookEventListener, event: WebhookEvent) -> None:
        """Run one listener; raise when it failed, unless its ``on_error`` returned ``True``."""
        try:
            await listener.handle(event)
        except Exception as error:  # noqa: BLE001 — the listener's on_error decides what it means
            _logger.error("webhook listener %s failed: %s", listener.source, error)
            if await listener.on_error(event, error) is not True:
                raise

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
            await shielded(store.release(key))
