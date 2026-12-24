"""Azure OpenAI embedding provider."""

from __future__ import annotations

import logging
import os
from typing import Any

try:
    from openai import AsyncAzureOpenAI, DefaultAsyncHttpxClient
except ImportError:
    AsyncAzureOpenAI = None  # type: ignore[assignment,misc]

from pyfly.agentic._credential_address import admitted_address, require_plain_parts
from pyfly.agentic.embeddings.base import BaseEmbedder
from pyfly.agentic.exceptions import EmbeddingProviderError

logger = logging.getLogger(__name__)


class AzureEmbedder(BaseEmbedder):
    """Azure OpenAI embedding provider.

    Parameters:
        model: Deployment name. Required.
        azure_endpoint: Azure endpoint URL. Omit it to use ``AZURE_OPENAI_ENDPOINT`` with the
            key of the environment.
        api_version: API version. Defaults to ``"2024-02-01"``.
        api_key: Azure API key. Falls back to ``AZURE_OPENAI_API_KEY`` env var, which goes only
            to the endpoint of ``AZURE_OPENAI_ENDPOINT``.
    """

    def __init__(
        self,
        model: str,
        dimensions: int | None = None,
        *,
        azure_endpoint: str | None = None,
        api_version: str = "2024-02-01",
        api_key: str | None = None,
        **kwargs: Any,
    ) -> None:
        super().__init__(model=model, dimensions=dimensions, **kwargs)
        if AsyncAzureOpenAI is None:
            raise ImportError("The 'openai' package is required for AzureEmbedder. Install it with: pip install openai")
        require_plain_parts(type(self).__name__, model=model, api_version=api_version)
        endpoint = admitted_address(
            "openai",
            "azure",
            secret=api_key,
            base_url=azure_endpoint,
            name=type(self).__name__,
            parameter="azure_endpoint",
        )
        endpoint = endpoint or os.getenv("AZURE_OPENAI_ENDPOINT")
        if not endpoint:
            raise ValueError("AzureEmbedder needs azure_endpoint or AZURE_OPENAI_ENDPOINT")
        self._client = AsyncAzureOpenAI(
            azure_endpoint=endpoint,
            api_version=api_version,
            api_key=api_key,
            http_client=DefaultAsyncHttpxClient(follow_redirects=False),
        )

    async def _embed_batch(self, texts: list[str], **kwargs: Any) -> list[list[float]]:
        """Embed a single batch of texts via the Azure OpenAI API."""
        try:
            params: dict[str, Any] = {"input": texts, "model": self._model}
            if self._dimensions is not None:
                params["dimensions"] = self._dimensions
            response = await self._client.embeddings.create(**params)
            sorted_data = sorted(response.data, key=lambda x: x.index)
            return [item.embedding for item in sorted_data]
        except Exception as exc:
            raise EmbeddingProviderError(f"Azure embedding failed: {exc}") from exc
