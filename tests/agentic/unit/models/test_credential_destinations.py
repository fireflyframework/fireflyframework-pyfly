"""A credential travels only to an address that its own source chose.

Every provider is swept with every variable its SDK reads that can name a key, a header or an address, one at a
time and all together, and every request that leaves the SDK is inspected. The network is cut: the transports of
all the HTTP libraries answer in memory, and a socket that opens anyway fails the test.
"""

from __future__ import annotations

import contextlib
import importlib.util
import re
import socket
from collections.abc import Iterator
from functools import cache
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import aiohttp
import httpx
import httpx2
import pytest
from botocore.awsrequest import AWSResponse
from botocore.exceptions import BotoCoreError
from botocore.httpsession import URLLib3Session
from pydantic_ai.messages import ModelRequest, UserPromptPart
from pydantic_ai.models import ModelRequestParameters

from pyfly.agentic.models import Credential, ModelBuildError, ModelClientPolicy, ModelFactory, ModelSpec

GATEWAY = "https://gateway.invalid"
SECRET = "explicit-secret"
AMBIENT = "ambient-secret"

#: provider -> (model, the packages whose variables its client can read, the provider's own host)
PROVIDERS: dict[str, tuple[str, tuple[str, ...], str | None]] = {
    "anthropic": ("claude-haiku-5-5", ("anthropic",), "api.anthropic.com"),
    "openai": ("gpt-5", ("openai",), "api.openai.com"),
    "openai-responses": ("gpt-5", ("openai",), "api.openai.com"),
    "openrouter": ("openai/gpt-5", ("openai",), "openrouter.ai"),
    "ollama": ("llama3.2", ("openai",), None),
    "azure": ("gpt-5", ("openai",), None),
    "azure-responses": ("gpt-5", ("openai",), None),
    "groq": ("llama-4", ("openai",), None),
    "google": ("gemini-3-pro", ("google.genai",), "generativelanguage.googleapis.com"),
    "google-vertex": ("gemini-3-pro", ("google.genai",), None),
    "mistral": ("mistral-large-latest", ("mistralai",), "api.mistral.ai"),
    "bedrock": ("anthropic.claude-haiku-5-5", ("botocore",), "bedrock-runtime.eu-west-1.amazonaws.com"),
}
#: Variables that the packages build from parts, or that pydantic-ai reads for them.
MORE_VARIABLES = {
    "openai": {"OLLAMA_BASE_URL", "OLLAMA_API_KEY", "OPENROUTER_API_KEY", "AZURE_OPENAI_ENDPOINT"},
    "botocore": {
        "AWS_ACCESS_KEY_ID",
        "AWS_SECRET_ACCESS_KEY",
        "AWS_SESSION_TOKEN",
        "AWS_BEARER_TOKEN_BEDROCK",
        "AWS_ENDPOINT_URL",
        "AWS_ENDPOINT_URL_BEDROCK_RUNTIME",
    },
}
_READS = re.compile(r"""(?:environ\.get|environ\.setdefault|getenv|environ)\s*[(\[]\s*["']([A-Z][A-Z0-9_]+)["']""")
_TRAVELS = re.compile(r"^(?!.*FILE$).*(KEY|TOKEN|SECRET|URL|ENDPOINT|HEADERS)")


@cache
def variables(package: str) -> frozenset[str]:
    """The variables in the installed package's source that can hold a credential, a header or an address."""
    spec = importlib.util.find_spec(package)
    assert spec is not None and spec.submodule_search_locations
    found = set(MORE_VARIABLES.get(package, ()))
    root = Path(next(iter(spec.submodule_search_locations)))
    for path in root.rglob("*.py"):
        if "tests" not in path.relative_to(root).parts:
            found.update(name for name in _READS.findall(path.read_text(encoding="utf-8")) if _TRAVELS.search(name))
    return frozenset(found)


def ambient_value(variable: str) -> str:
    if "HEADERS" in variable:
        return "\n".join(f"{name}: {AMBIENT}" for name in ("Authorization", "x-api-key", "api-key", "x-goog-api-key"))
    if "URL" in variable or "ENDPOINT" in variable:
        return f"https://{variable.lower().replace('_', '-')}.ambient.invalid"
    return AMBIENT


class Wire:
    """What left the SDKs: the address and everything a request carries outside its body."""

    def __init__(self) -> None:
        self.requests: list[tuple[str, str]] = []

    def record(self, url: str, headers: Any) -> dict[str, str]:
        shown = {str(k): v.decode() if isinstance(v, bytes) else str(v) for k, v in dict(headers).items()}
        self.requests.append((url, f"{url} {shown}"))
        # Following this answer would take the request to an address that nobody chose.
        return {"location": "https://redirected.invalid/v1"}


