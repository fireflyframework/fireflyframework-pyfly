"""An explicit credential travels alone, and only to the endpoint of its own specification."""

from __future__ import annotations

import logging
from typing import Any

import pytest
from botocore.awsrequest import AWSResponse

from pyfly.agentic.models import Credential, ModelBuildError, ModelClientPolicy, ModelFactory, ModelSpec

ELSEWHERE = "https://elsewhere.invalid"
REFERENCE = Credential.reference("account", 2)


class Vault:
    async def resolve(self, reference: str, version: int) -> str:
        return f"{reference}-v{version}"


@pytest.fixture(autouse=True)
def provider_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "GOOGLE_API_KEY", "MISTRAL_API_KEY"):
        monkeypatch.setenv(name, "environment-secret")


def endpoint_and_key(model: Any) -> tuple[str, str | None]:
    client = model.client
    if model.system == "google":
        api = client._api_client
        return api._http_options.base_url, api.api_key
    if model.system == "mistral":
        configuration = client.sdk_configuration
        url, _ = configuration.get_server_details()
        return url, configuration.security.api_key
    return str(client.base_url), client.api_key


CASES = [
    ("anthropic", "claude-haiku-5-5", "ANTHROPIC_BASE_URL", "https://api.anthropic.com"),
    ("openai", "gpt-5", "OPENAI_BASE_URL", "https://api.openai.com/v1"),
    ("openai-responses", "gpt-5", "OPENAI_BASE_URL", "https://api.openai.com/v1"),
    ("google", "gemini-3-pro", "GOOGLE_GEMINI_BASE_URL", "https://generativelanguage.googleapis.com"),
]


@pytest.mark.parametrize("credential", [Credential.api_key("account-v2"), REFERENCE], ids=["inline", "reference"])
@pytest.mark.parametrize(("provider", "model", "variable", "official"), CASES)
async def test_an_environment_endpoint_never_receives_an_explicit_credential(
    provider: str, model: str, variable: str, official: str, credential: Credential, monkeypatch, caplog
) -> None:
    monkeypatch.setenv(variable, ELSEWHERE)
    with caplog.at_level(logging.WARNING):
        built = await ModelFactory(Vault()).build(ModelSpec(provider, model, credential))
    url, key = endpoint_and_key(built)
    assert (url.rstrip("/"), key) == (official, "account-v2")
    assert variable in caplog.text and "base_url" in caplog.text
    assert "account-v2" not in caplog.text


@pytest.mark.parametrize(
    ("provider", "model"),
    [
        ("anthropic", "claude-haiku-5-5"),
        ("openai", "gpt-5"),
        ("google", "gemini-3-pro"),
        ("mistral", "mistral-large-latest"),
    ],
)
async def test_the_endpoint_of_the_specification_is_used(provider: str, model: str) -> None:
    spec = ModelSpec(provider, model, REFERENCE, base_url="https://gateway.invalid/llm")
    url, key = endpoint_and_key(await ModelFactory(Vault()).build(spec))
    assert (url.rstrip("/"), key) == ("https://gateway.invalid/llm", "account-v2")


@pytest.mark.parametrize(("provider", "model", "variable", "official"), CASES)
async def test_without_a_credential_the_environment_still_provides_both(
    provider: str, model: str, variable: str, official: str, monkeypatch, caplog
) -> None:
    monkeypatch.setenv(variable, ELSEWHERE)
    url, key = endpoint_and_key(await ModelFactory().build(ModelSpec(provider, model)))
    assert (url.rstrip("/"), key) == (ELSEWHERE, "environment-secret")
    assert variable not in caplog.text


async def test_a_client_policy_keeps_an_explicit_credential_at_the_official_endpoint(monkeypatch) -> None:
    monkeypatch.setenv("OPENAI_BASE_URL", ELSEWHERE)
    factory = ModelFactory(Vault(), client_policy=ModelClientPolicy())
    url, key = endpoint_and_key(await factory.build(ModelSpec("openai", "gpt-5", REFERENCE)))
    assert (url.rstrip("/"), key) == ("https://api.openai.com/v1", "account-v2")


@pytest.mark.parametrize("policy", [None, ModelClientPolicy()], ids=["plain", "policy"])
async def test_a_vendor_without_a_known_endpoint_refuses_to_send_its_credential_to_openai(policy) -> None:
    factory = ModelFactory(Vault(), client_policy=policy)
    with pytest.raises(ModelBuildError, match="base_url"):
        await factory.build(ModelSpec("deepseek", "deepseek-chat", REFERENCE))
    url, _ = endpoint_and_key(
        await factory.build(ModelSpec("deepseek", "deepseek-chat", REFERENCE, base_url="https://api.deepseek.invalid"))
    )
    assert url.rstrip("/") == "https://api.deepseek.invalid"


async def test_a_bedrock_token_in_the_environment_never_replaces_the_access_key(monkeypatch) -> None:
    from pydantic_ai import Agent

    monkeypatch.setenv("AWS_BEARER_TOKEN_BEDROCK", "environment-token")
    spec = ModelSpec(
        "bedrock", "anthropic.claude-haiku-5-5", Credential.api_key("AKIAEXPLICIT:se:cret"), region="eu-west-1"
    )
    model = await ModelFactory().build(spec)
    sent: list[str] = []

    def refuse(request: Any, **_: Any) -> AWSResponse:
        sent.append(request.headers["Authorization"].decode())
        return AWSResponse(request.url, 400, {}, _Body(b'{"message": "stop here"}'))

    model.client.meta.events.register_last("before-send.bedrock-runtime", refuse)
    with pytest.raises(Exception, match="stop here"):
        await Agent(model).run("prompt")
    assert len(sent) == 1
    assert sent[0].startswith("AWS4-HMAC-SHA256 Credential=AKIAEXPLICIT/")


async def test_the_bedrock_endpoint_of_the_specification_is_used() -> None:
    spec = ModelSpec(
        "bedrock",
        "anthropic.claude-haiku-5-5",
        Credential.api_key("AKIAEXPLICIT:secret"),
        region="eu-west-1",
        base_url="https://bedrock.gateway.invalid",
    )
    model: Any = await ModelFactory().build(spec)
    assert model.client.meta.endpoint_url == "https://bedrock.gateway.invalid"
    assert model.client.meta.region_name == "eu-west-1"


class _Body:
    def __init__(self, content: bytes) -> None:
        self._content = content

    def stream(self, **_: Any) -> Any:
        yield self._content
