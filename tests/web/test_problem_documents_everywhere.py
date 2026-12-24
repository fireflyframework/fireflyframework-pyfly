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
"""With problem documents on, every error is one: a route nobody serves and a refused CSRF check included."""

from __future__ import annotations

from typing import Any

import pytest
from starlette.testclient import TestClient

from pyfly.context import ApplicationContext
from pyfly.core import Config
from pyfly.web.adapters.fastapi.app import create_app as create_fastapi_app
from pyfly.web.adapters.starlette import create_app as create_starlette_app
from pyfly.web.adapters.starlette.filters.csrf_filter import CsrfFilter


def _client(factory: Any, *, problem_details: bool) -> TestClient:
    config = Config({"pyfly": {"web": {"problem-details": {"enabled": problem_details}}}})
    return TestClient(factory(context=ApplicationContext(config)), raise_server_exceptions=False)


@pytest.mark.parametrize("factory", [create_starlette_app, create_fastapi_app], ids=["starlette", "fastapi"])
def test_a_route_nobody_serves_is_a_problem_document(factory: Any) -> None:
    response = _client(factory, problem_details=True).get("/nowhere")
    assert response.status_code == 404
    assert response.headers["content-type"] == "application/problem+json"
    problem = response.json()
    assert {name: problem[name] for name in ("title", "status", "detail", "instance", "code")} == {
        "title": "Not Found",
        "status": 404,
        "detail": "Not Found",
        "instance": "/nowhere",
        "code": "NOT_FOUND",
    }


def test_a_method_a_route_does_not_allow_keeps_its_allow_header() -> None:
    response = _client(create_starlette_app, problem_details=True).post("/openapi.json")
    assert response.status_code == 405
    assert response.headers["content-type"] == "application/problem+json"
    assert "GET" in response.headers["allow"]


def test_without_problem_documents_an_unknown_route_answers_as_it_did() -> None:
    assert _client(create_starlette_app, problem_details=False).get("/nowhere").text == "Not Found"


@pytest.mark.parametrize("problem_details", [False, True])
def test_a_refused_csrf_check_answers_in_the_format_of_the_other_errors(problem_details: bool) -> None:
    from starlette.applications import Starlette
    from starlette.middleware import Middleware
    from starlette.requests import Request
    from starlette.responses import PlainTextResponse
    from starlette.routing import Route

    from pyfly.web.adapters.starlette.filter_chain import WebFilterChainMiddleware

    async def endpoint(request: Request) -> PlainTextResponse:
        return PlainTextResponse("done")

    app = Starlette(
        routes=[Route("/form", endpoint, methods=["POST"])],
        middleware=[Middleware(WebFilterChainMiddleware, filters=[CsrfFilter()])],
    )
    app.state.pyfly_problem_details = problem_details
    client = TestClient(app, cookies={"session": "s"})
    response = client.post("/form")
    assert response.status_code == 403
    if problem_details:
        assert response.headers["content-type"] == "application/problem+json"
        assert (response.json()["code"], response.json()["detail"]) == ("CSRF_TOKEN_MISSING", "CSRF token missing")
    else:
        assert response.json() == {"error": "CSRF token missing"}
