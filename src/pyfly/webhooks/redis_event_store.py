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
"""Redis-backed :class:`~pyfly.webhooks.event_listener.WebhookEventStore`.

Hexagonal: the async Redis client is **injected** by the composition root; this
module never imports ``redis`` directly so the dependency is optional.  The
``redis.asyncio`` client is passed as ``Any`` — duck-typed so mypy --strict
remains satisfied without a hard ``redis`` type-stub dependency.
"""

from __future__ import annotations

import uuid
from typing import Any

_RELEASE = "if redis.call('GET', KEYS[1]) == ARGV[1] then return redis.call('DEL', KEYS[1]) end return 0"


class RedisWebhookEventStore:
    """Distributed, durable webhook idempotency store backed by Redis.

    Idempotency keys are stored as simple string keys with an expiry TTL so
    that the store self-prunes without a background job.

    An event is remembered after it was handled. Meanwhile the process that handles it holds a claim
    (``SET NX`` with an expiry of *claim_seconds*), so a duplicate another process receives is refused rather
    than handled at the same time; the claim of a process that died expires. Give *claim_seconds* more than the
    slowest listener takes: a duplicate that arrives after the claim expired is handled beside the first one.
    """

    def __init__(
        self,
        redis_client: Any,
        *,
        key_prefix: str = "webhook:idem:",
        ttl_seconds: int = 86400,
        claim_seconds: int = 300,
    ) -> None:
        if claim_seconds < 1:
            raise ValueError("claim_seconds must be positive")
        self._redis = redis_client
        self._prefix = key_prefix
        self._ttl = ttl_seconds
        self._claim_ttl = claim_seconds
        self._owner = uuid.uuid4().hex

    async def already_processed(self, idempotency_key: str) -> bool:
        """Return ``True`` if *idempotency_key* was previously stored in Redis."""
        result: int = await self._redis.exists(self._prefix + idempotency_key)
        return bool(result)

    async def remember(self, idempotency_key: str) -> None:
        """Store *idempotency_key* in Redis with the configured TTL."""
        await self._redis.set(self._prefix + idempotency_key, "1", ex=self._ttl)

    async def claim(self, idempotency_key: str) -> bool:
        """Take *idempotency_key* for this store's process, for ``claim_seconds`` at most."""
        return bool(await self._redis.set(self._claim_key(idempotency_key), self._owner, nx=True, ex=self._claim_ttl))

    async def release(self, idempotency_key: str) -> None:
        """Give up this process's claim; one another process took since is left alone."""
        await self._redis.eval(_RELEASE, 1, self._claim_key(idempotency_key), self._owner)

    def _claim_key(self, idempotency_key: str) -> str:
        return f"{self._prefix}claim:{idempotency_key}"
