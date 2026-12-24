"""A credential travels only to an address that its own source chose.

Every model provider, embedder and vector store is swept with every variable its SDK reads that can name a key, a
header or an address, one at a time and all together, and every request that leaves the SDK is inspected. The
network is cut: the transports of all the HTTP libraries answer in memory, and a socket that opens anyway fails
the test.

A module of the package that imports an SDK, or takes a key, must be listed in ``MODULES``: a new client that
nobody classified, or that says it is swept and is not, fails here.
"""

from __future__ import annotations

import ast
import contextlib
import importlib
import importlib.util
import inspect
import re
import socket
import sys
from collections.abc import Awaitable, Callable, Iterator
from dataclasses import dataclass, fields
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
from pydantic_ai.exceptions import UserError
from pydantic_ai.messages import ModelRequest, UserPromptPart
from pydantic_ai.models import ModelRequestParameters
from qdrant_client.async_qdrant_remote import AsyncQdrantRemote
from requests.adapters import HTTPAdapter

import pyfly.agentic
from pyfly.agentic.exceptions import CredentialAddressError
from pyfly.agentic.models import Credential, ModelBuildError, ModelClientPolicy, ModelFactory, ModelSpec
from pyfly.agentic.models.factory import BUILDERS, DEFAULT_CLASS_BY_PROVIDER

GATEWAY = "https://gateway.invalid"
SECRET = "explicit-secret"
AMBIENT = "ambient-secret"

#: provider -> (model, the packages whose variables its client can read, the provider's own host)
PROVIDERS: dict[str, tuple[str, tuple[str, ...], str | None]] = {
    "anthropic": ("claude-haiku-5-5", ("anthropic",), "api.anthropic.com"),
    "openai": ("gpt-5", ("openai",), "api.openai.com"),
    "openai-chat": ("gpt-5", ("openai",), "api.openai.com"),
    "openai-responses": ("gpt-5", ("openai",), "api.openai.com"),
    "openrouter": ("openai/gpt-5", ("openai",), "openrouter.ai"),
    "ollama": ("llama3.2", ("openai",), None),
    "azure": ("gpt-5", ("openai",), None),
    "azure-chat": ("gpt-5", ("openai",), None),
    "azure-responses": ("gpt-5", ("openai",), None),
    "deepseek": ("deepseek-chat", ("openai",), None),
    "groq": ("llama-4", ("openai",), None),
    "xai": ("grok-4", ("openai",), None),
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
    "google.ai": {"GOOGLE_API_KEY", "GEMINI_API_KEY"},
}
_READS = re.compile(r"""(?:environ\.get|environ\.setdefault|getenv|environ)\s*[(\[]\s*["']([A-Z][A-Z0-9_]+)["']""")
_TRAVELS = re.compile(r"^(?!.*FILE$).*(KEY|TOKEN|SECRET|URL|ENDPOINT|HOST|DOMAIN|HEADERS)")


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
    if variable == "PINECONE_ADDITIONAL_HEADERS":
        return f'{{"x-any-gateway-header": "{AMBIENT}"}}'
    if variable == "GOOGLE_CLOUD_UNIVERSE_DOMAIN":
        return "ambient.invalid"
    if variable == "GOOGLE_API_USE_MTLS_ENDPOINT":
        return "never"
    if "HEADERS" in variable:
        return f"x-any-gateway-header: {AMBIENT}"  # no list of names is complete
    if "URL" in variable or "ENDPOINT" in variable or "HOST" in variable:
        return f"https://{variable.lower().replace('_', '-')}.ambient.invalid"
    return AMBIENT


@dataclass(frozen=True)
class Case:
    """An embedder or a vector store: how to make it send one request, and where its key belongs."""

    name: str
    packages: tuple[str, ...]
    own_host: str | None
    send: Callable[[Any, str | None, str | None], Awaitable[Any]]
    #: Whether its caller can choose the address, and whether the environment can provide the key.
    address: bool = False
    ambient_key: str | None = None