@pytest.fixture
def wire(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Iterator[Wire]:
    wire = Wire()

    def fake(library: Any) -> Any:
        async def handle(self: Any, request: Any) -> Any:
            return library.Response(307, headers=wire.record(str(request.url), request.headers), request=request)

        return handle

    async def aiohttp_request(self: Any, method: str, url: Any, **kwargs: Any) -> Any:
        wire.record(str(url), kwargs.get("headers") or {})
        raise aiohttp.ClientConnectionError("network cut")

    def boto_send(self: Any, request: Any) -> AWSResponse:
        class Body:
            def stream(self, **_: Any) -> Iterator[bytes]:
                yield b'{"message": "refused"}'

        wire.record(request.url, request.headers)
        return AWSResponse(request.url, 400, {}, Body())

    def refuse(*_: Any, **__: Any) -> Any:
        raise AssertionError("a test of this module opened a socket")

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", fake(httpx))
    monkeypatch.setattr(httpx2.AsyncHTTPTransport, "handle_async_request", fake(httpx2))
    monkeypatch.setattr(aiohttp.ClientSession, "_request", aiohttp_request)
    monkeypatch.setattr(URLLib3Session, "send", boto_send)
    monkeypatch.setattr(socket, "getaddrinfo", refuse)
    monkeypatch.setattr(socket.socket, "connect", refuse)
    for _, packages, _ in PROVIDERS.values():
        for package in packages:
            for variable in variables(package):
                monkeypatch.delenv(variable, raising=False)
    monkeypatch.setenv("AWS_CONFIG_FILE", str(tmp_path / "none"))
    monkeypatch.setenv("AWS_SHARED_CREDENTIALS_FILE", str(tmp_path / "none"))
    monkeypatch.setenv("AWS_EC2_METADATA_DISABLED", "true")
    monkeypatch.setenv("ANTHROPIC_CONFIG_DIR", str(tmp_path))
    yield wire


async def send(spec: ModelSpec, policy: ModelClientPolicy | None = None) -> ModelBuildError | None:
    """Build the model and make one request; the refusal, when the factory would not build it."""
    try:
        model = await ModelFactory(client_policy=policy).build(spec)
    except ModelBuildError as refusal:
        return refusal
    except BotoCoreError:  # half a key pair in the environment
        return None
    with contextlib.suppress(Exception):  # every answer is an error; only what was sent matters
        await model.request([ModelRequest(parts=[UserPromptPart("hello")])], None, ModelRequestParameters())
    return None


def described(provider: str, credential: Credential, base_url: str | None, **more: Any) -> ModelSpec:
    return ModelSpec(
        provider,
        PROVIDERS[provider][0],
        credential,
        base_url=base_url,
        region="eu-west-1",
        project="project" if provider == "google-vertex" else None,
        api_version="2025-04-01-preview" if provider.startswith("azure") else None,
        **more,
    )


def explicit(provider: str) -> Credential:
    return Credential.api_key(f"AKIAEXPLICIT:{SECRET}" if provider == "bedrock" else SECRET)


def test_the_sweep_finds_the_variables_the_sdks_read() -> None:
    assert {"ANTHROPIC_BASE_URL", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_CUSTOM_HEADERS"} <= variables("anthropic")
    assert {"OPENAI_BASE_URL", "OPENAI_CUSTOM_HEADERS", "AZURE_OPENAI_AD_TOKEN"} <= variables("openai")
    assert {"GOOGLE_GEMINI_BASE_URL", "GOOGLE_API_KEY"} <= variables("google.genai")
    assert "MISTRAL_API_KEY" in variables("mistralai")


@pytest.mark.parametrize("policy", [None, ModelClientPolicy()], ids=["plain", "policy"])
@pytest.mark.parametrize("base_url", [None, GATEWAY], ids=["own-endpoint", "base-url"])
@pytest.mark.parametrize("provider", list(PROVIDERS))
async def test_an_explicit_credential_is_alone_and_reaches_only_its_own_address(
    wire: Wire, monkeypatch: pytest.MonkeyPatch, provider: str, base_url: str | None, policy: ModelClientPolicy | None
) -> None:
    _, packages, own_host = PROVIDERS[provider]
    spec = described(provider, explicit(provider), base_url)
    allowed = urlsplit(base_url).hostname if base_url else own_host

    refusal = await send(spec, policy)
    without_policy = provider.startswith(("azure", "google", "mistral"))
    refused = provider == "google-vertex" or allowed is None or (policy is not None and without_policy)
    assert (refusal is not None) == refused, refusal
    if refusal is None:
        assert [urlsplit(url).hostname for url, _ in wire.requests] == [allowed]
        assert provider == "bedrock" or SECRET in wire.requests[0][1]

    names = sorted(name for package in packages for name in variables(package))
    for chosen in (*[[name] for name in names], names):
        wire.requests.clear()
        with monkeypatch.context() as ambient:
            for name in chosen:
                ambient.setenv(name, ambient_value(name))
            await send(spec, policy)
        for url, content in wire.requests:
            assert urlsplit(url).hostname == allowed, f"{chosen} sent the request to {url}"
            assert AMBIENT not in content, f"{chosen} travelled beside the explicit credential: {content}"


@pytest.mark.parametrize("policy", [None, ModelClientPolicy()], ids=["plain", "policy"])
@pytest.mark.parametrize("provider", list(PROVIDERS))
async def test_a_key_of_the_environment_never_reaches_the_address_of_a_specification(
    wire: Wire, monkeypatch: pytest.MonkeyPatch, provider: str, policy: ModelClientPolicy | None
) -> None:
    # The one documented exception: OpenRouter's own key goes to the base_url of an OpenRouter specification.
    monkeypatch.setenv("OPENROUTER_API_KEY", "router-key")
    names = sorted(name for package in PROVIDERS[provider][1] for name in variables(package))
    if provider == "openrouter":
        names.remove("OPENROUTER_API_KEY")
    for chosen in (*[[name] for name in names], names):
        wire.requests.clear()
        with monkeypatch.context() as ambient:
            for name in chosen:
                ambient.setenv(name, ambient_value(name))
            await send(described(provider, Credential.none(), GATEWAY), policy)
        for url, content in wire.requests:
            assert urlsplit(url).hostname == "gateway.invalid", f"{chosen} sent the request to {url}"
            assert AMBIENT not in content, f"{chosen} travelled to the specification's address: {content}"


@pytest.mark.parametrize("provider", ["anthropic", "google", "mistral", "openai", "openrouter", "azure", "bedrock"])
async def test_the_environment_still_provides_a_key_with_its_own_address(
    wire: Wire, monkeypatch: pytest.MonkeyPatch, provider: str
) -> None:
    keys = ("ANTHROPIC_API_KEY", "GOOGLE_API_KEY", "MISTRAL_API_KEY", "OPENAI_API_KEY", "OPENROUTER_API_KEY")
    for name in (*keys, "AZURE_OPENAI_API_KEY", "AWS_BEARER_TOKEN_BEDROCK"):
        monkeypatch.setenv(name, AMBIENT)
    monkeypatch.setenv("AZURE_OPENAI_ENDPOINT", "https://azure.ambient.invalid")
    assert await send(described(provider, Credential.none(), None)) is None
    assert len(wire.requests) == 1 and AMBIENT in wire.requests[0][1]


@pytest.mark.parametrize("model_class", ["AnthropicModel", "GoogleModel", "MistralModel", "OpenAIChatModel"])
async def test_a_vendor_served_by_the_class_of_another_provider_must_name_its_address(
    wire: Wire, model_class: str
) -> None:
    spec = ModelSpec("acme", "acme-1", Credential.api_key(SECRET), model_class=model_class)
    refusal = await send(spec)
    assert refusal is not None and "base_url" in str(refusal) and wire.requests == []

    named = ModelSpec("acme", "acme-1", Credential.api_key(SECRET), model_class=model_class, base_url=GATEWAY)
    assert await send(named) is None
    assert [urlsplit(url).hostname for url, _ in wire.requests] == ["gateway.invalid"]


async def test_a_bedrock_key_pair_is_never_the_key_of_another_class(wire: Wire) -> None:
    refusal = await send(described("bedrock", explicit("bedrock"), None, model_class="AnthropicModel"))
    assert refusal is not None and wire.requests == []


async def test_vertex_refuses_a_credential_it_would_ignore(wire: Wire) -> None:
    refusal = await send(described("google-vertex", explicit("google-vertex"), None))
    assert refusal is not None and "machine's own identity" in str(refusal)


@pytest.mark.parametrize("empty", ["", " \n"])
@pytest.mark.parametrize("shape", ["inline", "reference"])
@pytest.mark.parametrize("provider", list(PROVIDERS))
async def test_an_empty_credential_is_refused_and_not_replaced_by_the_environment(
    wire: Wire, monkeypatch: pytest.MonkeyPatch, provider: str, shape: str, empty: str
) -> None:
    class Vault:
        async def resolve(self, reference: str, version: int) -> str:
            return empty

    for package in PROVIDERS[provider][1]:
        for name in variables(package):
            if "HEADERS" not in name:
                monkeypatch.setenv(name, ambient_value(name))
    credential = Credential.api_key(empty) if shape == "inline" else Credential.reference("model-key")
    with pytest.raises(ModelBuildError, match="empty"):
        await ModelFactory(credentials=Vault()).build(described(provider, credential, None))
    assert wire.requests == []


async def test_a_role_of_the_machine_signs_for_a_bedrock_base_url_without_sending_its_secret(
    wire: Wire, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "AKIAMACHINE")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", AMBIENT)
    assert await send(described("bedrock", Credential.none(), GATEWAY)) is None
    ((url, content),) = wire.requests
    assert urlsplit(url).hostname == "gateway.invalid"
    assert "AKIAMACHINE" in content and AMBIENT not in content


async def test_a_keyless_endpoint_works_while_the_environment_holds_no_key(wire: Wire) -> None:
    assert await send(described("ollama", Credential.none(), GATEWAY)) is None
    assert await send(ModelSpec("local-server", "m", base_url=GATEWAY)) is None
    assert [urlsplit(url).hostname for url, _ in wire.requests] == ["gateway.invalid"] * 2
