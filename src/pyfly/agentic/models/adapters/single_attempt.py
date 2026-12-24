# Copyright 2026 Firefly Software Foundation
# SPDX-License-Identifier: Apache-2.0
"""An Anthropic model that sends one HTTP request for each model request.

The SDK's retries can be set to zero, but the Anthropic adapter also sends a request again by itself when the
provider rejects a thinking block from another conversation, an expired container, or a message thread. A caller
that records each attempt needs a limit that holds whatever the adapter decides, so it sits at the HTTP client.
"""

from __future__ import annotations

import copy
import logging
from typing import Any

import httpx2
from pydantic_ai.models import Model

logger = logging.getLogger(__name__)


class _OneRequestTransport(httpx2.AsyncBaseTransport):
    """Lends a borrowed client for one request and refuses the next before it is sent."""

    def __init__(self, client: httpx2.AsyncClient, model_name: str) -> None:
        self._client = client
        self._model_name = model_name
        self._used = False

    async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
        if self._used:
            logger.warning(
                "%s: the provider rejected the request, and a second HTTP request to recover from it was not sent. "
                "Start a new conversation, or remove what the provider rejected from the message history",
                self._model_name,
            )
            raise httpx2.RequestError("Only one HTTP request is allowed for this model request", request=request)
        self._used = True
        return await self._client.send(request, stream=True, auth=None, follow_redirects=False)

    async def aclose(self) -> None:
        """The borrowed client stays open: its owner closes it."""


def single_attempt(model: Model) -> Model:
    """A view of an Anthropic *model* for one request. The model and its clients are not changed."""
    source: Any = model
    sdk = source.client
    borrowed: httpx2.AsyncClient = sdk._client
    view: Any = copy.copy(source)
    provider, client = copy.copy(source._provider), copy.copy(sdk)
    client._client = httpx2.AsyncClient(
        transport=_OneRequestTransport(borrowed, source.model_name),
        auth=borrowed.auth,
        headers=borrowed.headers,
        params=borrowed.params,
        cookies=borrowed.cookies,
        follow_redirects=False,
        trust_env=False,
    )
    # Resources that the SDK has already created keep a reference to the original client.
    client.__dict__.pop("beta", None)
    client.__dict__.pop("messages", None)
    provider._client = client
    view._provider = provider
    recorded: Model = view
    return recorded