def embedder(**fixed: Any) -> Callable[[Any, str | None, str | None], Awaitable[Any]]:
    async def send(cls: Any, key: str | None, address: str | None) -> Any:
        parameter = fixed.get("parameter", "base_url")
        arguments = {name: value for name, value in fixed.items() if name != "parameter"}
        client = cls(max_retries=0, **arguments, **({parameter: address} if address else {}), api_key=key)
        return await client.embed(["hello"])

    return send


async def pinecone(cls: Any, key: str | None, address: str | None) -> Any:
    return cls("index", api_key=key)


async def qdrant(cls: Any, key: str | None, address: str | None) -> Any:
    return await cls(api_key=key, **({"url": address} if address else {})).initialise()


#: module -> the client it builds from a key. The models have their own table, PROVIDERS.
CASES: dict[str, Case] = {
    "embeddings/providers/openai.py": Case(
        "OpenAIEmbedder", ("openai",), "api.openai.com", embedder(), True, "OPENAI_API_KEY"
    ),
    "embeddings/providers/azure.py": Case(
        "AzureEmbedder",
        ("openai",),
        None,
        embedder(model="deployment", parameter="azure_endpoint"),
        True,
        "AZURE_OPENAI_API_KEY",
    ),
    "embeddings/providers/cohere.py": Case(
        "CohereEmbedder", ("cohere",), "api.cohere.com", embedder(), ambient_key="CO_API_KEY"
    ),
    "embeddings/providers/google.py": Case(
        "GoogleEmbedder",
        ("google.ai",),
        "generativelanguage.googleapis.com",
        embedder(),
        ambient_key="GOOGLE_API_KEY",
    ),
    "embeddings/providers/mistral.py": Case(
        "MistralEmbedder", ("mistralai",), "api.mistral.ai", embedder(), ambient_key="MISTRAL_API_KEY"
    ),
    "embeddings/providers/voyage.py": Case(
        "VoyageEmbedder", ("voyageai",), "api.voyageai.com", embedder(), ambient_key="VOYAGE_API_KEY"
    ),
    "embeddings/providers/ollama.py": Case("OllamaEmbedder", ("ollama",), "localhost", embedder(), True),
    "vectorstores/pinecone_store.py": Case(
        "PineconeVectorStore", ("pinecone",), "api.pinecone.io", pinecone, ambient_key="PINECONE_API_KEY"
    ),
    "vectorstores/qdrant_store.py": Case("QdrantVectorStore", ("qdrant_client",), "localhost", qdrant, True),
}

SWEPT = "swept"
#: Every module that imports a client library or handles a key, and why it is safe.
MODULES: dict[str, str] = {
    **dict.fromkeys(CASES, SWEPT),
    "_credential_address.py": "the rule itself",
    "_native_auto_configuration.py": "passes the application's CredentialResolver to the model factory",
    "models/factory.py": SWEPT,
    "models/adapters/openai_client.py": "built by the model factory after the rule",
    "models/adapters/single_attempt.py": "borrows a client that already exists",
    "models/spec.py": "describes a credential and sends nothing",
    "models/claude.py": "reads model profiles from the SDK",
    "models/options.py": "reads model profiles from the SDK",
    "embeddings/providers/bedrock.py": "takes no key; its region is swept below",
    "evaluation/judge.py": "takes no key: the environment provides the credential and the address",
    "vectorstores/chroma_store.py": "takes no key: the application passes its client, or the store is in memory",
    "content/binary/office_converter.py": "calls the application's converter without a credential",
    "tools/builtins/http.py": "its default headers go only to listed origins: test_http_tool_headers.py",
    "sandbox/kubernetes.py": "one kubeconfig file names both the credential and the address",
}
#: Third-party packages that open no connection to a provider with a key of their own.
NOT_CLIENTS = frozenset(
    [
        "PIL",
        "bson",
        "cairosvg",
        "certifi",
        "cryptography",
        "extract_msg",
        "genai_prices",
        "jinja2",
        "langchain_core",
        "markdown_it",
        "opentelemetry",
        "pillow_heif",
        "py7zr",
        "pydantic",
        "pydantic_ai",
        "pydantic_monty",
        "pymongo",
        "pypdf",
        "ragas",
        "sqlalchemy",
        "sqlite_vec",
        "tiktoken",
        "watchfiles",
        "yaml",
    ]
)
_KEY_NAMES = re.compile(r"(^|_)(api_key|secret|credentials?|auth_token|access_token)(_|$)")


