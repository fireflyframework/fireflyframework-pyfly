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
"""An error that went through the command or query bus is answered as the error it wraps."""

from __future__ import annotations

from typing import Any

import pytest
from pydantic import BaseModel, ValidationError
from starlette.requests import Request
from starlette.routing import Route
from starlette.testclient import TestClient

from pyfly.cqrs.exceptions import CommandProcessingException, QueryProcessingException
from pyfly.kernel.exceptions import (
    BusinessException,
    ForbiddenException,
    InfrastructureException,
    ResourceNotFoundException,
    is_expected_error,
)
from pyfly.web.adapters.starlette import create_app

INTERNAL = "could not connect to db-7.internal"


async def _answer(wrapper: type[Exception], cause: Exception) -> Any:
    async def endpoint(request: Request) -> None:
        raise wrapper(message=f"Failed to process: {cause}", cause=cause) from cause  # type: ignore[call-arg]

    app = create_app(extra_routes=[Route("/", endpoint)])
    return TestClient(app, raise_server_exceptions=False).get("/")


@pytest.mark.parametrize("wrapper", [CommandProcessingException, QueryProcessingException])
@pytest.mark.parametrize(
    ("cause", "status", "code"),
    [
        (ResourceNotFoundException("no such order", code="ORDER_NOT_FOUND"), 404, "ORDER_NOT_FOUND"),
        (ForbiddenException("not yours", code="NOT_YOURS"), 403, "NOT_YOURS"),
        (BusinessException("limit exceeded", code="LIMIT"), 400, "LIMIT"),
        (InfrastructureException("ledger unavailable", code="LEDGER"), 502, "LEDGER"),
        (TimeoutError("slow"), 504, "OPERATION_TIMEOUT"),
    ],
)
async def test_the_wrapped_error_decides_the_answer(
    wrapper: type[Exception], cause: Exception, status: int, code: str
) -> None:
    response = await _answer(wrapper, cause)
    assert (response.status_code, response.json()["error"]["code"]) == (status, code)


@pytest.mark.parametrize("wrapper", [CommandProcessingException, QueryProcessingException])
async def test_an_unexpected_error_is_a_server_error_that_says_nothing_of_itself(wrapper: type[Exception]) -> None:
    response = await _answer(wrapper, ConnectionResetError(INTERNAL))
    assert response.status_code == 500
    assert response.json()["error"]["code"] == "INTERNAL_ERROR"
    assert INTERNAL not in response.text


async def test_a_command_sent_from_a_command_is_answered_by_the_innermost_error() -> None:
    inner = CommandProcessingException("inner", cause=ResourceNotFoundException("gone", code="GONE"))
    assert (await _answer(CommandProcessingException, inner)).status_code == 404


async def test_an_error_the_bus_wraps_is_expected_only_when_its_cause_is() -> None:
    assert is_expected_error(CommandProcessingException("x", cause=ResourceNotFoundException("gone")))
    assert not is_expected_error(CommandProcessingException("x", cause=ConnectionResetError(INTERNAL)))


async def test_the_request_log_does_not_repeat_a_value_a_command_rejected(capsys: pytest.CaptureFixture[str]) -> None:
    class Row(BaseModel):
        balance: int

    with pytest.raises(ValidationError) as invalid:
        Row.model_validate({"balance": "s3cr3t-value"})
    await _answer(CommandProcessingException, invalid.value)
    captured = capsys.readouterr()
    logged = captured.out + captured.err
    assert "http_request_failed" in logged and "balance" in logged
    assert "s3cr3t-value" not in logged
