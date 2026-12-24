# Embeddings Guide

Use these capability snippets inside your application’s [native runtime](native-runtime.md).
Installation is through [PyFly Agentic extras](getting-started/installation.md).

Copyright 2026 Firefly Software Foundation. Licensed under the Apache License 2.0.

The Embeddings module provides provider-agnostic text embedding generation with
auto-batching, heuristic token estimation, and a pluggable provider registry. It
supports 8 embedding providers out of the box and pairs with the vector store
backends to build retrieval and similarity-search workflows.

---

## Architecture

The embedding subsystem follows the framework's three-layer extensibility model:

```mermaid
graph TD
    EP[EmbeddingProtocol] --> BE[BaseEmbedder]
    BE --> OAI[OpenAIEmbedder]
    BE --> COH[CohereEmbedder]
    BE --> GOO[GoogleEmbedder]
    BE --> MIS[MistralEmbedder]
    BE --> AZR[AzureEmbedder]
    BE --> BED[BedrockEmbedder]
    BE --> OLL[OllamaEmbedder]
    BE --> VOY[VoyageEmbedder]
    REG[EmbedderRegistry] --> EP
```

- **EmbeddingProtocol** -- Duck-typed `@runtime_checkable` protocol with `embed()` and `embed_one()`.
- **BaseEmbedder** -- Abstract base class providing auto-batching, token estimation, and error wrapping.
- **Concrete Providers** -- Provider-specific implementations that override `_embed_batch()`.
- **EmbedderRegistry** -- Named registry for managing multiple embedder instances.

---

## Quick Start

```python
from pyfly.agentic.embeddings.providers import OpenAIEmbedder

# Create an embedder
embedder = OpenAIEmbedder(model="text-embedding-3-small")

# Embed multiple texts (auto-batched)
result = await embedder.embed(["Hello world", "How are you?"])
print(result.embeddings)      # [[0.012, -0.034, ...], [0.056, ...]]
print(result.dimensions)       # 1536
print(result.usage.total_tokens)  # 8

# Embed a single text (returns raw vector)
vector = await embedder.embed_one("Hello world")
print(len(vector))  # 1536
```

### Result types

`embed()` returns an `EmbeddingResult`; `embed_one()` returns a raw `list[float]`.
Both types are exported from `pyfly.agentic.embeddings`:

| Type | Fields |
|------|--------|
| `EmbeddingResult` | `embeddings: list[list[float]]`, `model: str`, `usage: EmbeddingUsage \| None`, `dimensions: int` |
| `EmbeddingUsage` | `total_tokens: int` |

> **Note on token counts.** `usage.total_tokens` is a *heuristic estimate* computed by
> `BaseEmbedder` (~4 characters per token), not a provider-reported figure. Treat it as a
> rough guide, not exact billing data.

### Error handling

Provider calls raise `EmbeddingProviderError` on API failure. `BaseEmbedder.embed()`
re-raises any `EmbeddingError` subclass unchanged and wraps other exceptions in
`EmbeddingError`. Both live in `pyfly.agentic.exceptions`
(`EmbeddingProviderError` is a subclass of `EmbeddingError`).

```python
from pyfly.agentic.exceptions import EmbeddingError, EmbeddingProviderError

try:
    result = await embedder.embed(["Hello world"])
except EmbeddingProviderError as exc:
    raise RuntimeError("The embedding provider rejected the request") from exc
except EmbeddingError as exc:
    raise RuntimeError("Embedding failed before completion") from exc
```

---

## Providers

### Which key, and which address