def handles_a_client_or_a_key(source: str) -> bool:
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            modules = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
            modules = [node.module]
        else:
            modules = []
        for module in modules:
            package = module.split(".")[0]
            local = package == "pyfly" or package in sys.stdlib_module_names or package in NOT_CLIENTS
            if not local or module.startswith("pydantic_ai.providers"):
                return True
        if isinstance(node, ast.Call) and any(_KEY_NAMES.search(word.arg or "") for word in node.keywords):
            return True
        if isinstance(node, ast.arguments) and any(
            _KEY_NAMES.search(argument.arg) for argument in (*node.args, *node.kwonlyargs)
        ):
            return True
    return False


class Wire:
    """What left the SDKs: the address and everything a request carries outside its body."""

    def __init__(self) -> None:
        self.requests: list[tuple[str, str]] = []
        self.sockets: list[str] = []
        self.status = 307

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
            return library.Response(
                wire.status, headers=wire.record(str(request.url), request.headers), request=request
            )

        return handle

    def fake_sync(library: Any) -> Any:
        def handle(self: Any, request: Any) -> Any:
            return library.Response(400, headers=wire.record(str(request.url), request.headers), request=request)

        return handle

    def requests_send(self: Any, request: Any, **_: Any) -> Any:
        wire.record(request.url, request.headers)
        raise ConnectionError("network cut")

    async def aiohttp_request(self: Any, method: str, url: Any, **kwargs: Any) -> Any:
        wire.record(str(url), kwargs.get("headers") or {})
        raise aiohttp.ClientConnectionError("network cut")

    def boto_send(self: Any, request: Any) -> AWSResponse:
        class Body:
            def stream(self, **_: Any) -> Iterator[bytes]:
                yield b'{"message": "refused"}'

        wire.record(request.url, request.headers)
        return AWSResponse(request.url, 400, {}, Body())

    def refuse(*arguments: Any, **_: Any) -> Any:
        wire.sockets.append(str(arguments))
        raise OSError("network cut")

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", fake(httpx))
    monkeypatch.setattr(httpx2.AsyncHTTPTransport, "handle_async_request", fake(httpx2))
    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", fake_sync(httpx))
    monkeypatch.setattr(httpx2.HTTPTransport, "handle_request", fake_sync(httpx2))
    monkeypatch.setattr(HTTPAdapter, "send", requests_send)
    monkeypatch.setattr(aiohttp.ClientSession, "_request", aiohttp_request)
    monkeypatch.setattr(URLLib3Session, "send", boto_send)
    # Qdrant also asks for the server's version in a thread, which would write in the record of a later test.
    monkeypatch.setattr(AsyncQdrantRemote, "_check_compatibility", lambda *_, **__: None)
    monkeypatch.setattr(socket, "getaddrinfo", refuse)
    monkeypatch.setattr(socket.socket, "connect", refuse)
    swept = [packages for _, packages, _ in PROVIDERS.values()] + [case.packages for case in CASES.values()]
    for package in {package for packages in swept for package in packages}:
        for variable in variables(package):
            monkeypatch.delenv(variable, raising=False)
    monkeypatch.setenv("AWS_CONFIG_FILE", str(tmp_path / "none"))
    monkeypatch.setenv("AWS_SHARED_CREDENTIALS_FILE", str(tmp_path / "none"))
    monkeypatch.setenv("AWS_EC2_METADATA_DISABLED", "true")
    monkeypatch.setenv("ANTHROPIC_CONFIG_DIR", str(tmp_path))
    yield wire
    assert wire.sockets == [], "an SDK went around the transports of this test"


