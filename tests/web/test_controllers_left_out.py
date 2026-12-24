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
"""A controller an application leaves out, by profile or by condition, is not served nor documented."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import pytest
from starlette.testclient import TestClient

from pyfly.container import rest_controller
from pyfly.context import ApplicationContext
from pyfly.context.conditions import conditional_on_missing_bean, conditional_on_property
from pyfly.core import Config
from pyfly.web import get_mapping, request_mapping
from pyfly.web.adapters.fastapi.app import create_app as create_fastapi_app
from pyfly.web.adapters.starlette import create_app as create_starlette_app


@rest_controller
@request_mapping("/public")
class Public:
    @get_mapping("")
    async def read(self) -> dict[str, str]:
        return {"seen": "public"}


@rest_controller(profile="support")
@request_mapping("/support")
class Support:
    @get_mapping("")
    async def read(self) -> dict[str, str]:
        return {"seen": "support"}


@rest_controller
@conditional_on_property("features.beta", having_value="true")
@request_mapping("/beta")
class Beta:
    @get_mapping("")
    async def read(self) -> dict[str, str]:
        return {"seen": "beta"}


@rest_controller
@conditional_on_missing_bean(Public)
@request_mapping("/fallback")
class Fallback:
    @get_mapping("")
    async def read(self) -> dict[str, str]:
        return {"seen": "fallback"}


@pytest.fixture(params=[create_starlette_app, create_fastapi_app], ids=["starlette", "fastapi"])
def serve(request: pytest.FixtureRequest) -> Any:
    """Builds the application before its context starts, as an ASGI module does."""

    def _serve(**config: Any) -> TestClient:
        context = ApplicationContext(Config(config))
        for controller in (Public, Support, Beta, Fallback):
            context.register_bean(controller)

        @asynccontextmanager
        async def lifespan(app: Any) -> AsyncIterator[None]:
            await context.start()
            yield
            await context.stop()

        return TestClient(request.param(context=context, lifespan=lifespan), raise_server_exceptions=False)

    return _serve


@pytest.mark.parametrize("path", ["/support", "/beta", "/fallback"])
def test_a_controller_left_out_is_an_unknown_route(serve: Any, path: str) -> None:
    with serve() as client:
        assert client.get(path).status_code == 404
        assert path not in client.get("/openapi.json").json()["paths"]
        assert client.get("/public").json() == {"seen": "public"}


def test_a_controller_of_an_active_profile_and_a_met_condition_is_served(serve: Any) -> None:
    with serve(pyfly={"profiles": {"active": "support"}}, features={"beta": "true"}) as client:
        assert client.get("/support").json() == {"seen": "support"}
        assert client.get("/beta").json() == {"seen": "beta"}
        assert {"/public", "/support", "/beta"} <= set(client.get("/openapi.json").json()["paths"])
