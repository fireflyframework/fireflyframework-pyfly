# Copyright 2026 Firefly Software Foundation
# SPDX-License-Identifier: Apache-2.0
"""Where a model credential may travel.

One rule: a credential travels only to an address that its own source chose. There are two sources, the
specification and the environment, and the provider SDKs mix them: they fill whatever the caller leaves out
from the environment. So the factory asks this module before it builds a client. The answer is the address to
state to the SDK, or a refusal that says what the specification is missing.

* The specification's credential goes to its ``base_url``, or to the provider's own address.
* The environment's credential goes to the environment's address, or to the provider's own address. It never
  goes to the ``base_url`` of a specification. OpenRouter is the one documented exception: a
  ``base_url`` of that provider receives ``OPENROUTER_API_KEY``.
"""

from __future__ import annotations

import logging
import os
from collections.abc import Mapping
from dataclasses import dataclass

from pyfly.agentic.models.spec import ModelSpec

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class _Source:
    """What a provider's SDK takes from the environment, and the address its credential belongs to."""

    #: The provider's own address. ``None`` with ``has_own`` when the client states it: a constant or a region.
    own: str | None = None
    has_own: bool = True
    addresses: tuple[str, ...] = ()
    keys: tuple[str, ...] = ()
    #: A specification without a credential may name a ``base_url`` while none of the keys is set.
    keyless: bool = False


_OPENAI = _Source("https://api.openai.com/v1", True, ("OPENAI_BASE_URL",), ("OPENAI_API_KEY", "OPENAI_ADMIN_KEY"), True)
_AZURE = _Source(
    None, False, ("AZURE_OPENAI_ENDPOINT",), ("AZURE_OPENAI_API_KEY", "AZURE_OPENAI_AD_TOKEN"), keyless=True
)
_OPENROUTER = _Source(keyless=True)  # Its key goes to a base_url by contract, so no key is listed.
#: A vendor without an entry of its own, served by an OpenAI class: its client reads the OpenAI variables.
_COMPATIBLE = _Source(None, False, (), _OPENAI.keys, keyless=True)

_OPENAI_SOURCES: Mapping[str, _Source] = {
    "openai": _OPENAI,
    "openai-chat": _OPENAI,
    "openai-responses": _OPENAI,
    "azure": _AZURE,
    "azure-chat": _AZURE,
    "azure-responses": _AZURE,
    "ollama": _Source(None, False, ("OLLAMA_BASE_URL",), ("OLLAMA_API_KEY",), keyless=True),
    "openrouter": _OPENROUTER,
}

#: model class -> the providers whose credential that class may send without a ``base_url``.
_SOURCES: Mapping[str, Mapping[str, _Source]] = {
    "AnthropicModel": {"anthropic": _Source("https://api.anthropic.com", True, ("ANTHROPIC_BASE_URL",))},
    "GoogleModel": {"google": _Source("https://generativelanguage.googleapis.com/", True, ("GOOGLE_GEMINI_BASE_URL",))},
    "MistralModel": {"mistral": _Source("https://api.mistral.ai")},
    "BedrockConverseModel": {
        "bedrock": _Source(
            addresses=("AWS_ENDPOINT_URL", "AWS_ENDPOINT_URL_BEDROCK_RUNTIME"),
            keys=("AWS_BEARER_TOKEN_BEDROCK",),
            keyless=True,  # a role of the machine signs the request, and its secret does not travel
        )
    },
    "OpenRouterModel": {"openrouter": _OPENROUTER},
    "OpenAIChatModel": _OPENAI_SOURCES,
    "OpenAIResponsesModel": _OPENAI_SOURCES,
}

#: Headers that every request of an SDK's client carries when the variable is set.
_AMBIENT_HEADERS: Mapping[str, str] = {
    "AnthropicModel": "ANTHROPIC_CUSTOM_HEADERS",
    "OpenRouterModel": "OPENAI_CUSTOM_HEADERS",
    "OpenAIChatModel": "OPENAI_CUSTOM_HEADERS",
    "OpenAIResponsesModel": "OPENAI_CUSTOM_HEADERS",
}
_CREDENTIAL_HEADERS = frozenset({"authorization", "proxy-authorization", "x-api-key", "api-key", "cookie"})


def admitted_address(spec: ModelSpec, secret: str | None, class_name: str) -> str | None:
    """The address to state to the SDK, or ``None`` to leave it to the source of the credential.

    Raises:
        ModelBuildError: a credential would reach an address that its source did not choose.
    """
    name = f"{spec.provider}:{spec.model}"
    if spec.provider == "google-vertex" and (secret is not None or spec.base_url):
        raise _refusal(
            f"{name}: Vertex AI authenticates with the machine's own identity. It takes no credential from the "
            "specification, and that identity is not sent to a base_url."
        )
    if secret is None and not spec.base_url:
        return None  # The environment chooses both.

    header = _credential_header(class_name)
    if header is not None:
        raise _refusal(
            f"{name}: {_AMBIENT_HEADERS[class_name]} sets the {header} header, which would travel with the "
            "specification's own credential or to its base_url. Remove that header from the variable."
        )
    sources = _SOURCES.get(class_name, {})
    source = sources.get(spec.provider)
    if secret is None:
        source = source or (_COMPATIBLE if sources is _OPENAI_SOURCES else _Source())
        held = next((variable for variable in source.keys if os.getenv(variable)), None)
        if held is None and source.keyless:
            return spec.base_url
        reason = f"{held} would be sent to it" if held else "a key of the environment is never sent to it"
        raise _refusal(
            f"{name} names a base_url and no credential, and {reason}. State the credential for that address on "
            "the specification; for an endpoint without authentication, any text such as 'unused' will do."
        )
    if spec.base_url:
        return spec.base_url
    if source is None or not source.has_own:
        raise _refusal(
            f"{name} carries a credential and no base_url, and {class_name} has no address of its own for this "
            "provider. Set base_url to the endpoint the credential belongs to."
        )
    ignored = [variable for variable in source.addresses if os.getenv(variable)]
    if ignored:
        logger.warning(
            "%s carries an explicit credential, so %s is not used; set base_url on the specification to reach "
            "another endpoint",
            name,
            ", ".join(ignored),
        )
    return source.own


def _credential_header(class_name: str) -> str | None:
    """A credential header that the environment adds to every request of this class, if there is one."""
    lines = os.getenv(_AMBIENT_HEADERS.get(class_name, ""), "").split("\n")
    names = (line.partition(":")[0].strip().lower() for line in lines if ":" in line)
    return next((header for header in names if header in _CREDENTIAL_HEADERS), None)


def _refusal(message: str) -> Exception:
    from pyfly.agentic.models.factory import ModelBuildError  # the factory imports this module

    return ModelBuildError(message)