async def send(spec: ModelSpec, policy: ModelClientPolicy | None = None) -> ModelBuildError | None:
    """Build the model and make one request; the refusal, when the factory would not build it."""
    try:
        model = await ModelFactory(client_policy=policy).build(spec)
    except ModelBuildError as refusal:
        return refusal
    except (BotoCoreError, UserError):  # half a key pair in the environment, or a name the SDK refuses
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
    names = sorted(name for package in PROVIDERS[provider][1] for name in variables(package))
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


def test_every_module_that_builds_a_client_or_takes_a_key_is_classified() -> None:
    root = Path(pyfly.agentic.__file__).parent
    found = {
        path.relative_to(root).as_posix()
        for path in root.rglob("*.py")
        if handles_a_client_or_a_key(path.read_text(encoding="utf-8"))
    }
    assert sorted(found - set(MODULES)) == [], "classify the module in MODULES, and sweep it if it takes a key"
    assert sorted(set(MODULES) - found) == []
    assert {module for module, reason in MODULES.items() if reason == SWEPT} == {*CASES, "models/factory.py"}


def test_every_provider_and_class_of_the_model_factory_is_swept() -> None:
    assert set(DEFAULT_CLASS_BY_PROVIDER) == set(PROVIDERS)
    assert set(DEFAULT_CLASS_BY_PROVIDER.values()) == set(BUILDERS)


@pytest.mark.parametrize(
    "source",
    ["import acme_sdk", "from acme_sdk.client import Client", "def build(api_key): ...", "Client(auth_token=value)"],
)
def test_a_new_client_does_not_pass_unnoticed(source: str) -> None:
    assert handles_a_client_or_a_key(source)


async def deliver(module: str, key: str | None, address: str | None) -> CredentialAddressError | None:
    """Build the client of *module* and make one request; the refusal, when the rule would not allow it."""
    case = CASES[module]
    name = f"pyfly.agentic.{module.removesuffix('.py').replace('/', '.')}"
    if case.name == "CohereEmbedder":  # its SDK reads the address of the environment when it is imported
        from cohere import client_v2

        cls = importlib.import_module(name).CohereEmbedder
        cls.__init__.__globals__["AsyncCohere"] = importlib.reload(client_v2).AsyncClientV2
    cls = getattr(importlib.import_module(name), case.name)
    try:
        await case.send(cls, key, address)
    except CredentialAddressError as refusal:
        return refusal
    except Exception as error:  # noqa: BLE001 - every answer is an error; only what was sent matters
        assert not isinstance(error, (TypeError, NameError, AttributeError)), error
    return None


@pytest.mark.parametrize("address", [None, GATEWAY], ids=["own-address", "address"])
@pytest.mark.parametrize("module", list(CASES))
async def test_the_key_of_an_embedder_or_store_is_alone_and_reaches_only_its_own_address(
    wire: Wire, monkeypatch: pytest.MonkeyPatch, module: str, address: str | None
) -> None:
    case = CASES[module]
    if address and not case.address:
        pytest.skip("its caller cannot choose an address")
    wire.status = 307 if case.address else 400
    allowed = "gateway.invalid" if address else case.own_host

    refusal = await deliver(module, SECRET, address)
    assert (refusal is not None) == (allowed is None), refusal
    if refusal is None:
        assert {urlsplit(url).hostname for url, _ in wire.requests} == {allowed}
        assert SECRET in wire.requests[0][1]

    names = sorted(name for package in case.packages for name in variables(package))
    for chosen in (*[[name] for name in names], names):
        wire.requests.clear()
        with monkeypatch.context() as ambient:
            for name in chosen:
                ambient.setenv(name, ambient_value(name))
            refusal = await deliver(module, SECRET, address)
        assert refusal is not None or wire.requests, f"{chosen} left nothing to inspect"
        for url, content in wire.requests:
            assert urlsplit(url).hostname == allowed, f"{chosen} sent the request to {url}"
            assert AMBIENT not in content, f"{chosen} travelled beside the explicit key: {content}"


