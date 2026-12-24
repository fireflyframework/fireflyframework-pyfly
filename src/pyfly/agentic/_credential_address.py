# Copyright 2026 Firefly Software Foundation
# SPDX-License-Identifier: Apache-2.0
"""Where the credential of a provider may travel.

One rule, without exceptions: a credential travels only to an address that its own source chose. There are two
sources, the caller (a specification or a constructor argument) and the environment, and the provider SDKs mix
them: they fill whatever the caller leaves out from the environment. So every class of this package that builds
a provider's client from a key asks this module first. The answer is the address to state to the SDK, or a
refusal that says what is missing.

* The caller's credential goes to the caller's address, or to the provider's own address.
* The environment's credential goes to the environment's address, or to the provider's own address.

A new client needs an entry in ``_CLIENTS``. The sweep in ``tests/agentic/unit/test_credential_destinations.py``
fails until the module that builds it is classified and covered.
"""

from __future__ import annotations

import json
import logging
import os
from collections.abc import Mapping
from dataclasses import dataclass, field

from pyfly.agentic.exceptions import CredentialAddressError

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class _Source:
    """What a client takes from the environment, and the address its credential belongs to."""

    #: The provider's own address. ``None`` with ``has_own`` when the client states it: a constant or a region.
    own: str | None = None
    has_own: bool = True
    addresses: tuple[str, ...] = ()
    keys: tuple[str, ...] = ()
    #: The caller may name an address without a credential while none of the keys is set.
    keyless: bool = False


@dataclass(frozen=True)
class _Client:
    """One SDK client: the providers whose credential it may send without an address, and its ambient headers."""

    sources: Mapping[str, _Source]
    #: What it reads for a provider that is not in ``sources``.
    other: _Source = field(default_factory=_Source)
    headers: str = ""


_OPENAI = _Source("https://api.openai.com/v1", True, ("OPENAI_BASE_URL",), ("OPENAI_API_KEY", "OPENAI_ADMIN_KEY"), True)
_AZURE = _Source(
    None, False, ("AZURE_OPENAI_ENDPOINT",), ("AZURE_OPENAI_API_KEY", "AZURE_OPENAI_AD_TOKEN"), keyless=True
)

_CLIENTS: Mapping[str, _Client] = {
    "anthropic": _Client(
        {"anthropic": _Source("https://api.anthropic.com", True, ("ANTHROPIC_BASE_URL",))},
        headers="ANTHROPIC_CUSTOM_HEADERS",
    ),
    "openai": _Client(
        {
            "openai": _OPENAI,
            "openai-chat": _OPENAI,
            "openai-responses": _OPENAI,
            "azure": _AZURE,
            "azure-chat": _AZURE,
            "azure-responses": _AZURE,
            "ollama": _Source(None, False, ("OLLAMA_BASE_URL",), ("OLLAMA_API_KEY",), keyless=True),
            "openrouter": _Source(keys=("OPENROUTER_API_KEY",)),
        },
        other=_Source(None, False, (), _OPENAI.keys, keyless=True),
        headers="OPENAI_CUSTOM_HEADERS",
    ),
    "google": _Client(
        {"google": _Source("https://generativelanguage.googleapis.com/", True, ("GOOGLE_GEMINI_BASE_URL",))}
    ),
    "google-embeddings": _Client(
        {"google": _Source("generativelanguage.googleapis.com", True, ("GOOGLE_CLOUD_UNIVERSE_DOMAIN",))}
    ),
    "mistral": _Client({"mistral": _Source("https://api.mistral.ai")}),
    "bedrock": _Client(
        {
            "bedrock": _Source(
                addresses=("AWS_ENDPOINT_URL", "AWS_ENDPOINT_URL_BEDROCK_RUNTIME"),
                keys=("AWS_BEARER_TOKEN_BEDROCK",),
                keyless=True,  # a role of the machine signs the request, and its secret does not travel
            )
        }
    ),
    "cohere": _Client({"cohere": _Source("https://api.cohere.com", True, ("CO_API_URL",))}),
    "voyage": _Client({"voyage": _Source()}),
    "pinecone": _Client(
        {"pinecone": _Source("https://api.pinecone.io", True, ("PINECONE_CONTROLLER_HOST",))},
        headers="PINECONE_ADDITIONAL_HEADERS",
    ),
}