A key travels only to an address that its own source chose, the caller or the environment.
It is [the rule of the models](models.md#which-credential-and-which-endpoint), and a call that
breaks it raises `CredentialAddressError` before a client exists (a model raises
`ModelBuildError` with the same message):

- **`api_key` alone** goes to the provider. `OPENAI_BASE_URL`, `CO_API_URL`, and
  `GOOGLE_CLOUD_UNIVERSE_DOMAIN` are not used with it, and a warning names the one that was set.
  Azure has no address of its own, so an `api_key` needs `azure_endpoint`.
- **An address alone** (`base_url`, `azure_endpoint`) does not receive the key of the environment.
  Pass its `api_key` too. An address that only repeats the variable, such as
  `azure_endpoint=os.environ["AZURE_OPENAI_ENDPOINT"]`, still uses the key of the environment.
- **Neither**: the environment provides both.
- **An empty `api_key`** is refused. Leave it out to use the environment.
- **Headers of `OPENAI_CUSTOM_HEADERS`** go only with the key and the address of the environment.
- **`region`, `api_version`, and an Azure or Google `model`** are plain names. A value that would
  change the address is refused.

> **Upgrading.** Earlier releases sent an explicit key to the address of the environment, and the
> key of the environment to an explicit address. An explicit `api_key` with a gateway in
> `OPENAI_BASE_URL` does not fail: those calls leave the gateway and go to OpenAI, with only a
> warning in the log, until you set `base_url`. If an embedder now fails to build, pass
> `api_key` and `base_url` (or `azure_endpoint`) together. The Cohere, Google, Mistral, and Voyage
> embedders take no address: to keep one from the environment, leave `api_key` out and set the
> variable of the key too. An empty `api_key` and an explicit
> `api_key` or address beside `OPENAI_CUSTOM_HEADERS` also fail. The OpenAI and Azure embedders no
> longer follow redirects: give them the final address.

### OpenAI

```python
from pyfly.agentic.embeddings.providers import OpenAIEmbedder

embedder = OpenAIEmbedder(
    model="text-embedding-3-small",  # or "text-embedding-3-large"
    dimensions=512,                   # optional dimension reduction
    # Reads OPENAI_API_KEY from the environment.
)
```

Install: `python -m pip install -e ".[agentic,agentic-openai-embeddings]"`

### Azure OpenAI

```python
import os
from pyfly.agentic.embeddings.providers import AzureEmbedder

embedder = AzureEmbedder(
    model=os.environ["AZURE_OPENAI_EMBEDDING_DEPLOYMENT"],
    azure_endpoint=os.environ["AZURE_OPENAI_ENDPOINT"],
    api_version=os.environ.get("OPENAI_API_VERSION", "2024-02-01"),
    # Reads AZURE_OPENAI_API_KEY from the environment.
    dimensions=512,                   # optional
)
```

Install: `python -m pip install -e ".[agentic,agentic-azure-embeddings]"`

### Cohere

```python
from pyfly.agentic.embeddings.providers import CohereEmbedder

embedder = CohereEmbedder(
    model="embed-english-v3.0",
    # Reads CO_API_KEY from the environment.
    input_type="search_document",     # or "search_query"
)
```

Install: `python -m pip install -e ".[agentic,agentic-cohere-embeddings]"`

### Google Generative AI

```python
from pyfly.agentic.embeddings.providers import GoogleEmbedder

embedder = GoogleEmbedder(
    model="models/text-embedding-004",
    # Reads GOOGLE_API_KEY from the environment.
)
```

Install: `python -m pip install -e ".[agentic,agentic-google-embeddings]"`

### Mistral

```python
from pyfly.agentic.embeddings.providers import MistralEmbedder

embedder = MistralEmbedder(
    model="mistral-embed",
    # Reads MISTRAL_API_KEY from the environment.
)
```

Install: `python -m pip install -e ".[agentic,agentic-mistral-embeddings]"`

### Voyage AI

```python
from pyfly.agentic.embeddings.providers import VoyageEmbedder

embedder = VoyageEmbedder(
    model="voyage-3",
    # Reads VOYAGE_API_KEY from the environment.
)
```

Install: `python -m pip install -e ".[agentic,agentic-voyage-embeddings]"`

### AWS Bedrock

```python
from pyfly.agentic.embeddings.providers import BedrockEmbedder

embedder = BedrockEmbedder(
    model="amazon.titan-embed-text-v2:0",
    region="us-east-1",                 # default; passed to boto3 as region_name
)
```

Install: `python -m pip install -e ".[agentic,agentic-bedrock-embeddings]"`

### Ollama (Local)

```python
from pyfly.agentic.embeddings.providers import OllamaEmbedder

embedder = OllamaEmbedder(
    model="nomic-embed-text",
    base_url="http://localhost:11434",  # default
)
```

Install: `python -m pip install -e ".[agentic,agentic-ollama-embeddings]"`

---

## Similarity Utilities

Built-in functions for comparing embedding vectors:

```python
from pyfly.agentic.embeddings import cosine_similarity, euclidean_distance, dot_product

a = [0.1, 0.2, 0.3]
b = [0.4, 0.5, 0.6]

cosine_similarity(a, b)    # 0.0 to 1.0 (higher = more similar)
euclidean_distance(a, b)   # 0.0+ (lower = more similar)
dot_product(a, b)          # raw dot product
```

---

## Registry

Manage multiple named embedder instances:

```python
from pyfly.agentic.embeddings import EmbedderRegistry
from pyfly.agentic.embeddings.providers import OpenAIEmbedder, CohereEmbedder

registry = EmbedderRegistry()
registry.register("openai", OpenAIEmbedder())
registry.register("cohere", CohereEmbedder())

embedder = registry.get("openai")
result = await embedder.embed(["test"])

print(registry.list_names())  # ["openai", "cohere"]
registry.unregister("cohere")
```

---

## Auto-Batching

`BaseEmbedder` automatically splits large text lists into provider-sized batches
(default: 100, configurable via `AgenticConfig.embedding_batch_size`).
Subclasses only need to implement `_embed_batch()` for a single batch.

```python
# This automatically splits into batches of 100
texts = ["text"] * 500
result = await embedder.embed(texts)
assert len(result.embeddings) == 500
```

Per-instance `batch_size` and `max_retries` can be passed to any embedder constructor
(via `**kwargs`) to override the global config defaults for that instance:

```python
embedder = OpenAIEmbedder(model="text-embedding-3-small", batch_size=256, max_retries=5)
```

---

## Configuration

Global defaults via environment variables (prefix `PYFLY_AGENTIC_`):

| Setting | Env Variable | Default |
|---------|-------------|---------|
| `embedding_batch_size` | `PYFLY_AGENTIC_EMBEDDING_BATCH_SIZE` | `100` |
| `embedding_max_retries` | `PYFLY_AGENTIC_EMBEDDING_MAX_RETRIES` | `3` |

---

Select each provider and `model=` explicitly. The removed
`default_embedding_model` setting is rejected; batch/retry settings remain supported.

## Custom Provider

To create a custom embedding provider, subclass `BaseEmbedder` and implement `_embed_batch()`:

```python
from pyfly.agentic.embeddings.base import BaseEmbedder

class MyEmbedder(BaseEmbedder):
    def __init__(self, model: str = "my-model", **kwargs):
        super().__init__(model=model, **kwargs)

    async def _embed_batch(self, texts: list[str], **kwargs) -> list[list[float]]:
        # Call your embedding API here
        return [[0.0] * 384 for _ in texts]
```

---

## Pipeline Integration

Use embeddings as a node in a DAG pipeline. Build the pipeline with
`PipelineBuilder` and add an `EmbeddingStep`, then run the resulting
`PipelineEngine`:

```python
from pyfly.agentic.pipeline import EmbeddingStep, PipelineBuilder

engine = (
    PipelineBuilder("embed-pipeline")
    .add_node("embed", EmbeddingStep(my_embedder))  # input_key="input" by default
    .build()
)

result = await engine.run(inputs="Hello world")
embed_result = result.outputs["embed"].output  # an EmbeddingResult
print(embed_result.dimensions)
```

`EmbeddingStep(embedder, *, input_key="input")` reads the text(s) to embed from
`inputs[input_key]` (a single string is wrapped into a list) and returns an
`EmbeddingResult`.

See also: [Vector Stores Guide](vectorstores.md) for retrieval workflows with `RetrievalStep`.
