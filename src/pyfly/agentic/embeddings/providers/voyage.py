"""Voyage AI embedding provider."""

from __future__ import annotations

import logging
from typing import Any

try:
    from voyageai import client_async as voyageai  # pyright: ignore[reportMissingImports]
except ImportError:
    voyageai = None  # type: ignore[assignment]

from pyfly.agentic._credential_address import admitted_address
from pyfly.agentic.embeddings.base import BaseEmbedder
from pyfly.agentic.exceptions import EmbeddingProviderError

logger = logging.getLogger(__name__)


class VoyageEmbedder(BaseEmbedder):
    """Voyage AI embedding provider (Anthropic ecosystem).

    Parameters:
        model: Voyage model. Defaults to ``"voyage-3"``.
        api_key: Voyage API key. Falls back to ``VOYAGE_API_KEY`` env var.
    """

    def __init__(
        self,
        model: str = "voyage-3",
        dimensions: int | None = None,
        *,
        api_key: str | None = None,
        **kwargs: Any,
    ) -> None:
        super().__init__(model=model, dimensions=dimensions, **kwargs)
        if voyageai is None:
            raise ImportError(
                "The 'voyageai' package is required for VoyageEmbedder. Install it with: pip install voyageai"
            )
        address = admitted_address("voyage", "voyage", secret=api_key, base_url=None, name=type(self).__name__)
        self._client = voyageai.AsyncClient(api_key=api_key, base_url=address)

    async def _embed_batch(self, texts: list[str], **kwargs: Any) -> list[list[float]]:
        """Embed a single batch of texts via the Voyage AI API."""
        try:
            response = await self._client.embed(
                texts=texts,
                model=self._model,
            )
            return [list(e) for e in response.embeddings]
        except Exception as exc:
            raise EmbeddingProviderError(f"Voyage embedding failed: {exc}") from exc