_CREDENTIAL_HEADERS = frozenset({"authorization", "proxy-authorization", "x-api-key", "api-key", "cookie"})


def admitted_address(
    client: str, provider: str, *, secret: str | None, base_url: str | None, name: str, parameter: str = "base_url"
) -> str | None:
    """The address to state to the SDK, or ``None`` to leave it to the source of the credential.

    Parameters:
        client: The SDK client that sends the request, a key of ``_CLIENTS``.
        provider: Whose credential it is. It decides which address is the provider's own.
        secret: The caller's credential; ``None`` when the environment provides it.
        base_url: The caller's address, if any.
        name: What the messages call the caller, such as ``openai:gpt-5`` or ``CohereEmbedder``.
        parameter: How the caller names its address.

    Raises:
        CredentialAddressError: a credential would reach an address that its source did not choose.
    """
    entry = _CLIENTS[client]
    source = entry.sources.get(provider)
    if secret is not None and not secret.strip():
        raise CredentialAddressError(
            f"The credential of {name} is empty. An empty credential never means the environment's own; leave it "
            "out for that."
        )
    if provider == "google-vertex" and (secret is not None or base_url):
        raise CredentialAddressError(
            f"{name}: Vertex AI authenticates with the machine's own identity. It takes no credential from its "
            f"caller, and that identity is not sent to a {parameter}."
        )
    if secret is None and (not base_url or _chosen_by_the_environment(base_url, source)):
        return base_url  # The environment chooses both.

    header = _credential_header(entry.headers)
    if header is not None:
        raise CredentialAddressError(
            f"{name}: {entry.headers} sets the {header} header, which would travel with the caller's own "
            f"credential or to its {parameter}. Remove that header from the variable."
        )
    if secret is None:
        source = source or entry.other
        held = next((variable for variable in source.keys if os.getenv(variable)), None)
        if held is None and source.keyless:
            return base_url
        reason = f"{held} would be sent to it" if held else "a key of the environment is never sent to it"
        raise CredentialAddressError(
            f"{name} names a {parameter} and no credential, and {reason}. State the credential for that address; "
            "for an endpoint without authentication, any text such as 'unused' will do."
        )
    if base_url:
        return base_url
    if source is None or not source.has_own:
        raise CredentialAddressError(
            f"{name} carries a credential and no {parameter}, and its client has no address of its own for this "
            f"provider. Set {parameter} to the endpoint the credential belongs to."
        )
    ignored = [variable for variable in source.addresses if os.getenv(variable)]
    if ignored:
        logger.warning(
            "%s carries an explicit credential, so %s is not used; set %s to reach another endpoint",
            name,
            ", ".join(ignored),
            parameter,
        )
    return source.own


def _chosen_by_the_environment(address: str, source: _Source | None) -> bool:
    """Whether the caller only repeats the environment's address, as in ``azure_endpoint=os.environ[...]``."""
    variables = source.addresses if source is not None else ()
    return any(address.rstrip("/") == (os.getenv(variable) or "").rstrip("/") for variable in variables)


def _credential_header(variable: str) -> str | None:
    """A credential header that the environment adds to every request of a client, if there is one."""
    raw = os.getenv(variable, "") if variable else ""
    names = [line.partition(":")[0] for line in raw.split("\n") if ":" in line]
    try:
        parsed = json.loads(raw) if raw else None  # Pinecone reads an object, the others one header a line
    except ValueError:
        parsed = None
    names.extend(parsed if isinstance(parsed, dict) else ())
    return next((header for name in names if (header := name.strip().lower()) in _CREDENTIAL_HEADERS), None)
