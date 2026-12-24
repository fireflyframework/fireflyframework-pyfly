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
"""The tenant a caller claims in ``X-Tenant-Id``: taken by default, ignored by an application that says so."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest
from starlette.testclient import TestClient

from pyfly.container import component, rest_controller
from pyfly.container.ordering import HIGHEST_PRECEDENCE, order
from pyfly.context import ApplicationContext
from pyfly.core import Config
from pyfly.observability import get_tenant_id
from pyfly.security.context import SecurityContext
from pyfly.web import get_mapping, post_mapping, request_mapping
from pyfly.web.adapters.fastapi.app import create_app as create_fastapi_app
from pyfly.web.adapters.starlette import create_app as create_starlette_app
from pyfly.web.filters import OncePerRequestFilter


@rest_controller
@request_mapping("/tenant")
class Tenant:
    def __init__(self) -> None:
        self.runs = 0

    @get_mapping("/")
    async def current(self) -> dict[str, str | None]:
        return {"tenant": get_tenant_id()}

    @post_mapping("/", status_code=201)
    async def create(self) -> dict[str, int]:
        self.runs += 1
        return {"run": self.runs}


@pytest.mark.parametrize("create_app", [create_starlette_app, create_fastapi_app])
@pytest.mark.parametrize(("web", "tenant"), [({}, "acme"), ({"correlation": {"accept-tenant-header": "false"}}, None)])
async def test_the_tenant_header_is_taken_unless_the_application_refuses_it(
    create_app: Callable[..., Any], web: dict[str, Any], tenant: str | None
) -> None:
    context = ApplicationContext(Config({"pyfly": {"web": web}}))
    context.register_bean(Tenant)
    await context.start()
    try:
        answer = TestClient(create_app(context=context)).get("/tenant/", headers={"X-Tenant-Id": "acme"})
    finally:
        await context.stop()
    assert answer.json() == {"tenant": tenant}
    assert answer.headers.get("x-tenant-id") == tenant


@component
@order(HIGHEST_PRECEDENCE + 220)
class SignedIn(OncePerRequestFilter):
    async def do_filter(self, request: Any, call_next: Any) -> Any:
        request.state.security_context = SecurityContext(user_id="ana")
        return await call_next(request)


@pytest.mark.parametrize(("accept", "runs"), [("true", 2), ("false", 1)])
async def test_a_refused_tenant_does_not_make_an_idempotent_request_another_one(accept: str, runs: int) -> None:
    context = ApplicationContext(
        Config(
            {
                "pyfly": {
                    "web": {"idempotency": {"enabled": "true"}, "correlation": {"accept-tenant-header": accept}},
                    "cache": {"enabled": "true", "provider": "memory"},
                }
            }
        )
    )
    context.register_bean(Tenant)
    context.register_bean(SignedIn)
    await context.start()
    try:
        client = TestClient(create_starlette_app(context=context))
        for tenant in ("north", "south"):
            answer = client.post("/tenant/", headers={"Idempotency-Key": "k1", "X-Tenant-Id": tenant})
            assert answer.status_code == 201
        assert context.get_bean(Tenant).runs == runs
    finally:
        await context.stop()