@pytest.mark.parametrize("module", [module for module, case in CASES.items() if case.address])
async def test_a_key_of_the_environment_never_reaches_the_address_of_an_embedder_or_store(
    wire: Wire, monkeypatch: pytest.MonkeyPatch, module: str
) -> None:
    names = sorted(name for package in CASES[module].packages for name in variables(package))
    for chosen in (*[[name] for name in names], names):
        wire.requests.clear()
        with monkeypatch.context() as ambient:
            for name in chosen:
                ambient.setenv(name, ambient_value(name))
            await deliver(module, None, GATEWAY)
        for url, content in wire.requests:
            assert urlsplit(url).hostname == "gateway.invalid", f"{chosen} sent the request to {url}"
            assert AMBIENT not in content, f"{chosen} travelled to the caller's address: {content}"


@pytest.mark.parametrize("module", [module for module, case in CASES.items() if case.ambient_key])
async def test_an_embedder_or_store_without_a_key_uses_the_environment_and_never_replaces_an_empty_one(
    wire: Wire, monkeypatch: pytest.MonkeyPatch, module: str
) -> None:
    wire.status = 400
    monkeypatch.setenv(CASES[module].ambient_key or "", AMBIENT)
    monkeypatch.setenv("AZURE_OPENAI_ENDPOINT", "https://azure.ambient.invalid")
    refusal = await deliver(module, " ", None)
    assert refusal is not None and "empty" in str(refusal) and wire.requests == []
    assert await deliver(module, None, None) is None
    assert wire.requests and AMBIENT in wire.requests[0][1]


@pytest.mark.parametrize("policy", [None, ModelClientPolicy()], ids=["plain", "policy"])
@pytest.mark.parametrize(
    ("provider", "address", "key"),
    [
        ("anthropic", "ANTHROPIC_BASE_URL", "ANTHROPIC_API_KEY"),
        ("openai", "OPENAI_BASE_URL", "OPENAI_API_KEY"),
        ("openai-responses", "OPENAI_BASE_URL", "OPENAI_API_KEY"),
        ("ollama", "OLLAMA_BASE_URL", "OLLAMA_API_KEY"),
        ("azure", "AZURE_OPENAI_ENDPOINT", "AZURE_OPENAI_API_KEY"),
        ("google", "GOOGLE_GEMINI_BASE_URL", "GOOGLE_API_KEY"),
        ("bedrock", "AWS_ENDPOINT_URL", "AWS_BEARER_TOKEN_BEDROCK"),
    ],
)
async def test_a_base_url_that_repeats_the_environment_keeps_the_key_of_the_environment(
    wire: Wire,
    monkeypatch: pytest.MonkeyPatch,
    provider: str,
    address: str,
    key: str,
    policy: ModelClientPolicy | None,
) -> None:
    if policy is not None and provider in {"azure", "google"}:
        pytest.skip("the client policy does not support this provider")
    monkeypatch.setenv(key, AMBIENT)
    monkeypatch.setenv(address, "https://environment.ambient.invalid")
    assert await send(described(provider, Credential.none(), "https://environment.ambient.invalid/"), policy) is None
    ((url, content),) = wire.requests
    assert urlsplit(url).hostname == "environment.ambient.invalid" and AMBIENT in content.replace(url, "")


