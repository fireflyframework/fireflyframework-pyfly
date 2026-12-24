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
"""HTTP idempotency support — the markers a route handler carries.

:func:`disable_idempotency` and :func:`allow_anonymous_idempotency` set a sentinel attribute on the handler function
that :class:`~pyfly.web.adapters.starlette.filters.idempotency_filter.IdempotencyWebFilter` reads from the endpoint
the router matches. They are framework-agnostic and import no web-server library.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, TypeVar

F = TypeVar("F", bound=Callable[..., Any])

#: Attribute name written onto handler functions by :func:`disable_idempotency`.
DISABLE_IDEMPOTENCY_ATTR: str = "__pyfly_disable_idempotency__"
#: Attribute name written onto handler functions by :func:`allow_anonymous_idempotency`.
ANONYMOUS_IDEMPOTENCY_ATTR: str = "__pyfly_anonymous_idempotency__"


def disable_idempotency(func: F) -> F:
    """Mark a route handler so the idempotency filter never caches its responses.

    Usage::

        @post_mapping("/payment")
        @disable_idempotency
        async def create_payment(self, ...) -> ...:
            ...

    The filter passes the request straight through without consulting the cache and without storing the response.
    It wins over :func:`allow_anonymous_idempotency`.
    """
    setattr(func, DISABLE_IDEMPOTENCY_ATTR, True)
    return func


def allow_anonymous_idempotency(func: F) -> F:
    """Mark a route handler whose responses the idempotency filter may replay to callers nobody authenticated.

    Such callers all look the same to the filter, so whoever sends the same key with the same request receives the
    stored response. Use it where that is acceptable, such as a public sign-up form whose clients send random keys,
    and never on a handler that checks a credential itself.
    """
    setattr(func, ANONYMOUS_IDEMPOTENCY_ATTR, True)
    return func


def copy_idempotency_markers(method: Any, endpoint: Any) -> None:
    """Give *endpoint*, which a web adapter builds around a controller's *method*, the method's markers: the filter
    reads them from the endpoint the router matched."""
    for marker in (DISABLE_IDEMPOTENCY_ATTR, ANONYMOUS_IDEMPOTENCY_ATTR):
        if getattr(method, marker, False):
            setattr(endpoint, marker, True)
