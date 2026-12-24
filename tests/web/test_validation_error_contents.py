# Copyright 2026 Firefly Software Foundation.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
"""Which converter answers a validation error, and what that answer and the log may contain."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import httpx
import pytest
from pydantic import BaseModel, Field, ValidationError
from starlette.requests import Request
from starlette.routing import Route
from starlette.testclient import TestClient

from pyfly.container import component, rest_controller
from pyfly.container.ordering import HIGHEST_PRECEDENCE, order
from pyfly.context import ApplicationContext
from pyfly.core import Config
from pyfly.kernel.exceptions import PyFlyException, ValidationException
from pyfly.validation.helpers import validate_model
from pyfly.web import Body, Valid, post_mapping, request_mapping
from pyfly.web.adapters.starlette import create_app

SECRET = "s3cr3t-value"


class Payment(BaseModel):
    account: str
    amount: int = Field(gt=0)


class LedgerRow(BaseModel):
    """What the application reads from a store of its own."""

    balance: int


@rest_controller
@request_mapping("/payments")
class Payments:
    @post_mapping("/checked")
    async def checked(self, payment: Valid[Body[Payment]]) -> dict[str, str]:
        return {"account": payment.account}

    @post_mapping("/bare")
    async def bare(self, payment: Body[Payment]) -> dict[str, str]:
        return {"account": payment.account}

    @post_mapping("/ledger")
    async def ledger(self) -> dict[str, int]:
        return {"balance": LedgerRow.model_validate({"balance": SECRET}).balance}

    @post_mapping("/ledger-checked")
    async def ledger_checked(self) -> dict[str, int]:
        return {"balance": validate_model(LedgerRow, {"balance": SECRET}).balance}

    @post_mapping("/own-words")
    async def own_words(self) -> None:
        raise ValidationException("No", code="NO", context={"errors": [{"loc": ["iban"], "input": "yours"}]})


class _Translated:
    """Answers validation errors in the application's own words."""

    def can_handle(self, exc: Exception) -> bool:
        return isinstance(exc, ValidationError)

    def convert(self, exc: Exception) -> PyFlyException:
        return ValidationException("Revise los datos", code="DATOS_NO_VALIDOS")


@component
@order(HIGHEST_PRECEDENCE)
class FirstTranslated(_Translated): ...


@component
class LastTranslated(_Translated): ...


@contextmanager
def _application(*beans: type, **web: Any) -> Iterator[TestClient]:
    context = ApplicationContext(Config({"pyfly": {"web": web}}))
    for bean in (Payments, *beans):
        context.register_bean(bean)

    async def _start() -> None:
        await context.start()

    import asyncio

    loop = asyncio.new_event_loop()
    try:
        loop.run_until_complete(_start())
        yield TestClient(create_app(context=context), raise_server_exceptions=False)
        loop.run_until_complete(context.stop())
    finally:
        loop.close()


INVALID = {"account": SECRET, "amount": -5}


@pytest.mark.parametrize("path", ["/payments/checked", "/payments/bare"])
def test_a_converter_of_the_application_ordered_first_replaces_the_default(path: str) -> None:
    with _application(FirstTranslated) as client:
        response = client.post(path, json=INVALID)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "DATOS_NO_VALIDOS"
    assert response.json()["error"]["message"] == "Revise los datos"


@pytest.mark.parametrize("path", ["/payments/checked", "/payments/bare"])
def test_a_converter_with_no_order_stays_behind_the_default_ones(path: str) -> None:
    with _application(LastTranslated) as client:
        assert client.post(path, json=INVALID).json()["error"]["code"] == "VALIDATION_ERROR"


@pytest.mark.parametrize("path", ["/payments/ledger", "/payments/ledger-checked"])
def test_the_error_of_a_value_the_server_read_does_not_show_it(path: str) -> None:
    with _application() as client:
        response = client.post(path)
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"
    assert response.json()["error"]["context"]["errors"][0]["loc"] == ["balance"]
    assert SECRET not in response.text


def test_the_documented_error_of_a_checked_body_shows_the_rejected_value() -> None:
    with _application() as client:
        error = client.post("/payments/checked", json=INVALID).json()["error"]["context"]["errors"][0]
    assert (error["type"], error["loc"], error["input"]) == ("greater_than", ["amount"], -5)


def test_the_rejected_value_can_be_left_out() -> None:
    with _application(validation={"include-input": False}) as client:
        response = client.post("/payments/checked", json={"account": SECRET})
    assert response.json()["error"]["context"]["errors"][0]["type"] == "missing"
    assert SECRET not in response.text


@pytest.mark.parametrize("path", ["/payments/checked", "/payments/bare", "/payments/ledger"])
def test_the_request_log_names_the_field_and_not_its_value(path: str, request_log: list[dict[str, Any]]) -> None:
    with _application() as client:
        client.post(path, json={"account": SECRET})
    (entry,) = [entry for entry in request_log if entry["event"] == "http_request_failed"]
    assert ("balance" if path.endswith("ledger") else "amount") in entry["error"]
    assert SECRET not in str(entry)


def test_validate_model_still_tells_its_caller_the_value() -> None:
    """The guide documents it; the web layer is what keeps it from the response."""
    with pytest.raises(ValidationException) as invalid:
        validate_model(LedgerRow, {"balance": SECRET})
    assert invalid.value.context["errors"][0]["input"] == SECRET


def test_an_error_the_application_wrote_itself_is_answered_as_it_is() -> None:
    with _application() as client:
        assert client.post("/payments/own-words").json()["error"]["context"]["errors"][0]["input"] == "yours"


@pytest.mark.parametrize("error", [httpx.HTTPStatusError, httpx.ConnectError, httpx.ReadTimeout])
def test_a_failed_upstream_call_does_not_show_its_address(error: type[httpx.HTTPError]) -> None:
    """The address may hold an identifier or a token, and it names a system the caller must not know."""
    address = "http://ledger.internal/accounts/42?token=t0ken"

    async def call(request: Request) -> None:
        sent = httpx.Request("GET", address)
        text = f"Server error '503 Service Unavailable' for url '{address}'"
        raise error(text, request=sent, **({"response": httpx.Response(503)} if error is httpx.HTTPStatusError else {}))

    app = create_app(extra_routes=[Route("/", call)])
    response = TestClient(app, raise_server_exceptions=False).get("/")
    assert response.status_code == (504 if error is httpx.ReadTimeout else 502)
    assert "ledger" not in response.text and "t0ken" not in response.text
