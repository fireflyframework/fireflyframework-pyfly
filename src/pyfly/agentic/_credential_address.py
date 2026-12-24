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
* The headers that the environment adds to a client are credentials too, whatever their names.
* A setting that becomes part of an address, such as a region, is a plain name and nothing else.

A new client needs an entry in ``_CLIENTS``. The sweep in ``tests/agentic/unit/test_credential_destinations.py``
fails until the module that builds it is classified and covered.
"""

from __future__ import annotations

import logging
import os
import re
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

    if _adds_headers(entry.headers):
        raise CredentialAddressError(
            f"{name}: the headers of {entry.headers} belong to the address and the credential of the environment, "
            f"and would travel with the caller's own credential or to its {parameter}. Remove the variable, or "
            "leave both to the environment. A model takes headers of its own in settings={'extra_headers': ...}."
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


def require_plain_parts(name: str, **parts: str | None) -> None:
    """Refuse a setting that an SDK pastes into an address and that could turn it into another one.

    A region is part of a host name, and a project, a deployment or an API version part of a path or a query: an SDK
    does not check them, so punctuation in one of them could end that part early and name another address.

    Raises:
        CredentialAddressError: a part holds more than its own kind of name.
    """
    for part, value in parts.items():
        if value and not _PLAIN[part].fullmatch(value):
            raise CredentialAddressError(
                f"{name}: {part} {value!r} is not a plain name. It becomes part of the address that receives the "
                f"credential, so only {_ALLOWED[part]} are accepted."
            )


_NAME = r"[A-Za-z0-9_](?:[A-Za-z0-9._:@-]*[A-Za-z0-9_])?"
_PLAIN: Mapping[str, re.Pattern[str]] = {
    "region": re.compile(r"[a-z0-9](?:[a-z0-9-]*[a-z0-9])?"),
    "project": re.compile(r"[a-z0-9](?:[a-z0-9.:-]*[a-z0-9])?"),
    "api_version": re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9._-]*[A-Za-z0-9])?"),
    "model": re.compile(rf"{_NAME}(?:/{_NAME})*"),
}
_ALLOWED: Mapping[str, str] = {
    "region": "lowercase letters, digits and hyphens",
    "project": "lowercase letters, digits, hyphens, dots and colons",
    "api_version": "letters, digits, hyphens, dots and underscores",
    "model": "names of letters, digits and . _ : @ - separated by single slashes",
}


def openai_key_in_the_environment() -> bool:
    """Whether the OpenAI SDK finds a key by itself.

    It then has to, when a caller's address only repeats the environment's: the rule admits that address with the
    environment's key, and a placeholder would replace it.
    """
    return any(os.getenv(variable) for variable in _OPENAI.keys)


def _chosen_by_the_environment(address: str, source: _Source | None) -> bool:
    """Whether the caller only repeats the environment's address, as in ``azure_endpoint=os.environ[...]``."""
    variables = source.addresses if source is not None else ()
    chosen = {value.rstrip("/") for variable in variables if (value := os.getenv(variable))}
    return address.rstrip("/") in chosen


def _adds_headers(variable: str) -> bool:
    """Whether the environment adds headers to every request of a client.

    A gateway can read its key from any header, so no list of names tells a credential from the rest.
    """
    raw = os.getenv(variable, "") if variable else ""
    return any(line.partition(":")[0].strip(' {"') and ":" in line for line in raw.split("\n"))
