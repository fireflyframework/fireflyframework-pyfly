"""One request means one HTTP attempt when the application asks for it, whatever the provider."""

from __future__ import annotations

from typing import Any

import pytest
from botocore.awsrequest import AWSResponse
from pydantic_ai import Agent
from pydantic_ai.exceptions import ModelUnavailableError

from pyfly.agentic.models import Credential, ModelBuildError, ModelClientPolicy, ModelFactory, ModelSpec
from pyfly.client import HttpxClientAdapter

KEY_PAIR = Credential.api_key("AKIAEXAMPLE:secret")


def bedrock(credential: Credential = KEY_PAIR, **kwargs: Any) -> ModelSpec:
    return ModelSpec("bedrock", "anthropic.claude-haiku-5-5", credential, region="eu-west-1", **kwargs)


class Unavailable:
    """Answers every signed request with 503 before it reaches the network."""

    def __init__(self, model: Any) -> None:
        self.attempts = 0
        model.client.meta.events.register_last("before-send.bedrock-runtime", self)

    def __call__(self, request: Any, **_: Any) -> AWSResponse:
        self.attempts += 1
        return AWSResponse(request.url, 503, {}, self)

    def stream(self, **_: Any) -> Any:
        yield b'{"message": "unavailable"}'


@pytest.mark.parametrize(
    ("factory", "spec"),
    [
        (ModelFactory(client_policy=ModelClientPolicy(max_retries=0)), bedrock()),
        (ModelFactory(), bedrock(settings={"max_retries": 0})),
    ],
    ids=["policy", "specification"],
)
async def test_bedrock_makes_one_attempt_when_retries_are_zero(factory: ModelFactory, spec: ModelSpec) -> None:
    model = await factory.build(spec)
    provider = Unavailable(model)
    with pytest.raises(ModelUnavailableError):
        await Agent(model).run("prompt")
    assert provider.attempts == 1


async def test_bedrock_retries_as_many_times_as_asked() -> None:
    model = await ModelFactory(client_policy=ModelClientPolicy(max_retries=1)).build(bedrock())
    provider = Unavailable(model)
    with pytest.raises(ModelUnavailableError):
        await Agent(model).run("prompt")
    assert provider.attempts == 2


async def test_a_bedrock_policy_keeps_credentials_that_come_from_the_environment(monkeypatch) -> None:
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "AKIAENVIRONMENT")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "secret")
    monkeypatch.delenv("AWS_BEARER_TOKEN_BEDROCK", raising=False)
    factory = ModelFactory(client_policy=ModelClientPolicy(max_retries=0, timeout=7))
    model: Any = await factory.build(bedrock(Credential.none()))
    assert model.client._request_signer._credentials.access_key == "AKIAENVIRONMENT"
    assert model.client.meta.config.read_timeout == 7


async def test_without_a_policy_bedrock_keeps_the_retries_of_its_sdk() -> None:
    model: Any = await ModelFactory().build(bedrock())
    assert "total_max_attempts" not in model.client.meta.config.retries


async def test_an_anthropic_policy_sets_attempts_and_deadline() -> None:
    spec = ModelSpec("anthropic", "claude-haiku-5-5", Credential.api_key("key"))
    model: Any = await ModelFactory(client_policy=ModelClientPolicy(max_retries=0, timeout=7)).build(spec)
    assert (model.client.max_retries, model.client.timeout) == (0, 7)


@pytest.mark.parametrize("provider", ["anthropic", "bedrock"])
async def test_a_borrowed_http_port_is_still_refused(provider: str) -> None:
    factory = ModelFactory(client_policy=ModelClientPolicy(http_client=HttpxClientAdapter()))
    with pytest.raises(ModelBuildError, match="HTTP port"):
        await factory.build(ModelSpec(provider, "claude-haiku-5-5", KEY_PAIR, region="eu-west-1"))


def test_the_bedrock_settings_leave_out_the_retries_its_client_already_applies() -> None:
    settings = ModelFactory().settings_for(bedrock(settings={"max_retries": 0, "max_tokens": 50}))
    assert settings == {"max_tokens": 50}
    anthropic = ModelSpec("anthropic", "claude-haiku-5-5", settings={"max_retries": 0, "max_tokens": 50})
    assert ModelFactory().settings_for(anthropic)["max_retries"] == 0
