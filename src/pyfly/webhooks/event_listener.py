# Copyright 2026 Firefly Software Foundation.
# Licensed under the Apache License, Version 2.0.
"""Abstract base class for webhook event consumers + idempotency store."""

from __future__ import annotations

import asyncio
import uuid
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Protocol, runtime_checkable


class WebhookHeaders(dict[str, str]):
    """The headers of a delivery, under the names the server gave them, found whatever the case: HTTP names have none,
    and a server may hand them over in lower case."""

    def __getitem__(self, name: str) -> str:
        return super().__getitem__(self._given(name))

    def __contains__(self, name: object) -> bool:
        return super().__contains__(self._given(name))

    def get(self, name: str, default: Any = None) -> Any:
        return super().get(self._given(name), default)

    def _given(self, name: Any) -> Any:
        if super().__contains__(name) or not isinstance(name, str):
            return name
        return next((given for given in self if given.lower() == name.lower()), name)


@dataclass
class WebhookEvent:
    """One delivery. *duplicate* is true when it was ignored, because its event was handled before."""

    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    source: str = ""
    event_type: str = ""
    headers: dict[str, str] = field(default_factory=dict)
    body: dict[str, Any] = field(default_factory=dict)
    raw_body: bytes = b""
    received_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    idempotency_key: str | None = None
    duplicate: bool = False

    def __post_init__(self) -> None:
        self.headers = WebhookHeaders(self.headers)


@runtime_checkable
class WebhookEventStore(Protocol):
    """Which events were handled. The keys the processor passes are ``<source>:<digest>``, with
    ``#<listener>`` after it for a listener that handled an event another one has not."""

    async def already_processed(self, idempotency_key: str) -> bool: ...
    async def remember(self, idempotency_key: str) -> None: ...


@runtime_checkable
class WebhookClaimStore(Protocol):
    """A :class:`WebhookEventStore` that several processes share may also say which events one of them is handling
    now, so that a duplicate another process receives meanwhile is not handled at the same time."""

    async def claim(self, idempotency_key: str) -> bool:
        """Take the event for this process, for a limited time; ``False`` when another one holds it."""
        ...

    async def release(self, idempotency_key: str) -> None:
        """Give up a claim this process took."""
        ...


class InMemoryWebhookEventStore:
    """Remembers the last *max_events* keys in this process."""

    def __init__(self, max_events: int = 100_000) -> None:
        if max_events < 1:
            raise ValueError(f"max_events must be positive, got {max_events}")
        self._max_events = max_events
        self._seen: dict[str, None] = {}  # in the order they were remembered
        self._lock = asyncio.Lock()

    async def already_processed(self, idempotency_key: str) -> bool:
        async with self._lock:
            return idempotency_key in self._seen

    async def remember(self, idempotency_key: str) -> None:
        async with self._lock:
            self._seen[idempotency_key] = None
            if len(self._seen) > self._max_events:
                del self._seen[next(iter(self._seen))]


class AbstractWebhookEventListener(ABC):
    """Subclass and implement :meth:`handle` to process incoming events."""

    source: str = "default"
    """Free-form source identifier shown in metrics / logs."""

    @abstractmethod
    async def handle(self, event: WebhookEvent) -> None: ...

    async def on_error(self, event: WebhookEvent, error: BaseException) -> bool:
        """Called when :meth:`handle` fails. Return ``True`` when you took charge of the event, by keeping it for
        later or compensating it: the event is then settled for this listener, and a new delivery does not run it
        again. After any other result the provider is asked for a new delivery, so an override that only logs
        loses nothing."""
        return False