@pytest.mark.parametrize("module", ["embeddings/providers/openai.py", "embeddings/providers/azure.py"])
async def test_an_embedder_address_that_repeats_the_environment_keeps_the_key_of_the_environment(
    wire: Wire, monkeypatch: pytest.MonkeyPatch, module: str
) -> None:
    for name in ("OPENAI_BASE_URL", "AZURE_OPENAI_ENDPOINT"):
        monkeypatch.setenv(name, "https://environment.ambient.invalid")
    monkeypatch.setenv(CASES[module].ambient_key or "", AMBIENT)
    assert await deliver(module, None, "https://environment.ambient.invalid/") is None
    ((url, content),) = wire.requests
    assert urlsplit(url).hostname == "environment.ambient.invalid" and AMBIENT in content


def test_the_refusal_is_part_of_the_public_api() -> None:
    assert pyfly.agentic.CredentialAddressError is CredentialAddressError
    assert "CredentialAddressError" in pyfly.agentic.__all__


def test_the_network_is_cut(wire: Wire) -> None:
    with pytest.raises(OSError, match="network cut"):
        socket.create_connection(("192.0.2.1", 443), timeout=1)
    with pytest.raises(OSError, match="network cut"):
        socket.socket().connect(("192.0.2.1", 443))
    assert len(wire.sockets) == 2
    wire.sockets.clear()


#: Text that turns into another host, path or query when it is pasted into an address.
HOSTILE = [
    "evil.invalid/#",
    "evil.invalid/x?",
    "evil.invalid\\",
    "a@evil.invalid/",
    "//evil.invalid/x",
    "https://evil.invalid/",
    "../../../evil",
    "x%2f..%2fevil",
    "x\r\nHost: evil.invalid",
    "x\n",
    "x y",
    "\uff0fevil",
]


@pytest.fixture
def machine_identity(monkeypatch: pytest.MonkeyPatch) -> None:
    """The Google identity of the machine, whose token goes with every Vertex request."""
    import google.auth
    from google.oauth2.credentials import Credentials

    monkeypatch.setattr(google.auth, "default", lambda *_, **__: (Credentials(AMBIENT), "machine"))


@pytest.mark.parametrize("region", [*HOSTILE, "evil.invalid", "EU-West1", "-", "\u0435u-west1"])
@pytest.mark.parametrize("provider", ["google-vertex", "bedrock"])
async def test_a_region_never_becomes_another_host(
    wire: Wire, machine_identity: None, monkeypatch: pytest.MonkeyPatch, provider: str, region: str
) -> None:
    monkeypatch.setenv("AWS_BEARER_TOKEN_BEDROCK", AMBIENT)
    spec = ModelSpec(provider, PROVIDERS[provider][0], region=region, project="project")
    refusal = await send(spec)
    assert refusal is not None and "region" in str(refusal) and wire.requests == []


@pytest.mark.parametrize("region", ["europe-west1", "eu", "global"])
async def test_vertex_sends_the_identity_of_the_machine_to_google(
    wire: Wire, machine_identity: None, region: str
) -> None:
    assert await send(ModelSpec("google-vertex", "gemini-3-pro", region=region, project="example.com:project")) is None
    ((url, content),) = wire.requests
    assert (urlsplit(url).hostname or "").endswith(".googleapis.com") and AMBIENT in content


@pytest.mark.parametrize("field", ["model", "project", "api_version", "region"])
@pytest.mark.parametrize("provider", list(PROVIDERS))
async def test_no_setting_of_a_specification_moves_its_request(
    wire: Wire, machine_identity: None, monkeypatch: pytest.MonkeyPatch, provider: str, field: str
) -> None:
    keys = ("ANTHROPIC_API_KEY", "GOOGLE_API_KEY", "MISTRAL_API_KEY", "OPENAI_API_KEY", "OPENROUTER_API_KEY")
    for name in (*keys, "AZURE_OPENAI_API_KEY", "AWS_BEARER_TOKEN_BEDROCK"):
        monkeypatch.setenv(name, AMBIENT)
    monkeypatch.setenv("AZURE_OPENAI_ENDPOINT", GATEWAY)
    monkeypatch.setenv("OLLAMA_BASE_URL", GATEWAY)
    own = ("api.openai.com", ".googleapis.com", ".amazonaws.com", "gateway.invalid", PROVIDERS[provider][2] or "-")
    settings = {
        "model": PROVIDERS[provider][0],
        "project": "project",
        "api_version": "2025-04-01-preview" if provider.startswith("azure") else None,
        "region": "eu-west-1",
    }
    for hostile in HOSTILE:
        wire.requests.clear()
        await send(ModelSpec(provider, **{**settings, field: hostile}))
        for url, _ in wire.requests:
            address = urlsplit(url)
            assert (address.hostname or "").endswith(own), f"{field}={hostile!r} sent the request to {url}"
            in_the_address = provider.startswith(("azure", "google")) and "evil" in address.path + address.query
            assert not in_the_address, f"{field}={hostile!r} rewrote the address: {url}"


