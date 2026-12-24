"""Mistral embedding provider."""

from __future__ import annotations

import logging
from typing import Any

try:
    from mistralai.client import Mistral  # pyright: ignore[reportMissingImports]
except ImportError:
    try:
        from mistralai import Mistral  # type: ignore[attr-defined,no-redef]
    except ImportError:  # pragma: no cover - optional dep
        Mistral = None  # type: ignore[assignment,misc]

from pyfly.agentic._credential_address import admitted_address
from pyfly.agentic.embeddings.base import BaseEmbedder
from pyfly.agentic.exceptions import EmbeddingProviderError

logger = logging.getLogger(__name__)


class MistralEmbedder(BaseEmbedder):
    """Mistral AI embedding provider.

    Parameters:
        model: Mistral model. Defaults to ``"mistral-embed"``.
        api_key: Mistral API key. Falls back to ``MISTRAL_API_KEY`` env var.
    """

    def __init__(
        self,
        model: str = "mistral-embed",
        dimensions: int | None = None,
        *,
        api_key: str | None = None,
        **kwargs: Any,
    ) -> None:
        super().__init__(model=model, dimensions=dimensions, **kwargs)
        if Mistral is None:
            raise ImportError(
                "The 'mistralai' package is required for MistralEmbedder. Install it with: pip install mistralai"
            )
        address = admitted_address("mistral", "mistral", secret=api_key, base_url=None, name=type(self).__name__)
        self._client = Mistral(api_key=api_key, server_url=address)

    async def _embed_batch(self, texts: list[str], **kwargs: Any) -> list[list[float]]:
        """Embed a single batch of texts via the Mistral API."""
        try:
            response = await self._client.embeddings.create_async(
                model=self._model,
                inputs=texts,
            )
            return [list(item.embedding) for item in response.data if item.embedding is not None]
        except Exception as exc:
            raise EmbeddingProviderError(f"Mistral embedding failed: {exc}") from exc
