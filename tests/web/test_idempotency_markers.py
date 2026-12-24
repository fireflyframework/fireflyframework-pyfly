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
"""The idempotency markers of a controller method, on the application both adapters build."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest
from starlette.testclient import TestClient

from pyfly.container import rest_controller
from pyfly.context import ApplicationContext
from pyfly.core import Config
from pyfly.web import post_mapping, request_mapping
from pyfly.web.adapters.fastapi.app import create_app as create_fastapi_app
from pyfly.web.adapters.starlette import create_app as create_starlette_app
from pyfly.web.idempotency import allow_anonymous_idempotency, disable_idempotency


@rest_controller
@request_mapping("/tickets")
class Tickets:
    def __init__(self) -> None:
        self.issued = 0

    @post_mapping("/open")
    @allow_anonymous_idempotency
    async def open(self) -> dict[str, int]:
        self.issued += 1
        return {"ticket": self.issued}

    @post_mapping("/fresh")
    @allow_anonymous_idempotency
    @disable_idempotency  # wins
    async def fresh(self) -> dict[str, int]:
        self.issued += 1
        return {"ticket": self.issued}


@pytest.mark.parametrize("create_app", [create_starlette_app, create_fastapi_app])
@pytest.mark.parametrize(("path", "second"), [("/tickets/fresh", 2), ("/tickets/open", 1)])
async def test_a_controller_method_says_how_the_filter_treats_it(
    create_app: Callable[..., Any], path: str, second: int
) -> None:
    context = ApplicationContext(
        Config({"pyfly": {"cache": {"enabled": True, "provider": "memory"}, "web": {"idempotency": {"enabled": True}}}})
    )
    context.register_bean(Tickets)
    await context.start()
    try:
        client = TestClient(create_app(context=context))
        answers = [client.post(path, headers={"Idempotency-Key": "k1"}).json() for _ in range(2)]
    finally:
        await context.stop()
    assert answers == [{"ticket": 1}, {"ticket": second}]