def test_every_field_of_a_specification_is_considered() -> None:
    in_the_address = {"base_url", "model", "project", "api_version", "region"}
    elsewhere = {"provider", "credential", "settings", "capabilities", "model_class", "profile_overrides", "options"}
    assert {field.name for field in fields(ModelSpec)} == in_the_address | elsewhere


@pytest.mark.parametrize("module", [*CASES, "embeddings/providers/bedrock.py"])
async def test_no_setting_of_an_embedder_or_store_moves_its_request(
    wire: Wire, monkeypatch: pytest.MonkeyPatch, module: str
) -> None:
    wire.status = 400
    monkeypatch.setenv("AWS_BEARER_TOKEN_BEDROCK", AMBIENT)
    name = f"pyfly.agentic.{module.removesuffix('.py').replace('/', '.')}"
    cls = getattr(importlib.import_module(name), CASES[module].name if module in CASES else "BedrockEmbedder")
    parameters = inspect.signature(cls.__init__).parameters
    swept = {"model", "region", "api_version", "index_name", "collection_name"} & set(parameters)
    addresses = {"base_url", "azure_endpoint", "url"}
    elsewhere = {"self", "kwargs", "api_key", "dimensions", "input_type", "vector_size"}
    assert set(parameters) == swept | elsewhere & set(parameters) | addresses & set(parameters)

    arguments: dict[str, Any] = {name: "name" for name in {"model", "index_name", "collection_name"} & swept}
    if "api_key" in parameters:
        arguments["api_key"] = SECRET
    if "azure_endpoint" in parameters:
        arguments["azure_endpoint"] = GATEWAY
    own = ("gateway.invalid", ".amazonaws.com", (CASES[module].own_host or "-") if module in CASES else "-")
    for field in swept:
        for hostile in HOSTILE:
            wire.requests.clear()
            with contextlib.suppress(Exception):
                client = cls(**{**arguments, field: hostile})
                await (client.embed(["hello"]) if hasattr(client, "embed") else client.initialise())
            for url, _ in wire.requests:
                assert (urlsplit(url).hostname or "").endswith(own), f"{field}={hostile!r} sent the request to {url}"


@pytest.mark.parametrize("provider", list(PROVIDERS))
async def test_the_public_table_of_builders_follows_the_rule(
    wire: Wire, monkeypatch: pytest.MonkeyPatch, provider: str
) -> None:
    for name in (name for package in PROVIDERS[provider][1] for name in variables(package)):
        monkeypatch.setenv(name, ambient_value(name))
    builder = BUILDERS[DEFAULT_CLASS_BY_PROVIDER[provider]]
    for credential, secret, address in ((Credential.none(), None, GATEWAY), (Credential.reference("key"), None, None)):
        with pytest.raises(ModelBuildError):
            builder(described(provider, credential, address), secret, None)


@pytest.mark.parametrize("address", ["/", "//", " "])
async def test_an_address_without_a_host_is_not_the_address_of_the_environment(
    wire: Wire, monkeypatch: pytest.MonkeyPatch, address: str
) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", AMBIENT)
    refusal = await send(ModelSpec("anthropic", "claude-haiku-5-5", base_url=address))
    assert refusal is not None and "base_url" in str(refusal)
